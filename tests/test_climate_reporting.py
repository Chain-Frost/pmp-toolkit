"""Synthetic report projections; no source extraction or scientific requalification."""

import csv
import io
import json
from dataclasses import asdict, replace
from typing import cast

import pytest
from docx import Document

from pmp_toolkit.climate_reporting import (
    monthly_report_data,
    scaled_depth_report_data,
    scenario_report_data,
    scenario_temporal_report_data,
)
from pmp_toolkit.core.codec import result_from_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    DepthEstimate,
    ManualCatchment,
    Method,
    MethodCaseResult,
    RawDepth,
    Season,
    SeasonKind,
)
from pmp_toolkit.rainfall.climate import (
    RATE_NODES_S,
    DepthStage,
    Evidence,
    HistoricalDepth,
    Period,
    ProjectionRow,
    ProjectionTable,
    RateChoice,
    RateRow,
    RateTable,
    ScenarioDepth,
    TemperatureChoice,
    calculate_assessment_scenario,
    calculate_scenario,
    scale_storm,
    scale_temporal_series,
)
from pmp_toolkit.rainfall.seasonal import gsdm_monthly_depth
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern, rainfall_series
from pmp_toolkit.reporting import render_docx

EVIDENCE = Evidence("invented report fixture", "test edition", "synthetic review locator")
BASELINE = Period(1961, 1990)
ANNUAL = Season(SeasonKind.ANNUAL)


def _scenario(duration: int = 3600) -> ScenarioDepth:
    historical = HistoricalDepth(
        "annual",
        Method.GSDM,
        ANNUAL,
        DepthEstimate(
            duration,
            (RawDepth("combined", 201.12345678901235),),
            adjusted_mm=233.12345678901235,
            preliminary_rounded_mm=230,
            candidate_mm=235,
            adopted_mm=237,
        ),
        DepthStage.ADJUSTED,
        BASELINE,
        EVIDENCE,
    )
    projection = ProjectionRow("synthetic-pathway", Period(2081, 2100), 1, 2, 3)
    warming = ProjectionTable(BASELINE, (projection,), EVIDENCE).warming(
        "synthetic-future",
        projection.ssp,
        projection.horizon,
        TemperatureChoice.UPPER,
        baseline_offset_c=0,
    )
    rates = RateTable(tuple(RateRow(d, 2.1234567890123457, 8, 12) for d in RATE_NODES_S), EVIDENCE)
    return calculate_scenario(
        historical,
        warming,
        rates,
        RateChoice.LOWER,
        development_only=True,
        approximation_evidence=EVIDENCE if duration == 9000 else None,
    )


def _csv(value: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(value)))


def _record(value: str) -> dict[str, object]:
    manifest = cast(dict[str, object], json.loads(value))
    return cast(dict[str, object], manifest["record"])


