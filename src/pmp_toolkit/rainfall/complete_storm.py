"""Optional antecedent rainfall on a gross clock, independent of burst-only workflows."""

import json
from dataclasses import dataclass, field
from typing import Literal

from pmp_toolkit.rainfall._gross import closes, nonnegative, rainfall_sum, require_identity, require_tuple
from pmp_toolkit.rainfall.model_exports import (
    GrossStorm,
    ParentGrossTarget,
    SubareaRainfall,
)

# Resource guard on additional dry cells materialised for fixed-step exporters.
_MAX_DRY_CELLS = 1_000_000


def _parent(storm: GrossStorm) -> ParentGrossTarget:
    if type(storm) is not GrossStorm or storm.parent_target is None:
        raise ValueError("Both components require independently checked parent targets")
    if storm.is_complete_storm:
        raise ValueError("Cannot use an already complete storm as a component")
    return storm.parent_target


def _dry_edges(preburst: GrossStorm, burst: GrossStorm, gap: int) -> tuple[int, ...]:
    if type(gap) is not int or gap < 0:
        raise ValueError("Dry gap must be nonnegative integer seconds")
    if gap == 0:
        return ()
    step = burst.uniform_timestep_seconds
    end = preburst.time_edges_seconds[-1]
    if step is None or step != preburst.uniform_timestep_seconds or gap % step:
        return (end + gap,)
    if gap // step * len(burst.subareas) > _MAX_DRY_CELLS:
        raise ValueError("Dry gap would require more than one million additional subarea intervals")
    return tuple(range(end + step, end + gap + 1, step))


@dataclass(frozen=True, slots=True, kw_only=True)
class CompleteStorm:
    """Keep both source receipts and the exact split alongside the model-ready series.

    The applicability reference records the caller's review of site, season,
    source, scenario and timing. Numerical checks cannot establish eligibility.
    """

    preburst: GrossStorm
    burst: GrossStorm
    dry_gap_seconds: int
    applicability_reference: str
    preburst_method: Literal["custom", "hrs6"] = "custom"
    gross_storm: GrossStorm = field(init=False)

    @property
    def burst_start_seconds(self) -> int:
        """Return the burst onset in seconds from complete-storm time zero."""
        return self.preburst.time_edges_seconds[-1] + self.dry_gap_seconds

    def __post_init__(self) -> None:
        require_identity(self.applicability_reference)
        if self.preburst_method not in ("custom", "hrs6"):
            raise ValueError("Unknown pre-burst method")
        if self.preburst_method == "hrs6" and self.dry_gap_seconds:
            raise ValueError("HRS6 antecedent rainfall must end at the burst start")
        before, peak = self.preburst, self.burst
        antecedent, target = _parent(before), _parent(peak)
        if (before.event_id, before.depth_kind) != (peak.event_id, peak.depth_kind):
            raise ValueError("Components must use the same event ID and historical or scenario basis")
        if before == peak:
            raise ValueError("A burst cannot be its own antecedent")
        if len(before.subareas) != len(peak.subareas) or any(
            (a.subarea_id, a.area_km2) != (b.subarea_id, b.area_km2)
            for a, b in zip(before.subareas, peak.subareas, strict=True)
        ):
            raise ValueError("Components require identical ordered subarea IDs and physical areas")
        dry = _dry_edges(before, peak, self.dry_gap_seconds)
        edges = (
            before.time_edges_seconds + dry + tuple(self.burst_start_seconds + t for t in peak.time_edges_seconds[1:])
        )
        reference = json.dumps(
            {
                "complete_storm": {
                    "preburst": before.depth_reference,
                    "burst": peak.depth_reference,
                    "applicability": self.applicability_reference,
                    "dry_gap_seconds": self.dry_gap_seconds,
                    "burst_start_seconds": self.burst_start_seconds,
                }
            },
            separators=(",", ":"),
        )
        parent = ParentGrossTarget(
            peak.event_id,
            peak.depth_kind,
            reference,
            edges[-1],
            target.area_km2,
            rainfall_sum((antecedent.gross_depth_mm, target.gross_depth_mm)),
        )
        rows = tuple(
            SubareaRainfall(
                b.subarea_id,
                b.area_km2,
                rainfall_sum((a.gross_depth_mm, b.gross_depth_mm)),
                a.depths_mm + (0.0,) * len(dry) + b.depths_mm,
            )
            for a, b in zip(before.subareas, peak.subareas, strict=True)
        )
        combined = GrossStorm(peak.event_id, peak.depth_kind, reference, edges, rows, parent_target=parent)
        if not closes(combined.total_volume_m3, rainfall_sum((antecedent.volume_m3, target.volume_m3))):
            raise ValueError("Complete storm does not close to both parent volumes")
        object.__setattr__(self, "gross_storm", combined)


