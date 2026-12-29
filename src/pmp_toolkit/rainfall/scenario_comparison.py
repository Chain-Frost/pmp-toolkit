"""Compare explicitly selected ARR sensitivities for one historical case."""

from dataclasses import dataclass

from pmp_toolkit.core.models import AssessmentResult
from pmp_toolkit.core.validation import require_instance, require_items, require_number, require_text
from pmp_toolkit.rainfall.climate import (
    DepthStage,
    Evidence,
    Period,
    ProjectionTable,
    RateChoice,
    RateTable,
    ScenarioDepth,
    TemperatureChoice,
    calculate_assessment_scenario,
)


@dataclass(frozen=True, slots=True)
class ScenarioSelection:
    """Specify one scenario, projection period, warming choice and rainfall rate choice."""

    scenario_id: str
    ssp: str
    horizon: Period
    temperature_choice: TemperatureChoice
    rate_choice: RateChoice

    def __post_init__(self) -> None:
        require_text(self.scenario_id, "scenario ID")
        require_text(self.ssp, "SSP")
        require_instance(self.horizon, Period, "projection horizon")
        require_instance(self.temperature_choice, TemperatureChoice, "temperature choice")
        require_instance(self.rate_choice, RateChoice, "rainfall-rate choice")


@dataclass(frozen=True, slots=True)
class ScenarioInput:
    """Text selections can be retained on rejection before conversion to typed values."""

    scenario_id: str
    ssp: str
    start_year: str
    end_year: str
    temperature_choice: str
    rate_choice: str

    def resolve(self) -> ScenarioSelection:
        """Validate the text fields and return a typed scenario selection."""
        return ScenarioSelection(
            self.scenario_id,
            self.ssp,
            Period(int(self.start_year), int(self.end_year)),
            TemperatureChoice(self.temperature_choice),
            RateChoice(self.rate_choice),
        )


@dataclass(frozen=True, slots=True)
class ScenarioChange:
    """Record the absolute and relative gross depth changes."""

    scenario: ScenarioDepth
    historical_depth_mm: float
    change_mm: float
    change_percent: float | None


@dataclass(frozen=True, slots=True)
class ScenarioComparisonRow:
    """Retain one scenario selection and its result or refusal."""

    selection: ScenarioSelection | ScenarioInput
    depths: tuple[ScenarioChange, ...]
    crossings: tuple[tuple[int, int], ...]
    refusal: str | None


@dataclass(frozen=True, slots=True)
class ScenarioComparison:
    """Retain the common historical case and independently evaluated scenario rows."""

    assessment: AssessmentResult
    case_id: str
    stage: DepthStage
    baseline: Period
    historical_evidence: Evidence
    baseline_offset_c: float
    offset_evidence: Evidence | None
    projection_reference_period: Period
    projection_evidence: Evidence
    rate_evidence: Evidence
    durations_s: tuple[int, ...] | None
    development_only: bool
    approximation_evidence: Evidence | None
    rows: tuple[ScenarioComparisonRow, ...]


def _change(result: ScenarioDepth) -> ScenarioChange:
    historical = result.historical.depth_mm
    change = result.depth_mm - historical
    percent = None if historical == 0 else (result.multiplier - 1) * 100
    if percent is not None:
        require_number(percent, "scenario percentage change")
    return ScenarioChange(result, historical, change, percent)


def compare_assessment_scenarios(
    assessment: AssessmentResult,
    case_id: str,
    stage: DepthStage,
    baseline: Period,
    evidence: Evidence,
    projections: ProjectionTable,
    rates: RateTable,
    selections: tuple[ScenarioSelection | ScenarioInput, ...],
    *,
    baseline_offset_c: float,
    offset_evidence: Evidence | None = None,
    durations_s: tuple[int, ...] | None = None,
    development_only: bool = False,
    approximation_evidence: Evidence | None = None,
) -> ScenarioComparison:
    """Replay each selection independently. Refused selections retain their reason.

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
    projections : ProjectionTable
        Temperature projections for the selected periods.
    rates : RateTable
        Duration-dependent rainfall change rates.
    selections : tuple[ScenarioSelection | ScenarioInput, ...]
        Ordered scenarios to evaluate independently.
    baseline_offset_c : float
        Temperature offset in degrees Celsius for the historical baseline.
    offset_evidence : Evidence, optional
        Source for the baseline temperature offset.
    durations_s : tuple[int, ...], optional
        Durations in seconds to project from the case.
    development_only : bool
        Allow development calculations on unreviewed cases.
    approximation_evidence : Evidence, optional
        Justification for the rate approximation when applicable.

    Returns
    -------
    ScenarioComparison
        Projection outcomes and any refusal reasons in selection order.
    """
    require_instance(assessment, AssessmentResult, "historical assessment")
    require_text(case_id, "historical case ID")
    require_instance(stage, DepthStage, "historical depth stage")
    require_instance(baseline, Period, "historical baseline")
    require_instance(evidence, Evidence, "historical evidence")
    require_instance(projections, ProjectionTable, "projection table")
    require_instance(rates, RateTable, "rainfall-rate table")
    require_number(baseline_offset_c, "baseline temperature offset")
    require_instance(development_only, bool, "development-only flag")
    if offset_evidence is not None:
        require_instance(offset_evidence, Evidence, "offset evidence")
    if approximation_evidence is not None:
        require_instance(approximation_evidence, Evidence, "approximation evidence")
    if type(selections) is not tuple or any(
        type(item) not in (ScenarioSelection, ScenarioInput) for item in selections
    ):
        raise ValueError("Scenario selections must be an immutable tuple of scenario inputs")
    if not selections or len({selection.scenario_id for selection in selections}) != len(selections):
        raise ValueError("Select at least one scenario with a unique ID")
    if durations_s is not None:
        require_items(durations_s, int, "duration selection")
        durations_s = tuple(sorted(durations_s))
    rows: list[ScenarioComparisonRow] = []
    for item in sorted(selections, key=lambda item: item.scenario_id):
        selection = item
        try:
            selection = item.resolve() if isinstance(item, ScenarioInput) else item
            warming = projections.warming(
                selection.scenario_id,
                selection.ssp,
                selection.horizon,
                selection.temperature_choice,
                baseline_offset_c=baseline_offset_c,
                offset_evidence=offset_evidence,
            )
            result = calculate_assessment_scenario(
                assessment,
                case_id,
                stage,
                baseline,
                evidence,
                warming,
                rates,
                selection.rate_choice,
                durations_s=durations_s,
                development_only=development_only,
                approximation_evidence=approximation_evidence,
            )
            depths = tuple(_change(depth) for depth in result.depths)
        except ValueError as error:
            rows.append(ScenarioComparisonRow(selection, (), (), str(error)))
        else:
            rows.append(ScenarioComparisonRow(selection, depths, result.crossings, None))
    return ScenarioComparison(
        assessment,
        case_id,
        stage,
        baseline,
        evidence,
        baseline_offset_c,
        offset_evidence,
        projections.reference_period,
        projections.evidence,
        rates.evidence,
        durations_s,
        development_only,
        approximation_evidence,
        tuple(rows),
    )
