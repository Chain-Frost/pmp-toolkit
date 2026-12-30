"""Standalone historical PMP scenario arithmetic; no automatic climate data admission."""

from dataclasses import dataclass
from enum import StrEnum
from math import fsum, isclose, log

from pmp_toolkit.core.models import (
    AssessmentResult,
    CalculationStatus,
    DepthEstimate,
    Method,
    ResourceReference,
    ReviewStatus,
    Season,
)
from pmp_toolkit.core.validation import require_instance as require_instance
from pmp_toolkit.core.validation import require_items as require_items
from pmp_toolkit.core.validation import require_number as require_number
from pmp_toolkit.core.validation import require_positive_int as require_positive_int
from pmp_toolkit.core.validation import require_text as require_text
from pmp_toolkit.rainfall.temporal import RainfallInterval, RainfallSeries

# ARR v4.2 Table 1.6.5 duration classes, not a bundled rate table.
RATE_NODES_S = (3600, 5400, 7200, 10800, 16200, 21600, 32400, 43200, 64800, 86400)


class RateChoice(StrEnum):
    """Select the central, low or high rainfall scaling rate."""

    LOWER = "lower"
    CENTRAL = "central"
    UPPER = "upper"


class DepthStage(StrEnum):
    """Identify the historical gross depth stage to scale."""

    ADJUSTED = "adjusted_mm"
    PRELIMINARY_ROUNDED = "preliminary_rounded_mm"
    CANDIDATE = "candidate_mm"
    ADOPTED = "adopted_mm"

    def select(self, estimate: DepthEstimate) -> float:
        """Read the requested depth in millimetres without substituting another stage."""
        match self:
            case DepthStage.ADJUSTED:
                value = estimate.adjusted_mm
            case DepthStage.PRELIMINARY_ROUNDED:
                value = estimate.preliminary_rounded_mm
            case DepthStage.CANDIDATE:
                value = estimate.candidate_mm
            case DepthStage.ADOPTED:
                value = estimate.adopted_mm
        if value is None:
            raise ValueError("Selected historical depth stage is unavailable")
        return value


@dataclass(frozen=True, slots=True)
class Evidence:
    """Caller-provided provenance; a review locator is not a toolkit admission."""

    source: str
    edition: str
    review_reference: str | None = None
    resource: ResourceReference | None = None
    distribution: str | None = None

    def __post_init__(self) -> None:
        require_text(self.source, "source")
        require_text(self.edition, "edition")
        if self.review_reference is not None:
            require_text(self.review_reference, "review reference")
        if (self.resource is None) != (self.distribution is None):
            raise ValueError("Resource and distribution must be provided together")
        if self.resource is not None:
            require_instance(self.resource, ResourceReference, "source resource")
            if self.distribution not in ("public", "authorised-local", "synthetic"):
                raise ValueError("Unknown source distribution")


@dataclass(frozen=True, slots=True)
class Period:
    """Represent an inclusive range of calendar years."""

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
        """Return the selected unscaled historical gross depth in millimetres."""
        return self.stage.select(self.estimate)


@dataclass(frozen=True, slots=True)
class RateRow:
    """Represent one duration in seconds and its rainfall rates in percent per degree Celsius."""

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
        """Return the chosen rainfall scaling rate in percent per degree Celsius."""
        require_instance(choice, RateChoice, "rate choice")
        return {RateChoice.LOWER: self.lower, RateChoice.CENTRAL: self.central, RateChoice.UPPER: self.upper}[choice]


@dataclass(frozen=True, slots=True)
class RateTable:
    """Hold source-supported rainfall scaling rates indexed by exact duration."""

    rows: tuple[RateRow, ...]
    evidence: Evidence

    def __post_init__(self) -> None:
        require_items(self.rows, RateRow, "rate rows")
        require_instance(self.evidence, Evidence, "rate evidence")
        if tuple(row.duration_s for row in self.rows) != RATE_NODES_S:
            raise ValueError("Supply every standard duration class in order")

    def lookup(self, duration_s: int) -> RateRow:
        """Return the source rate row for an exact duration in seconds."""
        require_positive_int(duration_s, "storm duration")
        if duration_s <= RATE_NODES_S[0]:
            return self.rows[0]
        if duration_s >= RATE_NODES_S[-1]:
            return self.rows[-1]
        for row in self.rows:
            if row.duration_s == duration_s:
                return row
        raise ValueError("Unlisted storm duration: no qualified climate interpolation policy")


