"""Fictional prepared scenario resources and assessment workflow checks."""

import io
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import cast

import pytest
from docx import Document

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import result_to_json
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
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import TrustedIndex, file_digest, json_bytes
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.rainfall.climate import (
    DepthStage,
    Evidence,
    HistoricalDepth,
    Period,
    RateChoice,
    TemperatureChoice,
    calculate_assessment_scenario,
    calculate_scenario,
    scale_temporal_series,
)
from pmp_toolkit.rainfall.scenario_comparison import ScenarioComparison, ScenarioSelection, compare_assessment_scenarios
from pmp_toolkit.rainfall.scenario_data import (
    HORIZONS,
    MONTHLY_ID,
    PROJECTION_ID,
    RATE_ID,
    SSPS,
    decode_monthly,
    decode_projections,
    decode_rates,
    load_monthly,
    load_projections,
    load_rates,
)
from pmp_toolkit.rainfall.temporal import RainfallSeries, SelectedPattern, TemporalPattern, rainfall_series
from scripts.synthetic_pack import make_pack, projection_payload, rate_payload, stage_scenario

EVIDENCE = Evidence("invented", "fixture")
BASELINE = Period(1961, 1990)


@pytest.fixture
def scenario_registry(tmp_path: Path) -> Registry:
    staged = tmp_path / "staged"
    stage_scenario(staged, "0.1.0-synthetic.1")
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    return Registry(root, trusted, allow_synthetic=True)


def test_prepared_resources_and_separate_uncertainties(scenario_registry: Registry) -> None:
    rates = load_rates(scenario_registry)
    projections = load_projections(scenario_registry)
    monthly = load_monthly(scenario_registry)
    for resource, identifier in (
        (rates.evidence, RATE_ID),
        (projections.evidence, PROJECTION_ID),
        (monthly.evidence, MONTHLY_ID),
    ):
        assert resource.resource == scenario_registry.reference(identifier)
        assert resource.distribution == "synthetic"
        assert resource.review_reference is None
    warming = projections.warming("future", SSPS[1], HORIZONS[2], TemperatureChoice.UPPER, baseline_offset_c=0)
    assert warming.global_delta_c == 3
    assert warming.projection is not None
    assert warming.projection.central_c == 2
    original = HistoricalDepth(
        "annual",
        Method.GSDM,
        Season(SeasonKind.ANNUAL),
        DepthEstimate(3600, adjusted_mm=300),
        DepthStage.ADJUSTED,
        BASELINE,
        EVIDENCE,
    )
    result = calculate_scenario(original, warming, rates, RateChoice.LOWER, development_only=True)
    assert result.depth_mm == pytest.approx(318.3624)
    assert result.rate_choice is RateChoice.LOWER
    assert result.warming.temperature_choice is TemperatureChoice.UPPER
    month = monthly.calculate(
        original,
        month=7,
        area_km2=100,
        northernmost_latitude_deg=-32,
        eligibility_reference="invented",
        development_only=True,
    )
    assert month.depth_mm == pytest.approx(171)
    assert month.factor_evidence.resource == scenario_registry.reference(MONTHLY_ID)
    with pytest.raises(ValueError, match="development-only"):
        calculate_scenario(original, warming, rates, RateChoice.LOWER)
    with pytest.raises(ValueError, match="unavailable"):
        projections.warming("future", SSPS[1], Period(2061, 2080), TemperatureChoice.UPPER, baseline_offset_c=0)
    with pytest.raises(ValueError, match="does not match"):
        replace(warming, global_delta_c=4)


def test_decoder_refusals() -> None:
    with pytest.raises(ValueError):
        decode_rates({"rows": []}, EVIDENCE)
    with pytest.raises(ValueError):
        decode_rates({"rows": [{"duration_s": 3600, "lower": True, "central": 8, "upper": 10}]}, EVIDENCE)
    with pytest.raises(ValueError):
        payload = {**projection_payload(), "reference_period": {"start_year": 1850, "end_year": 1900}}
        decode_projections(payload, EVIDENCE)
    with pytest.raises(ValueError):
        decode_projections({**projection_payload(), "rows": []}, EVIDENCE)
    with pytest.raises(ValueError):
        decode_monthly({"rows": [{"month": 4, "moisture_percent": 55}]}, EVIDENCE)


