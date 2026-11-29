"""Standalone historical PMP scenario arithmetic; no automatic climate data admission."""

from dataclasses import dataclass
from enum import StrEnum
from math import fsum, isclose, isfinite
from typing import cast

from pmp_toolkit.core.models import DepthEstimate, Method, Season

# ARR v4.2 Table 1.6.5 duration classes, not a bundled rate table.
RATE_NODES_S = (3600, 5400, 7200, 10800, 16200, 21600, 32400, 43200, 64800, 86400)


def require_instance(value: object, expected: type[object], name: str) -> None:
    if type(value) is not expected:
        raise ValueError(f"{name} must be a {expected.__name__}")


def require_items(value: object, expected: type[object], name: str) -> None:
    if not isinstance(value, tuple):
        raise ValueError(f"{name} must be an immutable tuple")
    for item in cast(tuple[object, ...], value):
        require_instance(item, expected, name)


def require_number(value: object, name: str, *, nonnegative: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite real number")
    try:
        finite = isfinite(value)
    except OverflowError:
        finite = False
    if not finite or (nonnegative and value < 0):
        raise ValueError(f"{name} is outside its numeric domain")


def require_positive_int(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


def require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonblank text")


class RateChoice(StrEnum):
    LOWER = "lower"
    CENTRAL = "central"
    UPPER = "upper"


class DepthStage(StrEnum):
    ADJUSTED = "adjusted_mm"
    PRELIMINARY_ROUNDED = "preliminary_rounded_mm"
    CANDIDATE = "candidate_mm"
    ADOPTED = "adopted_mm"


@dataclass(frozen=True, slots=True)
class Evidence:
    """Caller-provided provenance; a review locator is not a toolkit admission."""

    source: str
    edition: str
    review_reference: str | None = None

    def __post_init__(self) -> None:
        require_text(self.source, "source")
        require_text(self.edition, "edition")
        if self.review_reference is not None:
            require_text(self.review_reference, "review reference")


@dataclass(frozen=True, slots=True)
class Period:
    start_year: int
    end_year: int

    def __post_init__(self) -> None:
        require_positive_int(self.start_year, "start year")
        require_positive_int(self.end_year, "end year")
        if self.end_year < self.start_year:
            raise ValueError("Reference period ends before it starts")


@dataclass(frozen=True, slots=True)
class HistoricalDepth:
    """Explicit unscaled gross historical depth; preserve the original stages."""

    case_id: str
    method: Method
    season: Season
    estimate: DepthEstimate
    stage: DepthStage
    baseline: Period
    evidence: Evidence

    def __post_init__(self) -> None:
        require_text(self.case_id, "case ID")
        require_instance(self.method, Method, "method")
        require_instance(self.season, Season, "season")
        require_instance(self.estimate, DepthEstimate, "historical depth")
        require_instance(self.stage, DepthStage, "depth stage")
        require_instance(self.baseline, Period, "historical baseline")
        require_instance(self.evidence, Evidence, "historical evidence")
        _ = self.depth_mm

    @property
    def depth_mm(self) -> float:
        match self.stage:
            case DepthStage.ADJUSTED:
                value = self.estimate.adjusted_mm
            case DepthStage.PRELIMINARY_ROUNDED:
                value = self.estimate.preliminary_rounded_mm
            case DepthStage.CANDIDATE:
                value = self.estimate.candidate_mm
            case DepthStage.ADOPTED:
                value = self.estimate.adopted_mm
        if value is None:
            raise ValueError("Selected historical depth stage is unavailable")
        return value


@dataclass(frozen=True, slots=True)
class RateRow:
    duration_s: int
    lower: float
    central: float
    upper: float

    def __post_init__(self) -> None:
        require_positive_int(self.duration_s, "rate duration")
        for rate in (self.lower, self.central, self.upper):
            require_number(rate, "rate (% per degree Celsius)", nonnegative=True)
        if not self.lower <= self.central <= self.upper:
            raise ValueError("Rate bounds must be ordered")

    def select(self, choice: RateChoice) -> float:
        require_instance(choice, RateChoice, "rate choice")
        return {RateChoice.LOWER: self.lower, RateChoice.CENTRAL: self.central, RateChoice.UPPER: self.upper}[choice]


@dataclass(frozen=True, slots=True)
class RateTable:
    rows: tuple[RateRow, ...]
    evidence: Evidence

    def __post_init__(self) -> None:
        require_items(self.rows, RateRow, "rate rows")
        require_instance(self.evidence, Evidence, "rate evidence")
        if tuple(row.duration_s for row in self.rows) != RATE_NODES_S:
            raise ValueError("Supply every standard duration class in order")

    def lookup(self, duration_s: int) -> RateRow:
        require_positive_int(duration_s, "storm duration")
        if duration_s <= RATE_NODES_S[0]:
            return self.rows[0]
        if duration_s >= RATE_NODES_S[-1]:
            return self.rows[-1]
        for row in self.rows:
            if row.duration_s == duration_s:
                return row
        raise ValueError("Unlisted storm duration: no qualified climate interpolation policy")


@dataclass(frozen=True, slots=True)
class Warming:
    """Global warming from a stated reference, with separate baseline correction.

    baseline_offset_c is historical-baseline temperature minus the temperature
    of reference_period. Subtract it from the supplied global warming.
    """

    scenario_id: str
    global_delta_c: float
    reference_period: Period
    baseline_offset_c: float
    evidence: Evidence
    offset_evidence: Evidence | None = None
    ssp: str | None = None
    horizon: Period | None = None

    def __post_init__(self) -> None:
        require_text(self.scenario_id, "scenario ID")
        require_number(self.global_delta_c, "global warming", nonnegative=True)
        require_number(self.baseline_offset_c, "baseline temperature offset")
        require_instance(self.reference_period, Period, "temperature reference period")
        require_instance(self.evidence, Evidence, "warming evidence")
        if self.offset_evidence is not None:
            require_instance(self.offset_evidence, Evidence, "offset evidence")
        if (self.ssp is None) != (self.horizon is None):
            raise ValueError("SSP and horizon must be supplied together")
        if self.ssp is not None:
            require_text(self.ssp, "SSP")
            require_instance(self.horizon, Period, "scenario horizon")

    def relative_to(self, baseline: Period) -> float:
        require_instance(baseline, Period, "historical baseline")
        if baseline == self.reference_period:
            if self.baseline_offset_c != 0:
                raise ValueError("Matching reference periods require zero offset")
        elif self.offset_evidence is None:
            raise ValueError("Different reference periods require explicit offset evidence")
        delta = self.global_delta_c - self.baseline_offset_c
        require_number(delta, "incremental warming", nonnegative=True)
        return delta


@dataclass(frozen=True, slots=True)
class ScenarioDepth:
    historical: HistoricalDepth
    warming: Warming
    rates: RateTable
    rate_row: RateRow
    rate_choice: RateChoice
    incremental_warming_c: float
    multiplier: float
    depth_mm: float
    development_only: bool


def require_review(evidence: tuple[Evidence, ...], development_only: bool) -> None:
    require_instance(development_only, bool, "development-only flag")
    if not development_only and any(item.review_reference is None for item in evidence):
        raise ValueError("Unreviewed inputs require explicit development-only mode")


def calculate_scenario(
    historical: HistoricalDepth,
    warming: Warming,
    rates: RateTable,
    choice: RateChoice,
    *,
    development_only: bool = False,
) -> ScenarioDepth:
    """Apply the ARR compound equation once, without modifying the historical case."""
    require_instance(historical, HistoricalDepth, "unscaled historical depth")
    require_instance(warming, Warming, "warming")
    require_instance(rates, RateTable, "rate table")
    evidence = (historical.evidence, warming.evidence, rates.evidence)
    if warming.offset_evidence is not None:
        evidence += (warming.offset_evidence,)
    require_review(evidence, development_only)
    delta = warming.relative_to(historical.baseline)
    row = rates.lookup(historical.estimate.duration_s)
    rate = row.select(choice)
    try:
        multiplier = (1 + rate / 100) ** delta
    except OverflowError as exc:
        raise ValueError("Climate factor exceeds finite range") from exc
    depth = historical.depth_mm * multiplier
    require_number(multiplier, "climate factor")
    require_number(depth, "scenario depth", nonnegative=True)
    return ScenarioDepth(historical, warming, rates, row, choice, delta, multiplier, depth, development_only)


@dataclass(frozen=True, slots=True)
class ScaledDepths:
    scenario: ScenarioDepth
    historical_mm: tuple[float, ...]
    scenario_mm: tuple[float, ...]
    areas_km2: tuple[float, ...] | None = None

    @property
    def historical_volume_m3(self) -> float | None:
        if self.areas_km2 is None:
            return None
        return fsum(d * a * 1000 for d, a in zip(self.historical_mm, self.areas_km2, strict=True))

    @property
    def scenario_volume_m3(self) -> float | None:
        if self.areas_km2 is None:
            return None
        return fsum(d * a * 1000 for d, a in zip(self.scenario_mm, self.areas_km2, strict=True))


def _closure(actual: float, expected: float) -> None:
    require_number(actual, "mass total", nonnegative=True)
    require_number(expected, "expected mass total", nonnegative=True)
    if not isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-9):
        raise ValueError("Gross depth/volume closure failed")


def scale_storm(
    scenario: ScenarioDepth,
    historical_mm: tuple[float, ...],
    *,
    areas_km2: tuple[float, ...] | None = None,
) -> ScaledDepths:
    """Scale temporal increments (sum) or spatial depths (area-weighted mean).

    Inputs must be the unscaled gross values for the selected historical stage.
    Keep the original interval/geometry identity with the caller's storm.
    """
    require_instance(scenario, ScenarioDepth, "scenario")
    require_instance(historical_mm, tuple, "historical depths")
    if not historical_mm:
        raise ValueError("Storm depths must not be empty")
    for depth in historical_mm:
        require_number(depth, "storm depth", nonnegative=True)
    adjusted = tuple(depth * scenario.multiplier for depth in historical_mm)
    for depth in adjusted:
        require_number(depth, "scaled storm depth", nonnegative=True)
    try:
        if areas_km2 is None:
            _closure(fsum(historical_mm), scenario.historical.depth_mm)
            _closure(fsum(adjusted), scenario.depth_mm)
        else:
            require_instance(areas_km2, tuple, "subarea areas")
            if len(areas_km2) != len(historical_mm):
                raise ValueError("Depth and area counts differ")
            for area in areas_km2:
                require_number(area, "subarea area")
                if area <= 0:
                    raise ValueError("Subareas must be positive")
            total = fsum(areas_km2)
            require_number(total, "total area")
            weights = tuple(area / total for area in areas_km2)
            _closure(fsum(d * w for d, w in zip(historical_mm, weights, strict=True)), scenario.historical.depth_mm)
            _closure(fsum(d * w for d, w in zip(adjusted, weights, strict=True)), scenario.depth_mm)
        result = ScaledDepths(scenario, historical_mm, adjusted, areas_km2)
        if areas_km2 is not None:
            historical_volume = result.historical_volume_m3
            future_volume = result.scenario_volume_m3
            assert historical_volume is not None and future_volume is not None
            _closure(future_volume, historical_volume * scenario.multiplier)
    except OverflowError as exc:
        raise ValueError("Storm mass exceeds finite range") from exc
    return result


def envelope_crossings(scenarios: tuple[ScenarioDepth, ...]) -> tuple[tuple[int, int], ...]:
    """Report adjacent decreasing scenario depths without reconciling them."""
    require_items(scenarios, ScenarioDepth, "scenario depths")
    if not scenarios:
        raise ValueError("Supply scenario depths")
    ordered = sorted(scenarios, key=lambda item: item.historical.estimate.duration_s)
    first = ordered[0]
    for item in ordered:
        if (
            item.historical.case_id != first.historical.case_id
            or item.historical.method != first.historical.method
            or item.historical.season != first.historical.season
            or item.historical.stage != first.historical.stage
            or item.historical.baseline != first.historical.baseline
            or item.warming != first.warming
            or item.rate_choice != first.rate_choice
            or item.rates != first.rates
            or item.development_only != first.development_only
        ):
            raise ValueError("Envelope must compare one historical case and scenario")
    crossings: list[tuple[int, int]] = []
    for left, right in zip(ordered, ordered[1:]):
        a, b = left.historical.estimate.duration_s, right.historical.estimate.duration_s
        if a == b:
            raise ValueError("Duplicate envelope duration")
        if right.depth_mm < left.depth_mm:
            crossings.append((a, b))
    return tuple(crossings)
