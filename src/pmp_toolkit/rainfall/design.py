"""Generate a gross burst or a checked complete storm for the existing model adapters."""

from dataclasses import dataclass
from typing import Literal

from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.rainfall._gross import require_tuple
from pmp_toolkit.rainfall.complete_storm import compose_complete_storm
from pmp_toolkit.rainfall.consistency import StormConsistency, check_storm_consistency
from pmp_toolkit.rainfall.gsam_preburst import compose_gsam_storm
from pmp_toolkit.rainfall.model_exports import (
    GrossStorm,
    ParentGrossTarget,
    design_storm_from_series,
)
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
from pmp_toolkit.rainfall.storm import StormRequest, StormRun, generate_storm

StormMode = Literal["burst_only", "complete_storm", "custom_preburst"]


@dataclass(frozen=True, slots=True)
class DesignStorm:
    """Keep the original burst and all diagnostics accessible even when export is held."""

    mode: StormMode
    run: StormRun
    burst: GrossStorm
    consistency: StormConsistency | None

    def __post_init__(self) -> None:
        if self.burst.is_complete_storm or self.burst.parent_target != _burst_target(
            self.run.request, self.burst.event_id
        ):
            raise ValueError("Design burst differs from the requested parent target")
        series = self.run.series
        request = self.run.request
        selection = series.selection
        if series.time_edges_seconds != self.burst.time_edges_seconds or any(
            row.end_seconds != min(row.start_seconds + request.timestep_s, request.duration_s)
            for row in series.intervals
        ):
            raise ValueError("Design burst clock differs from the selected rainfall series")
        if (
            selection.method is not request.method
            or selection.season is not request.season
            or selection.zone != request.zone
            or selection.pattern.pattern_id != request.pattern_id
            or selection.catchment_area_km2 != request.area_km2
            or series.gross_depth_mm != request.gross_depth_mm
            or (
                request.standard_area_km2 is not None
                and selection.pattern.standard_area_km2 != request.standard_area_km2
            )
        ):
            raise ValueError("Design storm selection differs from the recorded request")
        # A replay can have the same clock and total but a different storm shape.
        # Compare the saved increments directly without sampling the pattern again.
        if any(row.depths_mm != series.interval_depths(row.gross_depth_mm) for row in self.burst.subareas):
            raise ValueError("Design burst increments differ from the selected rainfall series")
        if self.mode == "burst_only":
            if self.consistency is not None:
                raise ValueError("Burst-only design cannot carry a complete storm assessment")
        elif (
            self.mode not in ("complete_storm", "custom_preburst")
            or self.consistency is None
            or self.consistency.storm.burst != self.burst
        ):
            raise ValueError("Missing or inconsistent complete storm assessment")

    def for_export(self) -> GrossStorm:
        """Return gross inputs. Review antecedent wetting before choosing model losses."""
        return self.burst if self.consistency is None else self.consistency.require_pass()


def _burst_target(request: StormRequest, event_id: str) -> ParentGrossTarget:
    return ParentGrossTarget(
        event_id,
        request.depth_kind.value,
        request.depth_reference,
        request.duration_s,
        request.area_km2,
        request.gross_depth_mm,
    )


def generate_design_storm(
    request: StormRequest,
    registries: RegistrySet,
    *,
    event_id: str,
    mode: StormMode = "burst_only",
    subareas: tuple[SubareaGrossDepth, ...] | None = None,
    preburst_registries: RegistrySet | None = None,
    spatial_basis: Literal["uniform", "burst"] | None = None,
    custom_preburst: GrossStorm | None = None,
    dry_gap_seconds: int = 0,
    limits: tuple[ParentGrossTarget, ...] = (),
    required_durations_seconds: tuple[int, ...] = (),
    basis_reference: str | None = None,
) -> DesignStorm:
    """Generate a storm using independently established depths and eligibility.

    Complete modes require evidence for the chosen duration and catchment basis.
    Automatic GSAM includes all standard longer windows contained in the record.
    No extrapolation, loss adjustment or rescaling is performed.
    """
    require_tuple(limits)
    require_tuple(required_durations_seconds)
    if type(dry_gap_seconds) is not int or dry_gap_seconds < 0:
        raise ValueError("Dry gap must be nonnegative integer seconds")
    if mode != "custom_preburst" and (custom_preburst is not None or dry_gap_seconds):
        raise ValueError("Only custom_preburst accepts supplied rainfall or a dry gap")
    if mode != "complete_storm" and (preburst_registries is not None or spatial_basis is not None):
        raise ValueError("Only complete_storm accepts a pre-burst registry and spatial basis")
    if mode == "burst_only" and (limits or required_durations_seconds or basis_reference is not None):
        raise ValueError("Longer-duration checks require a complete event")
    run = generate_storm(request, registries)
    target = _burst_target(request, event_id)
    burst = design_storm_from_series(parent=target, series=run.series, subareas=subareas)
    if mode == "burst_only":
        return DesignStorm(mode, run, burst, None)
    if basis_reference is None:
        raise ValueError("Complete storms require a documented comparison basis")
    if mode == "complete_storm":
        if preburst_registries is None or spatial_basis is None:
            raise ValueError("Automatic GSAM requires a pre-burst registry and spatial basis")
        event = compose_gsam_storm(
            burst=burst, request=request, registries=preburst_registries, spatial_basis=spatial_basis
        )
        end = event.gross_storm.time_edges_seconds[-1]
        required_durations_seconds += tuple(
            h * 3600
            for h in (36, 48, 72, 96)
            if request.duration_s < h * 3600 <= end and h * 3600 not in required_durations_seconds
        )
    elif mode == "custom_preburst" and custom_preburst is not None:
        event = compose_complete_storm(
            preburst=custom_preburst,
            burst=burst,
            dry_gap_seconds=dry_gap_seconds,
            applicability_reference=basis_reference,
        )
    else:
        raise ValueError("Unknown mode or missing custom pre-burst")
    result = check_storm_consistency(
        event, limits=limits, required_durations_seconds=required_durations_seconds, basis_reference=basis_reference
    )
    return DesignStorm(mode, run, burst, result)
