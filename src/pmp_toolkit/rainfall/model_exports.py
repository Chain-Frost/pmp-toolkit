"""Model-neutral gross interval rainfall for downstream model exports."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, DecimalException, Inexact, localcontext
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self

from packaging.version import Version

from pmp_toolkit._publication import staged_output, staged_outputs
from pmp_toolkit.core.units import Quantity
from pmp_toolkit.core.validation import require_instance, require_items
from pmp_toolkit.rainfall._gross import closes as _close
from pmp_toolkit.rainfall._gross import nonnegative as _number
from pmp_toolkit.rainfall._gross import rainfall_sum as _sum
from pmp_toolkit.rainfall._gross import require_identity as _identity
from pmp_toolkit.rainfall._gross import require_tuple as _tuple
from pmp_toolkit.rainfall._gross import volume_m3 as _volume
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
from pmp_toolkit.rainfall.temporal import RainfallSeries, SelectedPattern, rainfall_series

if TYPE_CHECKING:
    from pyrorb.tuflow_rainfall import PreparedRainfallBoundary


@dataclass(frozen=True, slots=True)
class SubareaRainfall:
    """An already distributed gross depth and its ordered interval depths."""

    subarea_id: str
    area_km2: float
    gross_depth_mm: float
    depths_mm: tuple[float, ...]

    @classmethod
    def from_quantities(
        cls,
        *,
        subarea_id: str,
        area: Quantity,
        gross_depth: Quantity,
        depths: tuple[Quantity, ...],
    ) -> Self:
        """Create subarea rainfall from an area and ordered gross interval depths in explicit units."""
        require_instance(area, Quantity, "area")
        require_instance(gross_depth, Quantity, "gross_depth")
        require_items(depths, Quantity, "depths")
        return cls(
            subarea_id=subarea_id,
            area_km2=area.as_value("km2", kind="area"),
            gross_depth_mm=gross_depth.as_value("mm", kind="rainfall_depth"),
            depths_mm=tuple(depth.as_value("mm", kind="rainfall_depth") for depth in depths),
        )

    def __post_init__(self) -> None:
        _identity(self.subarea_id)
        if _number(self.area_km2) <= 0:
            raise ValueError("Subarea area must be positive for volume accounting")
        _tuple(self.depths_mm)
        if not self.depths_mm:
            raise ValueError("At least one interval required")
        if not _close(_sum(tuple(_number(depth) for depth in self.depths_mm)), _number(self.gross_depth_mm)):
            raise ValueError("Subarea interval depths do not match declared gross depth")
        if not _close(self.volume_m3, _volume(self.area_km2, self.gross_depth_mm)):
            raise ValueError("Subarea volume does not close")

    @property
    def total_depth_mm(self) -> float:
        """Sum the subarea interval depths in millimetres."""
        return _sum(self.depths_mm)

    @property
    def volume_m3(self) -> float:
        """Return the subarea gross rainfall volume in cubic metres."""
        return _sum(tuple(_volume(self.area_km2, depth) for depth in self.depths_mm))


@dataclass(frozen=True, slots=True)
class ParentGrossTarget:
    """Independently selected parent event, physical area and final gross depth.

    The caller obtains these from the parent method/assessment receipt, not
    from the sum of the distributed subareas. Scenario depth is already scaled.
    This numerical contract does not verify source eligibility or adoption.
    """

    event_id: str
    depth_kind: str
    depth_reference: str
    duration_seconds: int
    area_km2: float
    gross_depth_mm: float

    @classmethod
    def from_quantities(
        cls,
        *,
        event_id: str,
        depth_kind: str,
        depth_reference: str,
        duration: Quantity,
        area: Quantity,
        gross_depth: Quantity,
    ) -> Self:
        """Create an independent parent target with explicit units."""
        require_instance(area, Quantity, "area")
        require_instance(duration, Quantity, "duration")
        require_instance(gross_depth, Quantity, "gross_depth")
        return cls(
            event_id=event_id,
            depth_kind=depth_kind,
            depth_reference=depth_reference,
            duration_seconds=duration.seconds(),
            area_km2=area.as_value("km2", kind="area"),
            gross_depth_mm=gross_depth.as_value("mm", kind="rainfall_depth"),
        )

    def __post_init__(self) -> None:
        _identity(self.event_id)
        _identity(self.depth_reference)
        if self.depth_kind not in ("historical", "scenario"):
            raise ValueError("Explicit historical or scenario parent identity required")
        if type(self.duration_seconds) is not int or self.duration_seconds <= 0:
            raise ValueError("Parent target duration must be positive integer seconds")
        if _number(self.area_km2) <= 0:
            raise ValueError("Parent target area must be positive")
        _number(self.gross_depth_mm)
        _number(self.volume_m3)

    @property
    def volume_m3(self) -> float:
        """Return the independently selected target volume in cubic metres."""
        return _volume(self.area_km2, self.gross_depth_mm)


def _check_spatial_basis(depth_kind: str, subareas: tuple[SubareaGrossDepth, ...]) -> None:
    _tuple(subareas)
    for area in subareas:
        if type(area) is not SubareaGrossDepth:
            raise ValueError("Expected a spatial depth receipt for every subarea")
        if depth_kind == "historical" and area.climate_factor != 1:
            raise ValueError("Historical rainfall cannot include a spatial climate adjustment")


@dataclass(frozen=True, slots=True)
class GrossStorm:
    """One event on a common integer-second clock; not a native model file."""

    event_id: str
    depth_kind: str
    depth_reference: str
    time_edges_seconds: tuple[int, ...]
    subareas: tuple[SubareaRainfall, ...]
    rainfall_kind: str = "gross"
    parent_target: ParentGrossTarget | None = None
    spatial_depths: tuple[SubareaGrossDepth, ...] = ()

    @classmethod
    def from_quantities(
        cls,
        *,
        event_id: str,
        depth_kind: str,
        depth_reference: str,
        time_edges: tuple[Quantity, ...],
        subareas: tuple[SubareaRainfall, ...],
        rainfall_kind: str = "gross",
        parent_target: ParentGrossTarget | None = None,
        spatial_depths: tuple[SubareaGrossDepth, ...] = (),
    ) -> Self:
        """Create a gross storm on the exact elapsed-second clock supplied by the caller."""
        require_items(time_edges, Quantity, "time_edges")
        return cls(
            event_id=event_id,
            depth_kind=depth_kind,
            depth_reference=depth_reference,
            time_edges_seconds=tuple(edge.seconds() for edge in time_edges),
            subareas=subareas,
            rainfall_kind=rainfall_kind,
            parent_target=parent_target,
            spatial_depths=spatial_depths,
        )

    def __post_init__(self) -> None:
        _identity(self.event_id)
        _identity(self.depth_reference)
        if self.rainfall_kind != "gross":
            raise ValueError("Only gross interval-depth rainfall is supported")
        if self.depth_kind not in ("historical", "scenario"):
            raise ValueError("Explicit historical or scenario depth identity required")
        _tuple(self.time_edges_seconds)
        _tuple(self.subareas)
        edges = self.time_edges_seconds
        if (
            len(edges) < 2
            or any(type(edge) is not int for edge in edges)
            or edges[0] != 0
            or any(start >= end for start, end in pairwise(edges))
        ):
            raise ValueError("Time edges must be strictly increasing integer seconds starting at zero")
        if not self.subareas or any(type(area) is not SubareaRainfall for area in self.subareas):
            raise ValueError("Explicit nonempty subarea rainfall required")
        if len({area.subarea_id for area in self.subareas}) != len(self.subareas):
            raise ValueError("Duplicate subarea identity")
        if any(len(area.depths_mm) != len(edges) - 1 for area in self.subareas):
            raise ValueError("Every subarea must cover exactly the common intervals")
        _check_spatial_basis(self.depth_kind, self.spatial_depths)
        if self.spatial_depths and (
            len(self.spatial_depths) != len(self.subareas)
            or any(
                (receipt.identifier, receipt.area_km2, receipt.gross_depth_mm)
                != (area.subarea_id, area.area_km2, area.gross_depth_mm)
                for receipt, area in zip(self.spatial_depths, self.subareas, strict=True)
            )
        ):
            raise ValueError("Spatial depth receipts differ from the ordered subarea rainfall")
        _number(self.total_area_km2)
        if not _close(self.total_volume_m3, _sum(self.interval_volumes_m3)):
            raise ValueError("Aggregate interval volume does not close")
        if _number(self.mean_depth_mm) == 0 and self.total_volume_m3 > 0:
            raise ValueError("Mean rainfall depth underflow")
        target = self.parent_target
        if target is not None:
            if type(target) is not ParentGrossTarget:
                raise ValueError("Expected an independent ParentGrossTarget")
            if (self.event_id, self.depth_kind, self.depth_reference, edges[-1]) != (
                target.event_id,
                target.depth_kind,
                target.depth_reference,
                target.duration_seconds,
            ):
                raise ValueError("Storm identity and duration must match the parent target")
            if not _close(self.total_area_km2, target.area_km2):
                raise ValueError("Storm physical area does not close to the parent target")
            if not _close(self.total_volume_m3, target.volume_m3):
                raise ValueError("Storm gross volume does not close to the parent target")
            if not _close(self.mean_depth_mm, target.gross_depth_mm):
                raise ValueError("Storm gross depth does not close to the parent target")

    @property
    def is_complete_storm(self) -> bool:
        """Identify the structured reference emitted by complete storm composition."""
        if not self.depth_reference.startswith("{"):
            return False
        try:
            reference = json.loads(self.depth_reference)
        except json.JSONDecodeError:
            return False  # Other single-line labels are opaque.
        return "complete_storm" in reference

    @property
    def parent_target_verified(self) -> bool:
        """True only when the independent numerical target passed construction checks."""
        return self.parent_target is not None

    @property
    def total_area_km2(self) -> float:
        """Return total physical subarea area in square kilometres."""
        return _sum(tuple(area.area_km2 for area in self.subareas))

    @property
    def interval_volumes_m3(self) -> tuple[float, ...]:
        """Return gross rainfall volumes in cubic metres on the common interval clock."""
        return tuple(
            _sum(tuple(_volume(area.area_km2, area.depths_mm[i]) for area in self.subareas))
            for i in range(len(self.time_edges_seconds) - 1)
        )

    @property
    def total_volume_m3(self) -> float:
        """Return total gross rainfall volume in cubic metres."""
        return _sum(tuple(area.volume_m3 for area in self.subareas))

    @property
    def mean_depth_mm(self) -> float:
        """Return area-weighted gross rainfall depth in millimetres."""
        return self.total_volume_m3 / 1000 / self.total_area_km2

    @property
    def uniform_timestep_seconds(self) -> int | None:
        """Return the common interval length in seconds, or None if intervals vary."""
        steps = {end - start for start, end in pairwise(self.time_edges_seconds)}
        return next(iter(steps)) if len(steps) == 1 else None

    def to_csv(self) -> str:
        """Deterministic long-form neutral interchange, not a TUFLOW BC CSV."""
        stream = io.StringIO(newline="")
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "event_id",
                "depth_kind",
                "depth_reference",
                "rainfall_kind",
                "subarea_id",
                "area_km2",
                "start_seconds",
                "end_seconds",
                "depth_mm",
                "gross_depth_mm",
            )
        )
        for area in self.subareas:
            for (start, end), depth in zip(pairwise(self.time_edges_seconds), area.depths_mm, strict=True):
                writer.writerow(
                    (
                        self.event_id,
                        self.depth_kind,
                        self.depth_reference,
                        self.rainfall_kind,
                        area.subarea_id,
                        area.area_km2,
                        start,
                        end,
                        depth,
                        area.gross_depth_mm,
                    )
                )
        return stream.getvalue()

    def write_csv(self, path: Path) -> None:
        """Create a new neutral CSV without overwriting an existing file."""
        if path.suffix.lower() != ".csv":
            raise ValueError("Neutral rainfall output requires a .csv extension")
        with staged_output(path) as staged:
            staged.write_text(self.to_csv(), encoding="utf-8", newline="")


def storm_from_series(
    *,
    event_id: str,
    depth_kind: str,
    depth_reference: str,
    series: tuple[tuple[str, float, RainfallSeries], ...],
) -> GrossStorm:
    """Project WP10 series without reapplying any rainfall factor.

    Parameters
    ----------
    event_id : str
        Identifier shared by all subareas of the event.
    depth_kind : str
        Rainfall stage represented by the supplied depths.
    depth_reference : str
        Evidence for the selected gross depths.
    series : tuple[tuple[str, float, RainfallSeries], ...]
        Ordered triples of subarea ID, area in square kilometres and rainfall series.

    Returns
    -------
    GrossStorm
        Gross rainfall increments in millimetres on the event clock.

    Notes
    -----
    The explicit subarea area is physical partition area, not the area used to
    select a temporal pattern. Partition/coverage verification belongs upstream.
    """
    _tuple(series)
    edges: tuple[int, ...] | None = None
    subareas: list[SubareaRainfall] = []
    for subarea_id, area_km2, rainfall in series:
        candidate = rainfall.time_edges_seconds
        if edges is not None and edges != candidate:
            raise ValueError("Subarea rainfall clocks differ")
        edges = candidate
        subareas.append(
            SubareaRainfall(
                subarea_id, area_km2, rainfall.gross_depth_mm, tuple(r.depth_mm for r in rainfall.intervals)
            )
        )
    if edges is None:
        raise ValueError("At least one rainfall series required")
    return GrossStorm(event_id, depth_kind, depth_reference, edges, tuple(subareas))


def storm_from_spatial_depths(
    *,
    event_id: str,
    depth_kind: str,
    depth_reference: str,
    subareas: tuple[SubareaGrossDepth, ...],
    duration_seconds: int,
    selection: SelectedPattern,
    timestep_seconds: int,
) -> GrossStorm:
    """Distribute already-selected spatial gross depths exactly once.

    Parameters
    ----------
    event_id : str
        Identifier shared by all subareas of the event.
    depth_kind : str
        Rainfall stage represented by the supplied depths.
    depth_reference : str
        Evidence for the selected gross depths.
    subareas : tuple[SubareaGrossDepth, ...]
        Subarea identifiers, physical areas and gross depths in millimetres.
    duration_seconds : int
        Selected storm duration in seconds.
    selection : SelectedPattern
        Previously selected temporal pattern for the parent event.
    timestep_seconds : int
        Requested rainfall interval in seconds.

    Returns
    -------
    GrossStorm
        Gross rainfall increments in millimetres on the event clock.

    Notes
    -----
    The caller binds the same spatial event and parent pattern, verifies the
    geometry/partition and retains the original method receipt. No
    normalisation, climate adjustment, ARF or pattern reselection occurs.
    Without an independent parent target this is a diagnostic-only storm;
    use design_storm_from_spatial_depths for a checked design candidate.
    """
    if type(duration_seconds) is not int or duration_seconds != selection.duration_seconds:
        raise ValueError("Spatial event duration must match selected temporal duration")
    _check_spatial_basis(depth_kind, subareas)
    if not subareas:
        raise ValueError("At least one spatial subarea required")
    series = rainfall_series(selection, subareas[0].gross_depth_mm, timestep_seconds)
    return _spatial_storm(event_id, depth_kind, depth_reference, subareas, series)


def _spatial_storm(
    event_id: str,
    depth_kind: str,
    depth_reference: str,
    subareas: tuple[SubareaGrossDepth, ...],
    series: RainfallSeries,
    parent: ParentGrossTarget | None = None,
) -> GrossStorm:
    edges = series.time_edges_seconds
    rows: list[SubareaRainfall] = []
    for area in subareas:
        _identity(area.identifier)
        _identity(area.geometry_sha256)
        physical_area = _number(area.area_km2)
        depth = _number(area.gross_depth_mm)
        volume = _number(area.gross_volume_mm_km2)
        if not _close(_volume(physical_area, depth), _volume(1, volume)):
            raise ValueError("Spatial subarea gross depth and volume do not close")
        rows.append(SubareaRainfall(area.identifier, physical_area, depth, series.interval_depths(depth)))
    storm = GrossStorm(
        event_id, depth_kind, depth_reference, edges, tuple(rows), parent_target=parent, spatial_depths=subareas
    )
    if not _close(storm.total_area_km2, _number(series.selection.catchment_area_km2)):
        raise ValueError("Spatial partition area must match selected temporal catchment area")
    if not _close(storm.total_volume_m3, _sum(tuple(_volume(1, area.gross_volume_mm_km2) for area in subareas))):
        raise ValueError("Spatial and temporal gross volumes do not close")
    return storm


def design_storm_from_series(
    *,
    parent: ParentGrossTarget,
    series: RainfallSeries,
    subareas: tuple[SubareaGrossDepth, ...] | None = None,
) -> GrossStorm:
    """Project an existing parent series onto its partition without selecting or sampling a pattern again.

    Parameters
    ----------
    parent : ParentGrossTarget
        Independent catchment area, duration and gross depth target.
    series : RainfallSeries
        Parent rainfall series retaining its original interval fractions.
    subareas : tuple[SubareaGrossDepth, ...], optional
        Subarea identifiers, physical areas and gross depths in millimetres.

    Returns
    -------
    GrossStorm
        Gross rainfall increments in millimetres on the event clock.

    Notes
    -----
    Use the unmodified series from generate_storm. Its original interval fractions
    define this event. The caller retains the pattern and applicability evidence.
    """
    if type(parent) is not ParentGrossTarget:
        raise ValueError("An independent ParentGrossTarget is required for design")
    if (
        parent.duration_seconds != series.selection.duration_seconds
        or not _close(parent.gross_depth_mm, _number(series.gross_depth_mm))
        or not _close(parent.area_km2, _number(series.selection.catchment_area_km2))
    ):
        raise ValueError("Rainfall series duration, gross depth or physical area differs from parent target")
    if subareas is not None:
        _check_spatial_basis(parent.depth_kind, subareas)
        return _spatial_storm(parent.event_id, parent.depth_kind, parent.depth_reference, subareas, series, parent)
    row = SubareaRainfall(
        parent.event_id,
        parent.area_km2,
        series.gross_depth_mm,
        tuple(interval.depth_mm for interval in series.intervals),
    )
    return GrossStorm(
        parent.event_id,
        parent.depth_kind,
        parent.depth_reference,
        series.time_edges_seconds,
        (row,),
        parent_target=parent,
    )


def design_storm_from_spatial_depths(
    *,
    parent: ParentGrossTarget,
    subareas: tuple[SubareaGrossDepth, ...],
    selection: SelectedPattern,
    timestep_seconds: int,
) -> GrossStorm:
    """Refuse a design candidate that does not conserve the independently selected parent target.

    Parameters
    ----------
    parent : ParentGrossTarget
        Independent catchment area, duration and gross depth target.
    subareas : tuple[SubareaGrossDepth, ...]
        Subarea identifiers, physical areas and gross depths in millimetres.
    selection : SelectedPattern
        Previously selected temporal pattern for the parent event.
    timestep_seconds : int
        Requested rainfall interval in seconds.

    Returns
    -------
    GrossStorm
        Gross rainfall increments in millimetres on the event clock.

    Notes
    -----
    The parent supplies event identity, duration, area and already adjusted
    gross depth. The caller retains the method and physical mapping evidence.
    No normalization, climate adjustment or engineering adoption occurs here.
    """
    if type(parent) is not ParentGrossTarget:
        raise ValueError("An independent ParentGrossTarget is required for design")
    if parent.duration_seconds != selection.duration_seconds:
        raise ValueError("Spatial event duration must match selected temporal duration")
    _tuple(subareas)
    series = rainfall_series(selection, parent.gross_depth_mm, timestep_seconds)
    return design_storm_from_series(parent=parent, series=series, subareas=subareas)


@dataclass(frozen=True, slots=True)
class RorbStormInputs:
    """Prepared codec arguments with original event and explicit model mapping.

    This is not an STM file or an assertion of native model acceptance.
    For a uniform event, pattern contains direct mm increments; otherwise it
    contains the unnormalised relative weights of one admitted source series.
    """

    storm: GrossStorm
    model_subarea_order: tuple[str, ...]
    timestep_hours: Decimal
    calculation_increments: int
    pattern_basis: Literal["direct_depth_mm", "relative_weights"]
    pattern: tuple[Decimal, ...]
    subarea_depths_mm: tuple[Decimal, ...]

    @property
    def canonical_subarea_ids(self) -> tuple[str, ...]:
        """Legacy STM maps depths by model order, not arbitrary source names."""
        return tuple(f"area_{index}" for index in range(1, len(self.model_subarea_order) + 1))


def _rorb_timestep(step_seconds: int, calculation_increments: int) -> Decimal:
    """Bound the encoded decimal-hour step over the complete routing horizon."""
    try:
        with localcontext(Context(prec=1000, rounding=ROUND_HALF_EVEN)):
            hours = (Decimal(step_seconds) / 3600).quantize(Decimal("0.000000000000001")).normalize()
        expected = step_seconds * calculation_increments
        limit = Fraction(1, 1_000_000)
        if (
            abs(Fraction(hours) * 3600 * calculation_increments - expected) > limit
            or abs(Fraction(float(hours)) * 3600 * calculation_increments - expected) > limit
        ):
            raise ValueError("RORB decimal-hour clock exceeds the one-microsecond routing-horizon bound")
    except (DecimalException, OverflowError) as exc:
        raise ValueError("RORB timestep cannot be represented in decimal hours") from exc
    return hours


def _relative_pattern(series: tuple[tuple[Decimal, ...], ...], totals: tuple[Decimal, ...]) -> tuple[Decimal, ...]:
    # Prefer the largest positive total. The source increments are the weights;
    # there is no rounding to percentages or redistribution to force closure.
    reference = max(range(len(series)), key=lambda index: totals[index])
    weights = series[reference]
    denominator = Fraction(totals[reference])
    relative_tolerance = Fraction(1, 10**12)
    fractions = tuple(Fraction(weight) / denominator for weight in weights)
    for values, total in zip(series, totals, strict=True):
        for expected, fraction in zip(values, fractions, strict=True):
            original = Fraction(expected)
            reconstructed = fraction * Fraction(total)
            if (original == 0) != (reconstructed == 0) or abs(reconstructed - original) > (
                relative_tolerance * max(original, reconstructed)
            ):
                raise ValueError("RORB weighted DESIGN requires one common proportional rainfall pattern")
    return weights


def prepare_rorb_inputs(
    storm: GrossStorm, model_subarea_order: tuple[str, ...], calculation_increments: int
) -> RorbStormInputs:
    """Prepare direct or weighted DESIGN inputs without invoking a native codec.

    Parameters
    ----------
    storm : GrossStorm
        Gross rainfall with subarea identifiers and time increments.
    model_subarea_order : tuple[str, ...]
        Complete subarea order verified against the CATG model.
    calculation_increments : int
        Number of model calculation increments in the run horizon.

    Returns
    -------
    RorbStormInputs
        Ordered DESIGN inputs and the mapping to model subareas.

    Notes
    -----
    The caller must supply the verified complete CATG subarea order; no spatial
    mapping is inferred. The bounded RORBwin 6.52 run horizon is separate from
    the rainfall horizon. A shortened final bin is not padded or resampled.
    """
    _tuple(model_subarea_order)
    for identifier in model_subarea_order:
        _identity(identifier)
    by_id = {area.subarea_id: area for area in storm.subareas}
    if len(model_subarea_order) != len(by_id) or set(model_subarea_order) != set(by_id):
        raise ValueError("RORB model order must identify every storm subarea exactly once")
    step_seconds = storm.uniform_timestep_seconds
    if step_seconds is None:
        raise ValueError("RORB DESIGN requires a uniform timestep")
    count = len(storm.time_edges_seconds) - 1
    if type(calculation_increments) is not int or not count <= calculation_increments <= 2000:
        raise ValueError("RORB run horizon must cover every rainfall bin and not exceed 2000 increments")
    hours = _rorb_timestep(step_seconds, calculation_increments)
    series = tuple(
        tuple(Decimal(str(depth)) for depth in by_id[identifier].depths_mm) for identifier in model_subarea_order
    )
    # All finite binary64 decimal spellings fit in this context even when the
    # event combines the smallest and largest magnitudes; reject inexact sums.
    with localcontext(Context(prec=1000)) as context:
        context.traps[Inexact] = True
        totals = tuple(sum(values, Decimal(0)) for values in series)
    if all(values == series[0] for values in series):
        return RorbStormInputs(
            storm, model_subarea_order, hours, calculation_increments, "direct_depth_mm", series[0], totals
        )
    weights = _relative_pattern(series, totals)
    return RorbStormInputs(
        storm, model_subarea_order, hours, calculation_increments, "relative_weights", weights, totals
    )


@dataclass(frozen=True, slots=True)
class RorbStormExport:
    """Canonical STM bytes and the associated original event/mapping receipt."""

    inputs: RorbStormInputs
    pyrorb_version: str
    payload: bytes

    def write_stm(self, path: Path) -> None:
        """Write a new STM without overwriting any existing model file."""
        if path.suffix.lower() != ".stm":
            raise ValueError("RORB storm output requires a .stm extension")
        with staged_output(path) as staged:
            staged.write_bytes(self.payload)


def _require_pyrorb(minimum: str, purpose: str) -> str:
    try:
        installed = version("pyrorb")
    except PackageNotFoundError as exc:
        raise ValueError(f"Install pmp-toolkit[models] for {purpose} export") from exc
    if Version(installed) < Version(minimum):
        raise ValueError(f"{purpose} export requires PyRORB >= {minimum}; run pip install --upgrade pyrorb")
    return installed


def render_rorb_stm(
    storm: GrossStorm,
    model_subarea_order: tuple[str, ...],
    calculation_increments: int,
    *,
    title: str,
) -> RorbStormExport:
    """Render the bounded direct/weighted DESIGN STM using released PyRORB.

    Parameters
    ----------
    storm : GrossStorm
        Gross rainfall with subarea identifiers and time increments.
    model_subarea_order : tuple[str, ...]
        Complete subarea order verified against the CATG model.
    calculation_increments : int
        Number of model calculation increments in the run horizon.
    title : str
        Descriptive title for the storm file.

    Returns
    -------
    RorbStormExport
        Rendered STM and evidence for the export.

    Notes
    -----
    This is a format adapter, not a model run or a physical CATG association
    check. Keep the returned receipt with the caller's verified model mapping.
    A storm without a verified parent target remains diagnostic-only.
    """
    inputs = prepare_rorb_inputs(storm, model_subarea_order, calculation_increments)
    _identity(title)
    if len(title) > 68 or not title.isascii() or not title.isprintable() or "," in title:
        raise ValueError("RORB title must be a printable ASCII single line, at most 68 characters, without commas")
    installed = _require_pyrorb("26.11.30.1", "RORB STM")
    try:
        from pyrorb.rorb_codec import serialize_design_stm, serialize_direct_design_stm
        from pyrorb.rorb_model import DirectDepthStorm, StormModel
    except ImportError as exc:
        raise ValueError("The installed PyRORB lacks the supported DESIGN STM codecs") from exc

    with localcontext(Context(prec=1000)):
        if inputs.pattern_basis == "direct_depth_mm":
            direct = DirectDepthStorm(
                title=title,
                timestep_hours=inputs.timestep_hours,
                calculation_increments=inputs.calculation_increments,
                interval_depths_mm=inputs.pattern,
            )
            payload = serialize_direct_design_stm(direct)
        else:
            weighted = StormModel(
                title=title,
                timestep_hours=inputs.timestep_hours,
                calculation_increments=inputs.calculation_increments,
                start_increment=0,
                percentages=inputs.pattern,
                depths_mm=inputs.subarea_depths_mm,
                subarea_ids=inputs.canonical_subarea_ids,
                pattern_basis="relative_weights",
            )
            payload = serialize_design_stm(weighted)
    return RorbStormExport(inputs, installed, payload)


@dataclass(frozen=True, slots=True)
class TuflowStormExport:
    """Canonical BC data boundary and its original gross storm and column mapping."""

    storm: GrossStorm
    column_mapping: tuple[tuple[str, str], ...]
    pyrorb_version: str
    boundary: PreparedRainfallBoundary

    def to_csv(self) -> str:
        """Return the canonical metric STEPPED rainfall boundary CSV."""
        return self.boundary.to_csv()

    def write_csv(self, path: Path) -> None:
        """Delegate exclusive creation to the canonical BC data writer."""
        with staged_output(path) as staged:
            self.boundary.write_csv(staged)

    def write_bc_files(self, database: Path, rainfall: Path, *, boundary_names: Mapping[str, str]) -> None:
        """Create a standalone TUFLOW BC database and its adjacent rainfall CSV.

        Parameters
        ----------
        database
            New BC database CSV. Existing model files are never updated.
        rainfall
            New data CSV in the same directory, referenced by filename.
        boundary_names
            Explicit mapping from each storm subarea ID to its model RF name.
            Names and data columns use simple ASCII identifiers for literal lookup.

        Raises
        ------
        ValueError
            For ambiguous names, incomplete mappings or incompatible paths.
        FileExistsError
            If either destination already exists.
        """
        if database.parent.resolve() != rainfall.parent.resolve():
            raise ValueError("BC database and rainfall must share a directory")
        if database.suffix.lower() != ".csv" or not re.fullmatch(
            r"[A-Za-z0-9_][A-Za-z0-9_.-]*[.]csv", rainfall.name, re.ASCII | re.IGNORECASE
        ):
            raise ValueError("Use CSV paths and a simple rainfall filename")
        if database.name.casefold() == rainfall.name.casefold():
            raise ValueError("BC database and rainfall filenames must be distinct")
        if set(boundary_names) != {source for source, _ in self.column_mapping}:
            raise ValueError("Provide a boundary name for every storm subarea and no others")
        rows: list[tuple[str, str, str, str]] = []
        seen: set[str] = set()
        for source, column in self.column_mapping:
            name = boundary_names[source]
            for label in (name, column):
                _identity(label)
                if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", label):
                    raise ValueError("Use simple literal BC names and rainfall columns")
            if name.casefold() in seen:
                raise ValueError("BC names must be unique ignoring case")
            seen.add(name.casefold())
            rows.append((name, rainfall.name, "Time_hours", column))
        with staged_outputs(rainfall, database) as staged:
            self.boundary.write_csv(staged[rainfall])
            with staged[database].open("x", encoding="ascii", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(("Name", "Source", "Column 1", "Column 2"))
                writer.writerows(rows)


def render_tuflow_csv(storm: GrossStorm, column_mapping: tuple[tuple[str, str], ...]) -> TuflowStormExport:
    """Render one gross interval-depth BC data file through released PyRORB.

    Map every source subarea to a unique caller-selected BC data column.
    The caller owns its physical boundary mapping; no geometry or BC
    database is inferred. A boundary-only dry tail is not a storm interval.
    A storm without a verified parent target remains diagnostic-only.
    """
    if storm.rainfall_kind != "gross":
        raise ValueError("Only gross rainfall can be exported to TUFLOW")
    _tuple(column_mapping)
    for pair in column_mapping:
        _tuple(pair)
        source_id, column = pair
        _identity(source_id)
        _identity(column)
    by_id = {area.subarea_id: area for area in storm.subareas}
    if len(column_mapping) != len(by_id) or {source_id for source_id, _ in column_mapping} != set(by_id):
        raise ValueError("TUFLOW column mapping must identify every storm subarea exactly once")
    if storm.uniform_timestep_seconds is None:
        raise ValueError("TUFLOW prepared rainfall requires a uniform timestep")
    installed = _require_pyrorb("26.11.30.1", "TUFLOW rainfall")
    try:
        from pyrorb.tuflow_rainfall import build_prepared_tuflow_rainfall
    except ImportError as exc:
        raise ValueError("The installed PyRORB lacks the supported prepared TUFLOW writer") from exc
    columns = tuple(column for _, column in column_mapping)
    depths = tuple(
        tuple(Decimal(str(depth)) for depth in by_id[source_id].depths_mm) for source_id, _ in column_mapping
    )
    boundary = build_prepared_tuflow_rainfall(
        kind="gross",
        columns=columns,
        time_edges_seconds=storm.time_edges_seconds,
        depths_mm=depths,
    )
    return TuflowStormExport(storm, column_mapping, installed, boundary)
