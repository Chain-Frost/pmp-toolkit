"""Model-neutral gross interval rainfall for downstream model exports."""

import csv
import io
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, DecimalException, Inexact, localcontext
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
from itertools import pairwise
from math import fsum, isclose, isfinite
from pathlib import Path
from typing import Literal

from packaging.version import Version

from pmp_toolkit.rainfall.temporal import RainfallSeries


def _tuple(value: object) -> None:
    if not isinstance(value, tuple):
        raise ValueError("Expected an immutable tuple")


def _identity(value: object) -> None:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or any(c in value for c in "\r\n\0"):
        raise ValueError("Expected a nonblank, single-line identity without surrounding whitespace")


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a finite nonnegative number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError("Expected a finite nonnegative number") from exc
    if not isfinite(result) or result < 0:
        raise ValueError("Expected a finite nonnegative number")
    return result


def _sum(values: tuple[float, ...]) -> float:
    try:
        return _number(fsum(values))
    except OverflowError as exc:
        raise ValueError("Rainfall total is not representable") from exc


def _volume(area_km2: float, depth_mm: float) -> float:
    # 1 km² × 1 mm = 1,000 m³.
    result = _number(area_km2 * depth_mm * 1000)
    if area_km2 > 0 and depth_mm > 0 and result == 0:
        raise ValueError("Rainfall volume underflow")
    return result


def _close(actual: float, expected: float) -> bool:
    return isclose(actual, expected, rel_tol=1e-12, abs_tol=0)


@dataclass(frozen=True, slots=True)
class SubareaRainfall:
    """An already distributed gross depth and its ordered interval depths."""

    subarea_id: str
    area_km2: float
    gross_depth_mm: float
    depths_mm: tuple[float, ...]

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
        return _sum(self.depths_mm)

    @property
    def volume_m3(self) -> float:
        return _sum(tuple(_volume(self.area_km2, depth) for depth in self.depths_mm))


@dataclass(frozen=True, slots=True)
class GrossStorm:
    """One event on a common integer-second clock; not a native model file."""

    event_id: str
    depth_kind: str
    depth_reference: str
    time_edges_seconds: tuple[int, ...]
    subareas: tuple[SubareaRainfall, ...]
    rainfall_kind: str = "gross"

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
        _number(self.total_area_km2)
        if not _close(self.total_volume_m3, _sum(self.interval_volumes_m3)):
            raise ValueError("Aggregate interval volume does not close")
        if _number(self.mean_depth_mm) == 0 and self.total_volume_m3 > 0:
            raise ValueError("Mean rainfall depth underflow")

    @property
    def total_area_km2(self) -> float:
        return _sum(tuple(area.area_km2 for area in self.subareas))

    @property
    def interval_volumes_m3(self) -> tuple[float, ...]:
        return tuple(
            _sum(tuple(_volume(area.area_km2, area.depths_mm[i]) for area in self.subareas))
            for i in range(len(self.time_edges_seconds) - 1)
        )

    @property
    def total_volume_m3(self) -> float:
        return _sum(tuple(area.volume_m3 for area in self.subareas))

    @property
    def mean_depth_mm(self) -> float:
        return self.total_volume_m3 / 1000 / self.total_area_km2

    @property
    def uniform_timestep_seconds(self) -> int | None:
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
        payload = self.to_csv()
        with path.open("x", encoding="utf-8", newline="") as stream:
            stream.write(payload)


def storm_from_series(
    *,
    event_id: str,
    depth_kind: str,
    depth_reference: str,
    series: tuple[tuple[str, float, RainfallSeries], ...],
) -> GrossStorm:
    """Project WP10 series without reapplying any rainfall factor.

    The explicit subarea area is physical partition area, not the area used to
    select a temporal pattern. Partition/coverage verification belongs upstream.
    """
    _tuple(series)
    edges: tuple[int, ...] | None = None
    subareas: list[SubareaRainfall] = []
    for subarea_id, area_km2, rainfall in series:
        if not rainfall.intervals:
            raise ValueError("Missing rainfall intervals")
        candidate = (rainfall.intervals[0].start_seconds, *(row.end_seconds for row in rainfall.intervals))
        if (
            any(
                row.start_seconds != start or type(row.start_seconds) is not int
                for row, start in zip(rainfall.intervals, candidate[:-1], strict=True)
            )
            or candidate[-1] != rainfall.selection.duration_seconds
        ):
            raise ValueError("Rainfall intervals do not cover the declared duration contiguously")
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
        with path.open("xb") as stream:
            stream.write(self.payload)


def render_rorb_stm(
    storm: GrossStorm,
    model_subarea_order: tuple[str, ...],
    calculation_increments: int,
    *,
    title: str,
) -> RorbStormExport:
    """Render the bounded direct/weighted DESIGN STM using released PyRORB.

    This is a format adapter, not a model run or a physical CATG association
    check. Keep the returned receipt with the caller's verified model mapping.
    """
    inputs = prepare_rorb_inputs(storm, model_subarea_order, calculation_increments)
    _identity(title)
    if len(title) > 68 or not title.isascii() or not title.isprintable() or "," in title:
        raise ValueError("RORB title must be a printable ASCII single line, at most 68 characters, without commas")
    try:
        installed = version("pyrorb")
    except PackageNotFoundError as exc:
        raise ValueError("Install pmp-toolkit[models] for RORB STM export") from exc
    if Version(installed) < Version("26.11.29.1"):
        raise ValueError("RORB STM export requires PyRORB >= 26.11.29.1; upgrade pmp-toolkit[models]")
    try:
        from runoff_routing.rorb_codec import serialize_design_stm, serialize_direct_design_stm
        from runoff_routing.rorb_model import DirectDepthStorm, StormModel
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