def test_assessment_scenario_without_baseline_execution() -> None:
    case = MethodCaseResult(
        "annual",
        Method.GSDM,
        Season(SeasonKind.ANNUAL),
        Applicability.APPLICABLE,
        Availability.NOT_REQUIRED,
        CalculationStatus.COMPUTED,
        depths=(DepthEstimate(3600, adjusted_mm=200), DepthEstimate(9000, adjusted_mm=300)),
    )
    assessment = AssessmentResult(AssessmentRequest(ManualCatchment(100)), (case,), "test")
    rates = decode_rates(rate_payload(), EVIDENCE)
    warming = decode_projections(projection_payload(), EVIDENCE).warming(
        "future", SSPS[1], HORIZONS[2], TemperatureChoice.CENTRAL, baseline_offset_c=0
    )
    with pytest.raises(ValueError, match="Unlisted"):
        calculate_assessment_scenario(
            assessment,
            "annual",
            DepthStage.ADJUSTED,
            BASELINE,
            EVIDENCE,
            warming,
            rates,
            RateChoice.CENTRAL,
            development_only=True,
        )
    result = calculate_assessment_scenario(
        assessment,
        "annual",
        DepthStage.ADJUSTED,
        BASELINE,
        EVIDENCE,
        warming,
        rates,
        RateChoice.CENTRAL,
        durations_s=(3600,),
        development_only=True,
    )
    assert result.assessment is assessment
    assert result.depths[0].depth_mm == pytest.approx(233.28)
    assert assessment.cases[0].depths == case.depths
    assert result.crossings == ()
    with pytest.raises(ValueError, match="Unreviewed historical"):
        calculate_assessment_scenario(
            assessment, "annual", DepthStage.ADJUSTED, BASELINE, EVIDENCE, warming, rates, RateChoice.CENTRAL
        )


def test_scenario_cli_projection_and_manual_replay(
    tmp_path: Path, scenario_registry: Registry, capsys: pytest.CaptureFixture[str]
) -> None:
    case = MethodCaseResult(
        "annual",
        Method.GSDM,
        Season(SeasonKind.ANNUAL),
        Applicability.APPLICABLE,
        Availability.NOT_REQUIRED,
        CalculationStatus.COMPUTED,
        depths=(DepthEstimate(3600, adjusted_mm=200), DepthEstimate(9000, adjusted_mm=300)),
    )
    historical = AssessmentResult(AssessmentRequest(ManualCatchment(100)), (case,), "test")
    path = tmp_path / "historical.json"
    document = result_to_json(historical).encode()
    path.write_bytes(document)
    (index_path,) = tmp_path.glob("*.index.json")
    index_name = index_path.name
    config = tmp_path / "project.json"
    config.write_bytes(
        json_bytes(
            {
                "schema_version": 1,
                "data_root": "installed",
                "indices": [
                    {
                        "path": index_name,
                        "sha256": scenario_registry.trusted_index_sha256,
                    }
                ],
            }
        )
    )
    args = [
        "scenario",
        str(path),
        "--config",
        str(config),
        "--allow-synthetic",
        "--case-id",
        "annual",
        "--depth-stage",
        "adjusted_mm",
        "--baseline",
        "1961",
        "1990",
        "--historical-evidence",
        "invented",
        "fixture",
        "--scenario-id",
        "future",
        "--rate-choice",
        "central",
        "--baseline-offset-c",
        "0",
        "--duration-s",
        "3600",
    ]
    projection = [
        "--ssp",
        SSPS[1],
        "--horizon",
        "2081",
        "2100",
        "--temperature-choice",
        "central",
    ]
    manual = [
        "--warming-c",
        "2",
        "--warming-reference",
        "1961",
        "1990",
        "--warming-evidence",
        "invented",
        "fixture",
    ]
    assert main([arg for arg in [*args, *projection, "--development-only"] if arg != "--allow-synthetic"]) == 6
    assert json.loads(capsys.readouterr().err)["status"] == "not_admitted"
    assert main([*args, *projection]) == 2
    assert "Unreviewed historical" in capsys.readouterr().err
    assert main([*args, *projection, "--development-only"]) == 0
    first = capsys.readouterr().out
    record = json.loads(first)
    assert record["kind"] == "assessment_scenario"
    assert record["historical_document_sha256"] == sha256(document).hexdigest()
    assert record["run"]["assessment"] == json.loads(document)["payload"]
    assert record["run"]["depths"][0]["depth_mm"] == pytest.approx(233.28)
    assert record["run"]["depths"][0]["warming"]["temperature_choice"] == "central"
    assert record["run"]["depths"][0]["rates"]["evidence"]["distribution"] == "synthetic"
    assert record["climate_packs"][0]["manifest_sha256"] == scenario_registry.pack.manifest_sha256
    assert main([*args, *projection, "--development-only"]) == 0
    assert capsys.readouterr().out == first
    assert main([*args, *manual, "--development-only"]) == 0
    direct = json.loads(capsys.readouterr().out)
    assert direct["run"]["depths"][0]["depth_mm"] == pytest.approx(233.28)
    assert direct["run"]["depths"][0]["warming"]["projection"] is None
    assert path.read_bytes() == document

    assert main([*args, *projection, "--development-only", "--duration-s", "9000"]) == 2
    assert "Unlisted" in capsys.readouterr().err
    assert main([*args, *manual, "--development-only", "--temperature-choice", "central"]) == 2
    assert "require SSP selection" in capsys.readouterr().err
    assert main([*args, *projection, "--development-only", "--warming-evidence", "invented", "fixture"]) == 2
    assert "cannot override" in capsys.readouterr().err
    path.write_text(first, encoding="utf-8")
    assert main([*args, *projection, "--development-only"]) == 2
    assert "assessment document" in capsys.readouterr().err


