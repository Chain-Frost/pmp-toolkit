"""Fictional prepared scenario resources and assessment workflow checks."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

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
from pmp_toolkit.data.contract import TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.rainfall.climate import (
    RATE_NODES_S,
    DepthStage,
    Evidence,
    HistoricalDepth,
    Period,
    RateChoice,
    TemperatureChoice,
    calculate_assessment_scenario,
    calculate_scenario,
)
from pmp_toolkit.rainfall.scenario_data import (
    HORIZONS,
    MONTHLY_ID,
    MONTHLY_SCHEMA,
    PROJECTION_ID,
    PROJECTION_SCHEMA,
    RATE_ID,
    RATE_SCHEMA,
    SSPS,
    decode_monthly,
    decode_projections,
    decode_rates,
    load_monthly,
    load_projections,
    load_rates,
)
from scripts.synthetic_pack import make_pack, stage_synthetic

EVIDENCE = Evidence("invented", "fixture")
BASELINE = Period(1961, 1990)


def rate_payload() -> dict[str, object]:
    return {"rows": [{"duration_s": d, "lower": 2, "central": 8, "upper": 20} for d in RATE_NODES_S]}


def projection_payload() -> dict[str, object]:
    return {
        "reference_period": {"start_year": 1961, "end_year": 1990},
        "rows": [
            {
                "ssp": ssp,
                "horizon": {"start_year": horizon.start_year, "end_year": horizon.end_year},
                "lower_c": 1,
                "central_c": 2,
                "upper_c": 3,
            }
            for ssp in SSPS
            for horizon in HORIZONS
        ],
    }


def monthly_payload() -> dict[str, object]:
    return {"rows": [{"month": m, "moisture_percent": 50 + m} for m in range(4, 12)]}


@pytest.fixture
def scenario_registry(tmp_path: Path) -> Registry:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1", profile="scenario")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = manifest["resources"].pop()
    del manifest["files"][template["path"]]
    (staged / template["path"]).unlink()
    for identifier, schema, units, payload in (
        (RATE_ID, RATE_SCHEMA, "%/degC", rate_payload()),
        (PROJECTION_ID, PROJECTION_SCHEMA, "degC", projection_payload()),
        (MONTHLY_ID, MONTHLY_SCHEMA, "%", monthly_payload()),
    ):
        path = f"resources/{identifier}.json"
        (staged / path).write_bytes(json_bytes(payload))
        manifest["files"][path] = file_digest(staged / path)
        resource = template.copy()
        resource.update(id=identifier, schema=schema, units=units, path=path)
        manifest["resources"].append(resource)
    manifest_path.write_bytes(json_bytes(manifest))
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
    config = tmp_path / "project.json"
    config.write_bytes(
        json_bytes(
            {
                "schema_version": 1,
                "data_root": "installed",
                "indices": [
                    {
                        "path": "pack.index.json",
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