def _word_text(value: bytes) -> str:
    document = Document(io.BytesIO(value))
    return "\n".join(
        [paragraph.text for paragraph in document.paragraphs]
        + [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    )


@pytest.mark.parametrize("duration", [3600, 9000])
def test_scenario_worksheet_preserves_exact_source_stages_and_separate_uncertainties(duration: int) -> None:
    source = _scenario(duration)
    report = scenario_report_data(source, event_reference="event-1")
    assert report.result is source
    assert report == scenario_report_data(source, event_reference="event-1")
    assert _record(report.manifest_json) == json.loads(json.dumps(asdict(source)))
    row = _csv(report.depths_csv)[0]
    assert float(row["historical_depth_mm"]) == source.historical.depth_mm
    assert float(row["scenario_depth_mm"]) == source.depth_mm
    assert float(row["multiplier"]) == source.multiplier
    assert float(row["rate_percent_per_deg_c"]) == source.rate_row.lower
    assert row["historical_stage"] == "adjusted_mm"
    assert row["rate_choice"] == "lower"
    future = [row for row in report.report.depth_rows if row.stage == "scenario"]
    assert len(future) == 1 and future[0].depth_mm == source.depth_mm
    assert future[0].review == "review_required"
    assert next(row.depth_mm for row in report.report.depth_rows if row.stage == "adopted") == 237
    text = _word_text(render_docx(report.report, appendices=(report.appendix,)))
    for value in (
        str(source.depth_mm),
        str(source.historical.depth_mm),
        "synthetic-pathway",
        "temperature_choice",
        "upper",
        "lower",
        "rate_bracket",
        "Not recorded",
        "not a joint confidence interval",
        "synthetic review locator",
    ):
        assert value in text
    if duration == 9000:
        assert source.rate_bracket is not None
        assert str(source.rate_bracket.fraction) in text


def test_assessment_report_retains_blocked_partial_and_unselected_historical_durations() -> None:
    seed = _scenario()
    selected = MethodCaseResult(
        "annual",
        Method.GSDM,
        ANNUAL,
        Applicability.APPLICABLE,
        Availability.NOT_REQUIRED,
        CalculationStatus.COMPUTED,
        depths=(DepthEstimate(3600, adjusted_mm=233.12345678901235), DepthEstimate(7200, adjusted_mm=345.1)),
    )
    partial = MethodCaseResult(
        "partial",
        Method.GTSMR,
        ANNUAL,
        Applicability.APPLICABLE,
        Availability.NOT_REQUIRED,
        CalculationStatus.PARTIAL,
        zone_id="synthetic-partial-zone",
        depths=(DepthEstimate(3600, adjusted_mm=190.1),),
    )
    blocked = MethodCaseResult(
        "blocked",
        Method.GTSMR,
        ANNUAL,
        Applicability.UNCERTAIN,
        Availability.MISSING,
        CalculationStatus.BLOCKED,
    )
    assessment = AssessmentResult(
        AssessmentRequest(ManualCatchment(100), durations_s=(3600, 7200)),
        (selected, partial, blocked),
        "synthetic-version",
    )
    source = calculate_assessment_scenario(
        assessment,
        "annual",
        DepthStage.ADJUSTED,
        BASELINE,
        EVIDENCE,
        seed.warming,
        seed.rates,
        seed.rate_choice,
        durations_s=(3600,),
        development_only=True,
    )
    report = scenario_report_data(source, event_reference="event-1")
    assert report.result is source and source.assessment is assessment
    assert result_from_json(json.dumps(_record(report.manifest_json)["assessment"])) == assessment
    assert len(_csv(report.depths_csv)) == 1
    coverage = report.appendix.tables[2].rows
    assert ("annual", 7200, "computed", "not_projected") in coverage
    assert ("partial", 7200, "partial", "not_projected") in coverage
    assert ("blocked", 3600, "blocked", "not_projected") in coverage
    skipped = [row for row in report.report.depth_rows if row.stage == "not_projected"]
    assert len(skipped) == 5 and all(row.depth_mm is None for row in skipped)
    assert any(row.record_id == "partial" and row.stage == "no_estimate" for row in report.report.depth_rows)
    projection_sections = report.report.sections[len(assessment.cases) :]
    assert [section.name for section in projection_sections] == [
        "Climate scenario projection annual",
        "Climate scenario projection partial",
        "Climate scenario projection blocked",
    ]
    for section, case in zip(projection_sections, assessment.cases, strict=True):
        assert all(row.record_id == case.case_id and row.calculation == case.calculation for row in section.rows)
        assert section.applicability == case.applicability and section.availability == case.availability
    # The main report alone must keep each scenario case and status legible;
    # the optional climate appendix cannot be required to disambiguate rows.
    standalone = Document(io.BytesIO(render_docx(report.report)))
    for case in assessment.cases:
        heading_index = next(
            index
            for index, paragraph in enumerate(standalone.paragraphs)
            if paragraph.text == f"Climate scenario projection {case.case_id}"
        )
        assert f"Calculation: {case.calculation}" in standalone.paragraphs[heading_index + 1].text
    text = _word_text(render_docx(report.report, appendices=(report.appendix,)))
    assert "Calculation: blocked" in text and "Calculation: partial" in text
    assert "not_projected" in text and "Not recorded" in text
    with pytest.raises(ValueError, match="receipts differ"):
        scenario_report_data(
            replace(source, depths=(replace(seed, historical=replace(seed.historical, case_id="other")),)),
            event_reference="event-1",
        )


def test_monthly_report_keeps_annual_stage_and_does_not_claim_adoption() -> None:
    seed = _scenario()
    source = gsdm_monthly_depth(
        seed.historical,
        month=7,
        area_km2=123.45678901234567,
        northernmost_latitude_deg=-31.123456789012344,
        eligibility_reference="synthetic polygon eligibility",
        moisture_percent=61.23456789012345,
        factor_evidence=EVIDENCE,
        development_only=True,
    )
    report = monthly_report_data(source, event_reference="monthly-1")
    assert report.result is source
    assert _record(report.manifest_json) == json.loads(json.dumps(asdict(source)))
    row = _csv(report.depths_csv)[0]
    assert float(row["monthly_depth_mm"]) == source.depth_mm
    assert float(row["moisture_percent"]) == source.moisture_percent
    assert float(row["annual_depth_mm"]) == source.annual.depth_mm
    assert row["annual_stage"] == "adjusted_mm" and row["month"] == "7"
    text = _word_text(
        render_docx(scenario_report_data(seed, event_reference="annual").report, appendices=(report.appendix,))
    )
    assert str(source.depth_mm) in text and "synthetic polygon eligibility" in text
    assert "no climate factor" in text and "review_required" in text


def test_scenario_temporal_appendix_preserves_dry_and_shortened_intervals() -> None:
    source = _scenario()
    pattern = TemporalPattern("test", "gsdm", None, None, "invented", (0, 0.25, 0.75, 1), (0, 0.5, 0.5, 1))
    selection = SelectedPattern(Method.GSDM, None, None, 3600, 100, pattern)
    historical = rainfall_series(selection, source.historical.depth_mm, 1000)
    series = scale_temporal_series(source, historical)
    report = scenario_temporal_report_data(series, event_reference="storm-1")
    assert report.result is series
    assert _record(report.manifest_json) == json.loads(json.dumps(asdict(series)))
    rows = _csv(report.intervals_csv)
    assert rows[1]["historical_depth_mm"] == "0.0" and rows[1]["scenario_depth_mm"] == "0.0"
    assert rows[-1]["start_seconds"] == "3000" and rows[-1]["end_seconds"] == "3600"
    for row, original, scenario in zip(rows, historical.intervals, series.intervals, strict=True):
        assert float(row["historical_depth_mm"]) == original.depth_mm
        assert float(row["scenario_depth_mm"]) == scenario.depth_mm
        assert float(row["scenario_cumulative_depth_mm"]) == scenario.cumulative_depth_mm
        assert float(row["fraction"]) == original.fraction
    text = _word_text(
        render_docx(scenario_report_data(source, event_reference="future").report, appendices=(report.appendix,))
    )
    assert "Historical and scenario cumulative depths" in text
    assert str(series.gross_depth_mm) in text
    invalid = replace(series, intervals=(replace(series.intervals[0], end_seconds=999), *series.intervals[1:]))
    with pytest.raises(ValueError, match="interval identities differ"):
        scenario_temporal_report_data(invalid, event_reference="invalid")


@pytest.mark.parametrize("spatial", [False, True])
def test_scaled_arrays_preserve_optional_areas_and_canonical_volume(spatial: bool) -> None:
    scenario = _scenario()
    depth = scenario.historical.depth_mm
    source = (
        scale_storm(scenario, (depth, depth), areas_km2=(1.2345678901234567, 2))
        if spatial
        else scale_storm(scenario, (depth, 0))
    )
    report = scaled_depth_report_data(source, event_reference="scaled-1")
    assert report.result is source
    record = _record(report.manifest_json)
    assert record["historical_volume_m3"] == source.historical_volume_m3
    assert record["scenario_volume_m3"] == source.scenario_volume_m3
    rows = _csv(report.depths_csv)
    assert float(rows[0]["historical_depth_mm"]) == source.historical_mm[0]
    assert float(rows[0]["scenario_depth_mm"]) == source.scenario_mm[0]
    assert rows[0]["position"] == "0"
    if spatial:
        assert rows[0]["area_km2"] == "1.2345678901234567"
    else:
        assert rows[0]["area_km2"] == ""
    text = _word_text(
        render_docx(scenario_report_data(scenario, event_reference="future").report, appendices=(report.appendix,))
    )
    assert "geometry IDs and CRS are not recorded" in text


def test_empty_event_reference_is_refused() -> None:
    with pytest.raises(ValueError, match="nonblank"):
        scenario_report_data(_scenario(), event_reference=" ")
