"""Climate and seasonal worksheets from canonical results, without new calculations."""

import csv
import io
import json
from dataclasses import asdict, dataclass

from pmp_toolkit.core.codec import result_to_json
from pmp_toolkit.rainfall.climate import (
    AssessmentScenario,
    HistoricalDepth,
    ScaledDepths,
    ScenarioDepth,
    ScenarioRainfallSeries,
)
from pmp_toolkit.rainfall.seasonal import MonthlyDepth
from pmp_toolkit.reporting import (
    ReportAppendix,
    ReportCell,
    ReportData,
    ReportDepthRow,
    ReportSection,
    ReportTable,
    assessment_report_data,
)

_REVIEW = "review_required"
_NOTE = (
    "Historical and scenario values are separate gross rainfall results. "
    "The selected historical stage is not scenario adoption. Rainfall-rate and "
    "temperature selections are separate uncertainties, not a joint confidence interval. "
    "Source review references do not establish engineering acceptance."
)


def _reference(value: str) -> None:
    if not value.strip():
        raise ValueError("Event reference must be nonblank")


def _manifest(kind: str, event_reference: str, record: object) -> str:
    return (
        json.dumps(
            {
                "schema_version": 1,
                "kind": kind,
                "event_reference": event_reference,
                "review": _REVIEW,
                "record": record,
            },
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )


def _csv(headers: tuple[str, ...], rows: tuple[tuple[ReportCell, ...], ...]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue()


def _historical_rows(source: HistoricalDepth) -> tuple[ReportDepthRow, ...]:
    depth = source.estimate
    rows = [
        ReportDepthRow(source.case_id, "computed", _REVIEW, depth.duration_s, "raw", raw.component, raw.depth_mm)
        for raw in depth.raw_depths
    ]
    rows.extend(
        ReportDepthRow(source.case_id, "computed", _REVIEW, depth.duration_s, stage, None, value)
        for stage, value in (
            ("adjusted", depth.adjusted_mm),
            ("preliminary_rounded", depth.preliminary_rounded_mm),
            ("candidate", depth.candidate_mm),
            ("adopted", depth.adopted_mm),
        )
    )
    return tuple(rows)


def _scenario_evidence(result: ScenarioDepth) -> dict[str, object]:
    historical = asdict(result.historical)
    del historical["estimate"]
    return {
        "historical": historical,
        "warming": asdict(result.warming),
        "rate_evidence": asdict(result.rates.evidence),
        "rate_row": asdict(result.rate_row),
        "rate_choice": result.rate_choice,
        "development_only": result.development_only,
        "approximation_evidence": None
        if result.approximation_evidence is None
        else asdict(result.approximation_evidence),
        "rate_bracket": None if result.rate_bracket is None else asdict(result.rate_bracket),
    }


@dataclass(frozen=True, slots=True)
class ScenarioReportData:
    """Original scenario, historical report and climate appendix with independent exports."""

    result: ScenarioDepth | AssessmentScenario
    report: ReportData
    appendix: ReportAppendix
    manifest_json: str
    depths_csv: str


def scenario_report_data(result: ScenarioDepth | AssessmentScenario, *, event_reference: str) -> ScenarioReportData:
    """Preserve all historical cases and show only the scenario depths actually calculated.

    An AssessmentScenario may select a subset of one complete historical case.
    Other cases, blocked/partial states and unselected durations remain visible;
    missing scenario values are never inferred or filled with historical depths.
    """
    _reference(event_reference)
    if isinstance(result, AssessmentScenario):
        if not result.depths:
            raise ValueError("Assessment scenario has no calculated depths")
        scenarios = result.depths
        baseline_report = assessment_report_data(result.assessment)
        selected_case = next((case for case in result.assessment.cases if case.case_id == result.case_id), None)
        if selected_case is None:
            raise ValueError("Scenario case is absent from its historical assessment")
        estimates = {depth.duration_s: depth for depth in selected_case.depths}
        durations = tuple(item.historical.estimate.duration_s for item in scenarios)
        if len(set(durations)) != len(durations):
            raise ValueError("Scenario durations must be unique")
        for scenario in scenarios:
            source = scenario.historical
            if (
                source.case_id != selected_case.case_id
                or source.method != selected_case.method
                or source.season != selected_case.season
                or estimates.get(source.estimate.duration_s) != source.estimate
            ):
                raise ValueError("Scenario and historical assessment receipts differ")
        canonical = asdict(result)
        canonical["assessment"] = json.loads(result_to_json(result.assessment))
        coverage: tuple[tuple[ReportCell, ...], ...] = tuple(
            (
                case.case_id,
                duration,
                case.calculation,
                "projected" if case.case_id == result.case_id and duration in durations else "not_projected",
            )
            for case in result.assessment.cases
            for duration in sorted(
                set(result.assessment.request.durations_s or ()) | {depth.duration_s for depth in case.depths}
            )
        )
        # A blocked case with no requested durations still needs an explicit record.
        coverage += tuple(
            (case.case_id, None, case.calculation, "not_projected")
            for case in result.assessment.cases
            if not case.depths and not result.assessment.request.durations_s
        )
        historical_sections = baseline_report.sections
        historical_evidence = baseline_report.evidence
        crossings = result.crossings
    else:
        scenarios = (result,)
        canonical = asdict(result)
        historical_evidence = asdict(result.historical)
        historical_sections = (
            ReportSection("Historical depth", historical_evidence, _historical_rows(result.historical)),
        )
        coverage = ((result.historical.case_id, result.historical.estimate.duration_s, "computed", "projected"),)
        crossings = ()

    rows: tuple[tuple[ReportCell, ...], ...] = tuple(
        (
            item.historical.case_id,
            item.warming.scenario_id,
            item.historical.estimate.duration_s,
            item.historical.stage,
            item.historical.depth_mm,
            item.rate_choice,
            item.rate_row.select(item.rate_choice),
            item.incremental_warming_c,
            item.multiplier,
            item.depth_mm,
        )
        for item in scenarios
    )
    csv_text = _csv(
        (
            "case_id",
            "scenario_id",
            "duration_s",
            "historical_stage",
            "historical_depth_mm",
            "rate_choice",
            "rate_percent_per_deg_c",
            "incremental_warming_c",
            "multiplier",
            "scenario_depth_mm",
        ),
        rows,
    )
    evidence: dict[str, object] = {
        "event_reference": event_reference,
        "review": _REVIEW,
        "note": _NOTE,
        "duration_evidence": [_scenario_evidence(item) for item in scenarios],
        "scenario_crossings": crossings,
    }
    appendix = ReportAppendix(
        f"Climate scenario rainfall {event_reference}",
        evidence,
        (
            ReportTable(
                "Historical and scenario gross depths",
                ("Duration (s)", "Historical stage", "Historical (mm)", "Scenario (mm)"),
                tuple((row[2], row[3], row[4], row[9]) for row in rows),
                (30, 45, 42, 43),
            ),
            ReportTable(
                "Selected climate factors",
                ("Duration (s)", "Rate choice", "Rate (%/°C)", "Increment (°C)", "Multiplier"),
                tuple((row[2], row[5], row[6], row[7], row[8]) for row in rows),
                (28, 28, 34, 35, 35),
            ),
            ReportTable(
                "Scenario projection coverage",
                ("Historical case", "Duration (s)", "Calculation", "Scenario projection"),
                coverage,
                (45, 30, 40, 45),
            ),
        ),
    )
    scenario_rows = tuple(
        ReportDepthRow(
            item.historical.case_id,
            "computed",
            _REVIEW,
            item.historical.estimate.duration_s,
            "scenario",
            item.warming.scenario_id,
            item.depth_mm,
        )
        for item in scenarios
    )
    scenario_rows += tuple(
        ReportDepthRow(str(row[0]), str(row[2]), _REVIEW, row[1], "not_projected", None, None)
        for row in coverage
        if row[3] == "not_projected" and (isinstance(row[1], int) or row[1] is None)
    )
    scenario_sections: list[ReportSection] = []
    for historical_section in historical_sections:
        case_id = historical_section.rows[0].record_id
        case_rows = tuple(row for row in scenario_rows if row.record_id == case_id)
        if not case_rows:
            continue
        case_evidence: dict[str, object] = {
            "case_id": case_id,
            "event_reference": event_reference,
            "note": _NOTE,
            "duration_evidence": [_scenario_evidence(item) for item in scenarios if item.historical.case_id == case_id],
            "projection_note": "Only scenario rows have calculated scenario depths; not_projected is unavailable.",
        }
        scenario_sections.append(
            ReportSection(
                f"Climate scenario projection {case_id}",
                case_evidence,
                case_rows,
                historical_section.applicability,
                historical_section.availability,
            )
        )
    sections = historical_sections + tuple(scenario_sections)
    manifest = _manifest("climate_scenario_report", event_reference, canonical)
    plot_rows: tuple[tuple[ReportCell, ...], ...] = tuple(
        (row.record_id, row.calculation, row.review, row.duration_s, row.stage, row.component, row.depth_mm)
        for section in sections
        for row in section.rows
    )
    report = ReportData(
        "PMP historical and climate scenario worksheet",
        manifest,
        _csv(("record_id", "calculation", "review", "duration_s", "stage", "component", "depth_mm"), plot_rows),
        {"historical": historical_evidence, "event_reference": event_reference, "note": _NOTE},
        sections,
    )
    return ScenarioReportData(result, report, appendix, manifest, csv_text)


@dataclass(frozen=True, slots=True)
class MonthlyReportData:
    result: MonthlyDepth
    appendix: ReportAppendix
    manifest_json: str
    depths_csv: str


def monthly_report_data(result: MonthlyDepth, *, event_reference: str) -> MonthlyReportData:
    """Keep the annual source stage and separate unrounded monthly candidate."""
    _reference(event_reference)
    annual = result.annual
    evidence = asdict(result)
    del evidence["depth_mm"]
    evidence.update(
        event_reference=event_reference,
        review=_REVIEW,
        note="Monthly gross rainfall candidate; no climate factor, winter EPW substitution or adoption is implied.",
    )
    rows: tuple[tuple[ReportCell, ...], ...] = (
        (
            annual.estimate.duration_s,
            annual.stage,
            annual.depth_mm,
            result.season.month,
            result.moisture_percent,
            result.depth_mm,
        ),
    )
    table = ReportTable(
        "Annual and monthly rainfall depths",
        ("Duration (s)", "Annual stage", "Annual (mm)", "Month", "Moisture (%)", "Monthly (mm)"),
        rows,
        (24, 34, 30, 16, 26, 30),
    )
    return MonthlyReportData(
        result,
        ReportAppendix(f"GSDM monthly rainfall {event_reference}", evidence, (table,)),
        _manifest("monthly_rainfall_report", event_reference, asdict(result)),
        _csv(("duration_s", "annual_stage", "annual_depth_mm", "month", "moisture_percent", "monthly_depth_mm"), rows),
    )


@dataclass(frozen=True, slots=True)
class ScenarioTemporalReportData:
    result: ScenarioRainfallSeries
    appendix: ReportAppendix
    manifest_json: str
    intervals_csv: str


def scenario_temporal_report_data(
    result: ScenarioRainfallSeries, *, event_reference: str
) -> ScenarioTemporalReportData:
    """Project existing historical/scenario intervals, retaining clocks and dry intervals."""
    _reference(event_reference)
    rows: list[tuple[ReportCell, ...]] = []
    for historical, scenario in zip(result.historical.intervals, result.intervals, strict=True):
        if (historical.start_seconds, historical.end_seconds, historical.fraction) != (
            scenario.start_seconds,
            scenario.end_seconds,
            scenario.fraction,
        ):
            raise ValueError("Historical and scenario interval identities differ")
        rows.append(
            (
                scenario.start_seconds,
                scenario.end_seconds,
                scenario.fraction,
                historical.depth_mm,
                scenario.depth_mm,
                historical.cumulative_depth_mm,
                scenario.cumulative_depth_mm,
            )
        )
    if not rows:
        raise ValueError("Scenario rainfall has no intervals")
    evidence: dict[str, object] = {
        "event_reference": event_reference,
        "review": _REVIEW,
        "note": _NOTE,
        "scenario": _scenario_evidence(result.scenario),
        "multiplier": result.scenario.multiplier,
        "historical_gross_depth_mm": result.historical.gross_depth_mm,
        "scenario_gross_depth_mm": result.gross_depth_mm,
        "selection": asdict(result.historical.selection),
    }
    appendix = ReportAppendix(
        f"Climate scenario temporal rainfall {event_reference}",
        evidence,
        (
            ReportTable(
                "Historical and scenario interval depths",
                ("Start (s)", "End (s)", "Fraction", "Historical (mm)", "Scenario (mm)"),
                tuple(row[:5] for row in rows),
                (24, 24, 36, 38, 38),
            ),
            ReportTable(
                "Historical and scenario cumulative depths",
                ("End (s)", "Historical cumulative (mm)", "Scenario cumulative (mm)"),
                tuple((row[1], row[5], row[6]) for row in rows),
                (30, 65, 65),
            ),
        ),
    )
    return ScenarioTemporalReportData(
        result,
        appendix,
        _manifest("scenario_temporal_report", event_reference, asdict(result)),
        _csv(
            (
                "start_seconds",
                "end_seconds",
                "fraction",
                "historical_depth_mm",
                "scenario_depth_mm",
                "historical_cumulative_depth_mm",
                "scenario_cumulative_depth_mm",
            ),
            tuple(rows),
        ),
    )


@dataclass(frozen=True, slots=True)
class ScaledDepthReportData:
    result: ScaledDepths
    appendix: ReportAppendix
    manifest_json: str
    depths_csv: str


def scaled_depth_report_data(result: ScaledDepths, *, event_reference: str) -> ScaledDepthReportData:
    """Expose existing scaled arrays without inventing interval or geometry identities.

    ScaledDepths has no time edges, CRS or subarea IDs. Position is an array
    index only. Use ScenarioRainfallSeries when the actual time identity exists.
    """
    _reference(event_reference)
    areas: tuple[float | None, ...] = (
        (None,) * len(result.historical_mm) if result.areas_km2 is None else result.areas_km2
    )
    rows: tuple[tuple[ReportCell, ...], ...] = tuple(
        (index, area, historical, scenario)
        for index, (area, historical, scenario) in enumerate(
            zip(areas, result.historical_mm, result.scenario_mm, strict=True)
        )
    )
    evidence: dict[str, object] = {
        "event_reference": event_reference,
        "review": _REVIEW,
        "note": _NOTE,
        "scenario": _scenario_evidence(result.scenario),
        "multiplier": result.scenario.multiplier,
        "historical_volume_m3": result.historical_volume_m3,
        "scenario_volume_m3": result.scenario_volume_m3,
        "array_kind": "temporal_increments" if result.areas_km2 is None else "spatial_depths",
        "identity_note": "Zero-based positions only; interval edges, geometry IDs and CRS are not recorded.",
    }
    canonical = asdict(result)
    canonical["historical_volume_m3"] = result.historical_volume_m3
    canonical["scenario_volume_m3"] = result.scenario_volume_m3
    return ScaledDepthReportData(
        result,
        ReportAppendix(
            f"Climate scaled rainfall arrays {event_reference}",
            evidence,
            (
                ReportTable(
                    "Historical and scenario array values",
                    ("Position", "Area (km²)", "Historical (mm)", "Scenario (mm)"),
                    rows,
                    (25, 35, 50, 50),
                ),
            ),
        ),
        _manifest("scaled_depth_report", event_reference, canonical),
        _csv(("position", "area_km2", "historical_depth_mm", "scenario_depth_mm"), rows),
    )