def _comparison_assessment() -> AssessmentResult:
    case = MethodCaseResult(
        "annual",
        Method.GSDM,
        Season(SeasonKind.ANNUAL),
        Applicability.APPLICABLE,
        Availability.NOT_REQUIRED,
        CalculationStatus.COMPUTED,
        depths=(DepthEstimate(3600, adjusted_mm=200), DepthEstimate(7200, adjusted_mm=201)),
    )
    return AssessmentResult(AssessmentRequest(ManualCatchment(100)), (case,), "test")


def test_comparison_matches_independent_replays_and_preserves_temporal_mass(scenario_registry: Registry) -> None:
    assessment = _comparison_assessment()
    projections = load_projections(scenario_registry)
    rates = load_rates(scenario_registry)
    valid = (
        ScenarioSelection("late", SSPS[1], HORIZONS[2], TemperatureChoice.UPPER, RateChoice.LOWER),
        ScenarioSelection("near", SSPS[0], HORIZONS[0], TemperatureChoice.LOWER, RateChoice.UPPER),
    )
    refused = ScenarioSelection("middle", SSPS[1], Period(2061, 2080), TemperatureChoice.LOWER, RateChoice.LOWER)
    rows = (*valid, refused)

    def compare(selections: tuple[ScenarioSelection, ...]) -> ScenarioComparison:
        return compare_assessment_scenarios(
            assessment,
            "annual",
            DepthStage.ADJUSTED,
            BASELINE,
            EVIDENCE,
            projections,
            rates,
            selections,
            baseline_offset_c=0,
            durations_s=(7200, 3600),
            development_only=True,
        )

    comparison = compare(rows)
    assert comparison.assessment is assessment
    assert comparison == compare(tuple(reversed(rows)))
    by_id = {row.selection.scenario_id: row for row in comparison.rows}
    assert by_id["middle"].refusal is not None
    assert by_id["middle"].depths == ()
    for selection in valid:
        warming = projections.warming(
            selection.scenario_id,
            selection.ssp,
            selection.horizon,
            selection.temperature_choice,
            baseline_offset_c=0,
        )
        independent = calculate_assessment_scenario(
            assessment,
            "annual",
            DepthStage.ADJUSTED,
            BASELINE,
            EVIDENCE,
            warming,
            rates,
            selection.rate_choice,
            durations_s=(3600, 7200),
            development_only=True,
        )
        row = by_id[selection.scenario_id]
        assert row.crossings == independent.crossings
        assert tuple(item.scenario for item in row.depths) == independent.depths
        for change in row.depths:
            assert change.historical_depth_mm == change.scenario.historical.depth_mm
            assert change.change_mm == pytest.approx(change.scenario.depth_mm - change.historical_depth_mm)
            assert change.change_percent == pytest.approx(100 * change.change_mm / change.historical_depth_mm)
    with pytest.raises(ValueError, match="unique ID"):
        compare((valid[0], valid[0]))
    scenario = by_id["late"].depths[0].scenario
    pattern = TemporalPattern("test", "gsdm", None, None, "fixture", (0, 0.25, 0.75, 1), (0, 0.5, 0.5, 1))
    selection = SelectedPattern(Method.GSDM, None, None, 3600, 100, pattern)
    historical = rainfall_series(selection, 200, 900)
    scaled = scale_temporal_series(scenario, historical)
    assert sum(item.depth_mm for item in scaled.intervals) == pytest.approx(scenario.depth_mm)
    assert tuple((item.start_seconds, item.end_seconds) for item in scaled.intervals) == tuple(
        (item.start_seconds, item.end_seconds) for item in historical.intervals
    )
    with pytest.raises(ValueError, match="unscaled historical rainfall series"):
        scale_temporal_series(scenario, cast(RainfallSeries, cast(object, scaled)))