class TemperatureChoice(StrEnum):
    """Select a central, low or high global warming projection."""

    LOWER = "lower"
    CENTRAL = "central"
    UPPER = "upper"


@dataclass(frozen=True, slots=True)
class ProjectionRow:
    """One global temperature projection, not rainfall-rate uncertainty."""

    ssp: str
    horizon: Period
    lower_c: float
    central_c: float
    upper_c: float

    def __post_init__(self) -> None:
        require_text(self.ssp, "SSP")
        require_instance(self.horizon, Period, "scenario horizon")
        for value in (self.lower_c, self.central_c, self.upper_c):
            require_number(value, "temperature projection", nonnegative=True)
        if not self.lower_c <= self.central_c <= self.upper_c:
            raise ValueError("Temperature projection bounds must be ordered")

    def select(self, choice: TemperatureChoice) -> float:
        """Return the chosen global warming projection in degrees Celsius."""
        require_instance(choice, TemperatureChoice, "temperature choice")
        return {
            TemperatureChoice.LOWER: self.lower_c,
            TemperatureChoice.CENTRAL: self.central_c,
            TemperatureChoice.UPPER: self.upper_c,
        }[choice]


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
    projection: ProjectionRow | None = None
    temperature_choice: TemperatureChoice | None = None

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
        if (self.projection is None) != (self.temperature_choice is None):
            raise ValueError("Projection and temperature choice must be supplied together")
        if self.projection is not None and self.temperature_choice is not None:
            require_instance(self.projection, ProjectionRow, "projection")
            if (self.ssp, self.horizon, self.global_delta_c) != (
                self.projection.ssp,
                self.projection.horizon,
                self.projection.select(self.temperature_choice),
            ):
                raise ValueError("Warming does not match selected projection")

    def relative_to(self, baseline: Period) -> float:
        """Return global warming relative to the requested historical baseline in degrees Celsius."""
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
class ProjectionTable:
    """Hold source-supported global warming projections by scenario and period."""

    reference_period: Period
    rows: tuple[ProjectionRow, ...]
    evidence: Evidence

    def __post_init__(self) -> None:
        require_instance(self.reference_period, Period, "temperature reference")
        require_items(self.rows, ProjectionRow, "projection rows")
        require_instance(self.evidence, Evidence, "projection evidence")
        keys = {(row.ssp, row.horizon) for row in self.rows}
        if not self.rows or len(keys) != len(self.rows):
            raise ValueError("Projection rows must be nonempty and unique")

    def warming(
        self,
        scenario_id: str,
        ssp: str,
        horizon: Period,
        choice: TemperatureChoice,
        *,
        baseline_offset_c: float,
        offset_evidence: Evidence | None = None,
    ) -> Warming:
        """Exact pathway and horizon selection; no inferred/interpolated projection."""
        require_text(ssp, "SSP")
        require_instance(horizon, Period, "scenario horizon")
        for row in self.rows:
            if (row.ssp, row.horizon) == (ssp, horizon):
                return Warming(
                    scenario_id,
                    row.select(choice),
                    self.reference_period,
                    baseline_offset_c,
                    self.evidence,
                    offset_evidence,
                    ssp,
                    horizon,
                    row,
                    choice,
                )
        raise ValueError("Requested SSP/horizon projection is unavailable")


@dataclass(frozen=True, slots=True)
class RateBracket:
    """Development-only log-duration interpolation between published neighbours."""

    lower: RateRow
    upper: RateRow
    fraction: float