def compose_complete_storm(
    *, preburst: GrossStorm, burst: GrossStorm, dry_gap_seconds: int, applicability_reference: str
) -> CompleteStorm:
    """Join final gross depths without scaling, resampling, loss adjustment or runoff estimation.

    Parameters
    ----------
    preburst : GrossStorm
        Gross rainfall preceding the dry interval.
    burst : GrossStorm
        Selected gross burst with its existing clock and subarea identities.
    dry_gap_seconds : int
        Length of the intervening dry period in seconds.
    applicability_reference : str
        Evidence that the antecedent rainfall applies to this event.

    Returns
    -------
    CompleteStorm
        Gross antecedent and burst rainfall with the original burst depths preserved.
    """
    return CompleteStorm(
        preburst=preburst, burst=burst, dry_gap_seconds=dry_gap_seconds, applicability_reference=applicability_reference
    )


# BoM HRS6 (1999), Appendix B, Tables B.1 and B.2. Map burst hours
# to hours prior at start. Only ordinary Toolkit GSAM durations intersect.
HRS6_START_HOURS = {
    "coastal": {24: 33, 36: 27, 48: 21, 72: 15, 96: 9},
    "inland": {24: 21, 36: 18, 48: 15, 72: 6},
}


def _scale(depth: float, percent: float) -> float:
    value = depth * (percent / 100)
    if depth > 0 and percent > 0 and value == 0:
        raise ValueError("Pre-burst depth underflow")
    return value


def compose_hrs6_storm(
    *,
    burst: GrossStorm,
    zone: Literal["coastal", "inland"],
    increments_percent: tuple[tuple[int, float], ...],
    total_percent: float,
    spatial_basis: Literal["uniform", "burst"],
    source_reference: str,
    applicability_reference: str,
) -> CompleteStorm:
    """Apply explicitly evidenced historical GSAM antecedent increments, oldest first.

    Parameters
    ----------
    burst : GrossStorm
        Selected gross burst with its existing clock and subarea identities.
    zone : Literal['coastal', 'inland']
        Applicable coastal or inland GSAM region.
    increments_percent : tuple[tuple[int, float], ...]
        Ordered pairs of hours before the burst and percent of burst depth.
    total_percent : float
        Independently recorded total as a percentage of burst depth.
    spatial_basis : Literal['uniform', 'burst']
        Use uniform antecedent rainfall or the burst spatial distribution.
    source_reference : str
        Locator for the original HRS6 series.
    applicability_reference : str
        Evidence that the antecedent rainfall applies to this event.

    Returns
    -------
    CompleteStorm
        Gross antecedent and burst rainfall with the original burst depths preserved.

    Notes
    -----
    BoM HRS6 §§5.1–5.4 and Appendix B. Supply (hours prior, percent of burst)
    and an independent total on the same precision basis. Never normalise a
    rounded table or substitute its separately rounded cumulative column.
    The caller must establish ordinary GSAM applicability, including regional
    limits and exclusion of transition zones, and verify source values.
    """
    target = _parent(burst)
    require_identity(source_reference)
    if target.depth_kind != "historical" or not 1 <= target.area_km2 <= 40_000 or target.gross_depth_mm <= 0:
        raise ValueError("HRS6 requires a positive historical GSAM burst within the ordinary outer area limits")
    if zone not in ("coastal", "inland") or spatial_basis not in ("uniform", "burst"):
        raise ValueError("Explicit HRS6 zone and spatial basis required")
    hours, remainder = divmod(target.duration_seconds, 3600)
    start = HRS6_START_HOURS[zone].get(hours)
    if remainder or start is None:
        raise ValueError("Unsupported HRS6 zone and GSAM burst duration")
    require_tuple(increments_percent)
    if len(increments_percent) != start // 3:
        raise ValueError("Incomplete HRS6 antecedent clock")
    values: list[float] = []
    for prior, pair in zip(range(start, 0, -3), increments_percent, strict=True):
        require_tuple(pair)
        if len(pair) != 2 or type(pair[0]) is not int or pair[0] != prior:
            raise ValueError("Expected HRS6 hours prior in chronological three-hour order")
        values.append(nonnegative(pair[1]))
    total = nonnegative(total_percent)
    if not 0 < total < 100 or not closes(rainfall_sum(tuple(values)), total):
        raise ValueError("HRS6 increments must close to a declared total strictly between 0 and 100 percent")
    source = json.dumps(
        {
            "hrs6": source_reference,
            "zone": zone,
            "spatial_basis": spatial_basis,
            "burst_duration_hours": hours,
            "total_percent": total,
            "increments_percent": increments_percent,
        },
        separators=(",", ":"),
    )
    parent = ParentGrossTarget(
        target.event_id,
        target.depth_kind,
        source,
        start * 3600,
        target.area_km2,
        _scale(target.gross_depth_mm, total),
    )
    rows: list[SubareaRainfall] = []
    for area in burst.subareas:
        basis = target.gross_depth_mm if spatial_basis == "uniform" else area.gross_depth_mm
        rows.append(
            SubareaRainfall(
                area.subarea_id, area.area_km2, _scale(basis, total), tuple(_scale(basis, p) for p in values)
            )
        )
    preburst = GrossStorm(
        target.event_id,
        target.depth_kind,
        source,
        tuple(range(0, parent.duration_seconds + 1, 10800)),
        tuple(rows),
        parent_target=parent,
    )
    return CompleteStorm(
        preburst=preburst,
        burst=burst,
        dry_gap_seconds=0,
        applicability_reference=applicability_reference,
        preburst_method="hrs6",
    )