@pytest.mark.parametrize("include_valid", [False, True])
def test_compare_cli_replays_retains_refusals_and_writes_word(
    tmp_path: Path, scenario_registry: Registry, capsys: pytest.CaptureFixture[str], include_valid: bool
) -> None:
    historical = tmp_path / "historical.json"
    document = result_to_json(_comparison_assessment())
    historical.write_text(document, encoding="utf-8")
    (index,) = tmp_path.glob("*.index.json")
    report = tmp_path / "comparison.docx"
    args = [
        "scenario-compare",
        str(historical),
        "--data-root",
        str(tmp_path / "installed"),
        "--index",
        str(index),
        scenario_registry.trusted_index_sha256,
        "--allow-synthetic",
        "--development-only",
        "--case-id",
        "annual",
        "--depth-stage",
        "adjusted_mm",
        "--baseline",
        "1961",
        "1990",
        "--historical-evidence",
        "invented",
        "fixture",
        "--baseline-offset-c",
        "0",
        "--report-docx",
        str(report),
    ]
    inputs = (
        ("unavailable", SSPS[1], "2061", "2080", "central", "central"),
        ("reversed", SSPS[1], "2100", "2081", "central", "central"),
        ("temperature", SSPS[1], "2081", "2100", "invalid-temperature", "central"),
        ("rate", SSPS[1], "2081", "2100", "central", "invalid-rate"),
        ("year", SSPS[1], "invalid-year", "2100", "central", "central"),
    )
    for scenario in inputs:
        args.extend(("--scenario", *scenario))
    if include_valid:
        args.extend(("--scenario", "valid", SSPS[1], "2081", "2100", "central", "central"))
    assert main(args) == 8
    output = capsys.readouterr()
    assert output.err == ""
    record = json.loads(output.out)
    assert record["kind"] == "assessment_scenario_comparison"
    assert record["run"]["assessment"] == json.loads(document)
    rows = {row["selection"]["scenario_id"]: row for row in record["run"]["rows"]}
    assert len(rows) == len(inputs) + include_valid
    assert rows["unavailable"]["refusal"] == "Requested SSP/horizon projection is unavailable"
    assert rows["reversed"]["refusal"] == "Reference period ends before it starts"
    assert rows["reversed"]["selection"]["start_year"] == "2100"
    assert rows["reversed"]["selection"]["end_year"] == "2081"
    assert rows["temperature"]["refusal"] == "'invalid-temperature' is not a valid TemperatureChoice"
    assert rows["temperature"]["selection"]["temperature_choice"] == "invalid-temperature"
    assert rows["rate"]["refusal"] == "'invalid-rate' is not a valid RateChoice"
    assert rows["rate"]["selection"]["rate_choice"] == "invalid-rate"
    assert rows["year"]["selection"]["start_year"] == "invalid-year"
    assert "invalid-year" in rows["year"]["refusal"]
    assert all(rows[item[0]]["depths"] == [] for item in inputs)
    if include_valid:
        assert rows["valid"]["refusal"] is None
        assert rows["valid"]["depths"][0]["scenario"]["depth_mm"] == pytest.approx(233.28)
    assert record["run"]["projection_evidence"]["resource"]["resource_id"] == PROJECTION_ID
    assert historical.read_text(encoding="utf-8") == document
    word = Document(io.BytesIO(report.read_bytes()))
    assert "ARR climate scenario comparison" in [paragraph.text for paragraph in word.paragraphs]
    assert any(
        "Reference period ends before it starts" in cell.text
        for table in word.tables
        for row in table.rows
        for cell in row.cells
    )