def approximate_rate(rates: RateTable, duration_s: int) -> tuple[RateRow, RateBracket]:
    """Interpolate development-only rates in log-duration space.

    Parameters
    ----------
    rates : RateTable
        Source rates in percent per degree Celsius.
    duration_s : int
        Positive duration in seconds strictly between consecutive source nodes.

    Returns
    -------
    RateRow
        Interpolated low, central and high rates.
    RateBracket
        Source nodes and dimensionless interpolation fraction.

    Notes
    -----
    This numerical approximation is outside the published ARR rate selection.
    Exact nodes are handled by the rate table.
    """
    require_instance(rates, RateTable, "rate table")
    require_positive_int(duration_s, "storm duration")
    for left, right in zip(rates.rows, rates.rows[1:]):
        if left.duration_s < duration_s < right.duration_s:
            fraction = log(duration_s / left.duration_s) / log(right.duration_s / left.duration_s)

            def interpolate(a: float, b: float) -> float:
                return (1 - fraction) * a + fraction * b

            return (
                RateRow(
                    duration_s,
                    interpolate(left.lower, right.lower),
                    interpolate(left.central, right.central),
                    interpolate(left.upper, right.upper),
                ),
                RateBracket(left, right, fraction),
            )
    raise ValueError("Approximation requires a duration strictly between published nodes")


@dataclass(frozen=True, slots=True)
class ScenarioDepth:
    """Record the historical depth, warming, chosen rate and resulting scenario depth."""

    historical: HistoricalDepth
    warming: Warming
    rates: RateTable
    rate_row: RateRow
    rate_choice: RateChoice
    incremental_warming_c: float
    multiplier: float
    depth_mm: float
    development_only: bool
    approximation_evidence: Evidence | None = None
    rate_bracket: RateBracket | None = None


def require_review(evidence: tuple[Evidence, ...], development_only: bool) -> None:
    """Require reviewed evidence for assessment calculations.

    Parameters
    ----------
    evidence : tuple of Evidence
        Source records supporting the requested calculation.
    development_only : bool
        Permit unreviewed evidence in a development-only calculation.

    Raises
    ------
    ValueError
        If a required review is missing.
    """
    require_instance(development_only, bool, "development-only flag")
    if not development_only and any(
        item.review_reference is None or item.distribution == "synthetic" for item in evidence
    ):
        raise ValueError("Unreviewed inputs require explicit development-only mode")


def calculate_scenario(
    historical: HistoricalDepth,
    warming: Warming,
    rates: RateTable,
    choice: RateChoice,
    *,
    development_only: bool = False,
    approximation_evidence: Evidence | None = None,
) -> ScenarioDepth:
    """Apply the ARR compound rainfall adjustment to a historical gross depth.

    Parameters
    ----------
    historical : HistoricalDepth
        Selected unscaled historical depth in millimetres and its baseline period.
    warming : Warming
        Global warming in degrees Celsius and evidence for the baseline correction.
    rates : RateTable
        Source rates in percent per degree Celsius, keyed by duration in seconds.
    choice : RateChoice
        Explicit low, central or high rate from the applicable row.
    development_only : bool, optional
        Permit use of unreviewed source evidence.
    approximation_evidence : Evidence or None, optional
        Evidence authorising development-only interpolation between rate nodes.

    Returns
    -------
    ScenarioDepth
        Unrounded depth in millimetres with the historical input and scaling
        provenance retained.

    Raises
    ------
    ValueError
        If the requested duration or baseline is unsupported, evidence is
        insufficient for the selected mode, or the adjusted depth is invalid.

    Notes
    -----
    Multiply the historical depth by (1 + rate / 100) raised to the
    incremental warming above its baseline. Use one rate and one warming
    value per calculation.

    References
    ----------
    Australian Rainfall and Runoff, Book 1 v4.2, section 6.4.1, Eq. 1.6.1.
    """
    require_instance(historical, HistoricalDepth, "unscaled historical depth")
    require_instance(warming, Warming, "warming")
    require_instance(rates, RateTable, "rate table")
    evidence = (historical.evidence, warming.evidence, rates.evidence)
    if warming.offset_evidence is not None:
        evidence += (warming.offset_evidence,)
    require_review(evidence, development_only)
    delta = warming.relative_to(historical.baseline)
    duration = historical.estimate.duration_s
    bracket: RateBracket | None = None
    if approximation_evidence is not None:
        require_instance(approximation_evidence, Evidence, "approximation evidence")
        if not development_only:
            raise ValueError("Log-duration rate approximation is development-only pending independent review")
    if approximation_evidence is not None and RATE_NODES_S[0] < duration < RATE_NODES_S[-1]:
        if duration not in RATE_NODES_S:
            row, bracket = approximate_rate(rates, duration)
        else:
            row = rates.lookup(duration)
    else:
        row = rates.lookup(duration)
    rate = row.select(choice)
    try:
        multiplier = (1 + rate / 100) ** delta
    except OverflowError as exc:
        raise ValueError("Climate factor exceeds finite range") from exc
    depth = historical.depth_mm * multiplier
    require_number(multiplier, "climate factor")
    require_number(depth, "scenario depth", nonnegative=True)
    return ScenarioDepth(
        historical,
        warming,
        rates,
        row,
        choice,
        delta,
        multiplier,
        depth,
        development_only,
        approximation_evidence,
        bracket,
    )


@dataclass(frozen=True, slots=True)
class ScaledDepths:
    """Record scaled depths in millimetres, with physical areas when supplied."""

    scenario: ScenarioDepth
    historical_mm: tuple[float, ...]
    scenario_mm: tuple[float, ...]
    areas_km2: tuple[float, ...] | None = None

    @property
    def historical_volume_m3(self) -> float | None:
        """Return historical rainfall volume in cubic metres when areas are known."""
        if self.areas_km2 is None:
            return None
        return fsum(d * a * 1000 for d, a in zip(self.historical_mm, self.areas_km2, strict=True))

    @property
    def scenario_volume_m3(self) -> float | None:
        """Return scenario rainfall volume in cubic metres when areas are known."""
        if self.areas_km2 is None:
            return None
        return fsum(d * a * 1000 for d, a in zip(self.scenario_mm, self.areas_km2, strict=True))


def _closure(actual: float, expected: float) -> None:
    require_number(actual, "mass total", nonnegative=True)
    require_number(expected, "expected mass total", nonnegative=True)
    if not isclose(actual, expected, rel_tol=1e-12, abs_tol=0):
        raise ValueError("Gross depth/volume closure failed")


def scale_storm(
    scenario: ScenarioDepth,
    historical_mm: tuple[float, ...],
    *,
    areas_km2: tuple[float, ...] | None = None,
) -> ScaledDepths:
    """Scale temporal increments (sum) or spatial depths (area-weighted mean).

    Parameters
    ----------
    scenario : ScenarioDepth
        Target scenario and its reviewed historical depth stage.
    historical_mm : tuple[float, ...]
        Unscaled interval increments or subarea depths in millimetres.
    areas_km2 : tuple[float, ...], optional
        Physical areas in square kilometres in depth order. Omit for temporal increments.

    Returns
    -------
    ScaledDepths
        Original and adjusted increments or depths in millimetres with closure evidence.

    Notes
    -----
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
            or item.approximation_evidence != first.approximation_evidence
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


@dataclass(frozen=True, slots=True)
class AssessmentScenario:
    """Separate scenario result linked to the complete, untouched historical assessment."""

    assessment: AssessmentResult
    case_id: str
    depths: tuple[ScenarioDepth, ...]
    crossings: tuple[tuple[int, int], ...]


def calculate_assessment_scenario(
    assessment: AssessmentResult,
    case_id: str,
    stage: DepthStage,
    baseline: Period,
    evidence: Evidence,
    warming: Warming,
    rates: RateTable,
    choice: RateChoice,
    *,
    durations_s: tuple[int, ...] | None = None,
    development_only: bool = False,
    approximation_evidence: Evidence | None = None,
) -> AssessmentScenario:
    """Calculate a separate case projection, with no re-execution or adoption.

    Parameters
    ----------
    assessment : AssessmentResult
        Original historical assessment to retain unchanged.
    case_id : str
        Identifier of the method case to project.
    stage : DepthStage
        Historical rainfall stage to which the change applies.
    baseline : Period
        Reference period for historical rainfall.
    evidence : Evidence
        Source and justification for the baseline selection.
    warming : Warming
        Selected temperature change and provenance.
    rates : RateTable
        Duration-dependent rainfall change rates.
    choice : RateChoice
        Rule for choosing the applicable rate.
    durations_s : tuple[int, ...], optional
        Durations in seconds to project from the case.
    development_only : bool
        Allow development calculations on unreviewed cases.
    approximation_evidence : Evidence, optional
        Justification for the rate approximation when applicable.

    Returns
    -------
    AssessmentScenario
        Separate projection retaining the source case and historical depth stage.
    """
    require_instance(assessment, AssessmentResult, "historical assessment")
    require_text(case_id, "case ID")
    case = next((item for item in assessment.cases if item.case_id == case_id), None)
    if case is None or case.calculation is not CalculationStatus.COMPUTED:
        raise ValueError("Select an existing complete computed historical case")
    if not development_only and case.review not in (ReviewStatus.REVIEWED, ReviewStatus.ADOPTED):
        raise ValueError("Unreviewed historical assessment requires development-only mode")
    available = {estimate.duration_s: estimate for estimate in case.depths}
    if durations_s is None:
        durations_s = tuple(sorted(available))
    require_items(durations_s, int, "duration selection")
    if not durations_s or len(set(durations_s)) != len(durations_s) or not set(durations_s) <= available.keys():
        raise ValueError("Select unique available historical durations")
    result = tuple(
        calculate_scenario(
            HistoricalDepth(case.case_id, case.method, case.season, available[duration], stage, baseline, evidence),
            warming,
            rates,
            choice,
            development_only=development_only,
            approximation_evidence=approximation_evidence,
        )
        for duration in sorted(durations_s)
    )
    return AssessmentScenario(assessment, case_id, result, envelope_crossings(result))


@dataclass(frozen=True, slots=True)
class ScenarioRainfallSeries:
    """Keep original gross series, time/selection identity and scenario distinct."""

    scenario: ScenarioDepth
    historical: RainfallSeries
    intervals: tuple[RainfallInterval, ...]

    @property
    def gross_depth_mm(self) -> float:
        """Return the scenario gross rainfall depth in millimetres."""
        return self.scenario.depth_mm


def scale_temporal_series(scenario: ScenarioDepth, historical: RainfallSeries) -> ScenarioRainfallSeries:
    """Scale existing increments once using the full event-duration factor."""
    require_instance(scenario, ScenarioDepth, "scenario")
    require_instance(historical, RainfallSeries, "unscaled historical rainfall series")
    selection = historical.selection
    source = scenario.historical
    duration = source.estimate.duration_s
    if (
        selection.duration_seconds != duration
        or selection.method is not source.method
        or (selection.season is not None and selection.season is not source.season.kind)
        or (selection.season is None and source.method is not Method.GSDM)
    ):
        raise ValueError("Historical series method, season or duration differs from scenario")
    _closure(historical.gross_depth_mm, source.depth_mm)
    require_items(historical.intervals, RainfallInterval, "historical intervals")
    scaled = scale_storm(scenario, tuple(row.depth_mm for row in historical.intervals))
    previous_end = 0
    previous_fraction = 0.0
    output: list[RainfallInterval] = []
    for row, depth in zip(historical.intervals, scaled.scenario_mm, strict=True):
        require_instance(row.start_seconds, int, "interval start")
        require_positive_int(row.end_seconds, "interval end")
        if row.start_seconds != previous_end or not previous_end < row.end_seconds <= duration:
            raise ValueError("Historical intervals must form a contiguous event")
        cumulative = selection.pattern.cumulative_at(row.end_seconds / duration)
        _closure(row.fraction, cumulative - previous_fraction)
        _closure(row.depth_mm, historical.gross_depth_mm * row.fraction)
        _closure(row.cumulative_depth_mm, historical.gross_depth_mm * cumulative)
        output.append(
            RainfallInterval(
                row.start_seconds,
                row.end_seconds,
                row.fraction,
                depth,
                row.cumulative_depth_mm * scenario.multiplier,
            )
        )
        previous_end = row.end_seconds
        previous_fraction = cumulative
    if previous_end != duration:
        raise ValueError("Historical intervals must span the full event")
    _closure(output[-1].cumulative_depth_mm, scenario.depth_mm)
    return ScenarioRainfallSeries(scenario, historical, tuple(output))
