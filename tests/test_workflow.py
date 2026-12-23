"""Preliminary workflow integration and per-request CLI failure isolation."""

import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import request_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    CalculationStatus,
    GeometryCatchment,
    ManualCatchment,
    ManualOverride,
    Method,
    ParameterValue,
    PointAreaCatchment,
    ReviewStatus,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.reporting import candidate_report_data, storm_report_data
from pmp_toolkit.workflow import (
    CandidateOptions,
    DepthKind,
    FactorRoute,
    StormRequest,
    calculate_candidate,
    generate_storm,
    polygon_overrides,
)
from scripts.synthetic_pack import make_pack, stage_synthetic_gsdm, stage_temporal


@pytest.fixture
def prepared(tmp_path: Path) -> tuple[TrustedIndex, Registry]:
    staged = tmp_path / "staged"
    stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
    index, archive = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, archive, root)
    return trusted, Registry(root, trusted, allow_synthetic=True)


def _override(name: str, value: float, unit: str = "dimensionless") -> ManualOverride:
    return ManualOverride(ParameterValue(name, value, unit, "invented"), "invented", Method.GSDM)


def _request(durations: tuple[int, ...] = (3600,)) -> AssessmentRequest:
    return AssessmentRequest(
        ManualCatchment(1),
        methods=(Method.GSDM,),
        seasons=(Season(SeasonKind.ANNUAL),),
        durations_s=durations,
        overrides=(
            _override("maximum_duration_s", 10800, "s"),
            _override("eaf", 1),
            _override("maf", 1),
        ),
    )


def test_gsdm_candidate_partial(prepared: tuple[TrustedIndex, Registry]) -> None:
    _, registry = prepared
    run = calculate_candidate(
        _request((3600, 14400)), RegistrySet((registry,)), CandidateOptions(FactorRoute.MANUAL, "invented")
    )
    assert run.calculation is CalculationStatus.PARTIAL
    assert run.applicability is Applicability.NOT_ASSESSED
    assert run.review is ReviewStatus.REVIEW_REQUIRED
    assert run.request.packs == (registry.pack,)
    assert run.depths[0].adjusted_mm == 240
    assert run.depths[0].adopted_mm is None
    assert run.gsdm[0].resources == (registry.reference("gsdm.dda"),)
    assert run.diagnostics[-1].code == "duration_blocked"
    report = candidate_report_data(run)
    assert report.sections[0].applicability == "not_assessed"
    assert json.loads(report.manifest_json)["record"]["run"] == json.loads(json.dumps(asdict(run)))
    assert any(row.stage == "no_estimate" and row.duration_s == 14400 for row in report.depth_rows)
    assert all(row.depth_mm is None for row in report.depth_rows if row.stage == "adopted")


def test_point_epw_screening(prepared: tuple[TrustedIndex, Registry]) -> None:
    _, registry = prepared
    request = _request()
    screening = AssessmentRequest(
        PointAreaCatchment(140, -30, "EPSG:4283", 1),
        methods=request.methods,
        seasons=request.seasons,
        durations_s=request.durations_s,
        overrides=(*request.overrides[:2], _override("epw_mm", 104.5, "mm")),
    )
    run = calculate_candidate(screening, RegistrySet((registry,)), CandidateOptions(FactorRoute.POINT_EPW, "invented"))
    assert run.catchment.mode == "screening"
    assert run.applicability is Applicability.UNCERTAIN
    assert run.depths[0].adjusted_mm == 240
    assert run.gsdm[0].inputs.moisture.native_mean is None
    report = candidate_report_data(run)
    assert report.sections[0].applicability == "uncertain"
    assert json.loads(report.manifest_json)["record"]["run"]["options"]["route"] == "point-epw"
    with pytest.raises(ValueError, match="cannot use point-area"):
        calculate_candidate(screening, RegistrySet((registry,)), CandidateOptions(FactorRoute.NATIVE, "invented"))


def test_batch_isolation(
    tmp_path: Path, prepared: tuple[TrustedIndex, Registry], capsys: pytest.CaptureFixture[str]
) -> None:
    trusted, registry = prepared
    batch = tmp_path / "requests.jsonl"
    batch.write_text(
        "\n".join((request_to_json(_request()), "invalid JSON", request_to_json(_request((14400,))))),
        encoding="utf-8",
    )
    args = [
        "--data-root",
        str(registry.root),
        "--index",
        str(trusted.path),
        trusted.sha256,
        "--allow-synthetic",
        "--route",
        "manual",
        "--area-evidence",
        "invented",
    ]
    assert main(["batch", str(batch), *args]) == 8
    output = json.loads(capsys.readouterr().out)
    first, second, third = output["rows"]
    assert first["candidate"]["depths"][0]["adjusted_mm"] == 240
    assert second["status"] == "invalid_input"
    assert third["candidate"]["run"]["calculation"] == "blocked"
    assert third["candidate"]["depths"] == []
    assert main(["batch", str(batch), *args]) == 8
    assert json.loads(capsys.readouterr().out) == output


def test_storm_replay(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    staged = tmp_path / "staged"
    stage_temporal(staged, "0.1.0-synthetic.2")
    index, archive = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, archive, root)
    args = [
        "storm",
        "--data-root",
        str(root),
        "--index",
        str(index),
        trusted.sha256,
        "--allow-synthetic",
        "--method",
        "gsdm",
        "--season",
        "annual",
        "--area-km2",
        "10",
        "--duration-s",
        "1200",
        "--timestep-s",
        "300",
        "--gross-depth-mm",
        "100",
        "--pattern-id",
        "fixture",
        "--eligibility-reference",
        "invented",
        "--depth-reference",
        "historical worksheet",
    ]
    assert main([*args, "--depth-kind", "historical"]) == 0
    historical = json.loads(capsys.readouterr().out)
    assert historical["kind"] == "gross_rainfall_candidate"
    assert [row["depth_mm"] for row in historical["run"]["series"]["intervals"]] == [25, 0, 50, 25]
    assert historical["run"]["series"]["selection"]["resource"]["resource_id"] == "gsdm.temporal"
    assert historical["run"]["request"]["depth_kind"] == "historical"
    assert main([*args, "--depth-kind", "scenario"]) == 0
    scenario = json.loads(capsys.readouterr().out)
    assert scenario["run"]["request"]["depth_kind"] == "scenario"
    assert scenario["run"]["series"] == historical["run"]["series"]
    run = generate_storm(
        StormRequest(
            Method.GSDM,
            SeasonKind.ANNUAL,
            10,
            1200,
            300,
            100,
            "fixture",
            DepthKind.SCENARIO,
            "historical worksheet",
            "invented",
        ),
        RegistrySet((Registry(root, trusted, allow_synthetic=True),)),
    )
    appendix = storm_report_data(run, event_reference="test storm")
    assert appendix.workflow is run
    assert json.loads(appendix.manifest_json)["record"] == scenario
    assert appendix.series is run.series
    assert main([*args, "--depth-kind", "scenario", "--pattern-id", "missing"]) == 2
    assert json.loads(capsys.readouterr().err)["status"] == "invalid_input"


def test_nested_and_screening_batch_config_replay(
    tmp_path: Path,
    prepared: tuple[TrustedIndex, Registry],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trusted, registry = prepared
    config = tmp_path / "project.json"
    config.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "data_root": "installed",
                "indices": [{"path": trusted.path.name, "sha256": trusted.sha256}],
            }
        ),
        encoding="utf-8",
    )
    # Nested 4 km² and 1 km² polygons in the equal-area working CRS.
    parent = GeometryCatchment(
        "POLYGON ((1147000 -4213000,1149000 -4213000,1149000 -4211000,1147000 -4211000,1147000 -4213000))",
        "EPSG:9473",
    )
    child = GeometryCatchment(
        "POLYGON ((1147500 -4212500,1148500 -4212500,1148500 -4211500,1147500 -4211500,1147500 -4212500))",
        "EPSG:9473",
    )
    request = replace(_request(), packs=(registry.pack,))
    missing = replace(registry.pack, manifest_sha256="0" * 64)
    batch = tmp_path / "nested.jsonl"
    batch.write_text(
        "\n".join(
            request_to_json(row)
            for row in (
                replace(request, catchment=parent),
                replace(request, packs=(missing,)),
                replace(request, catchment=child),
                replace(request, catchment=PointAreaCatchment(145, -38, "EPSG:7844", 1)),
            )
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path.parent)
    args = [
        "batch",
        str(batch),
        "--config",
        str(config),
        "--allow-synthetic",
        "--route",
        "manual",
        "--area-evidence",
        "invented",
    ]
    assert main(args) == 8
    output = capsys.readouterr().out
    outer, absent, inner, screening = json.loads(output)["rows"]
    assert [outer["line"], absent["line"], inner["line"], screening["line"]] == [1, 2, 3, 4]
    assert absent["status"] == "missing"
    assert absent["exit_code"] == 3
    outer_run, inner_run, screening_run = (row["candidate"]["run"] for row in (outer, inner, screening))
    assert outer_run["catchment"]["area_km2"] == 4
    assert inner_run["catchment"]["area_km2"] == 1
    assert outer_run["catchment"]["geometry_sha256"] != inner_run["catchment"]["geometry_sha256"]
    assert screening_run["catchment"]["mode"] == "screening"
    assert screening_run["applicability"] == "uncertain"
    assert screening_run["catchment"]["geometry_sha256"] is None
    assert outer_run["packs"] == inner_run["packs"] == screening_run["packs"]
    assert all(run["calculation"] == "computed" for run in (outer_run, inner_run, screening_run))
    assert outer["candidate"]["depths"][0]["adjusted_mm"] < inner["candidate"]["depths"][0]["adjusted_mm"]
    assert inner["candidate"]["depths"] == screening["candidate"]["depths"]
    assert main(args) == 8
    assert capsys.readouterr().out == output


def test_inland_summer_storm_uses_catalogue_season(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    staged = tmp_path / "staged"
    stage_temporal(staged, "0.1.0-synthetic.2")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    item["id"] = "gtsmr.temporal.inland"
    item["locator"] = "Invented inland summer temporal group"
    item["coverage"] = "Invented inland summer 24 h pattern at 100 km²"
    path = staged / item["path"]
    path.write_bytes(
        json_bytes(
            {
                "method": "gtsmr",
                "zone": "inland",
                "groups": [
                    {
                        "season": "summer",
                        "duration_seconds": 86400,
                        "standard_areas_km2": [100],
                        "patterns": [
                            {
                                "pattern_id": "fixture",
                                "kind": "individual",
                                "standard_area_km2": 100,
                                "source_duration_seconds": 86400,
                                "source_locator": "invented fixture",
                                "time_fractions": [0, 0.25, 0.5, 0.75, 1],
                                "cumulative_fractions": [0, 0.25, 0.25, 0.75, 1],
                            }
                        ],
                    }
                ],
            }
        )
    )
    manifest["files"][item["path"]] = file_digest(path)
    manifest_path.write_bytes(json_bytes(manifest))
    index, archive = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, archive, root)
    args = [
        "storm",
        "--data-root",
        str(root),
        "--index",
        str(index),
        trusted.sha256,
        "--allow-synthetic",
        "--method",
        "gtsmr",
        "--zone",
        "inland",
        "--area-km2",
        "100",
        "--duration-s",
        "86400",
        "--timestep-s",
        "21600",
        "--gross-depth-mm",
        "100",
        "--pattern-id",
        "fixture",
        "--depth-kind",
        "historical",
        "--depth-reference",
        "invented external depth",
        "--eligibility-reference",
        "invented",
    ]
    assert main([*args, "--season", "summer"]) == 0
    output = json.loads(capsys.readouterr().out)["run"]
    assert output["request"]["season"] == "summer"
    assert output["series"]["selection"]["season"] == "summer"
    assert output["series"]["selection"]["resource"]["resource_id"] == "gtsmr.temporal.inland"
    assert [row["depth_mm"] for row in output["series"]["intervals"]] == [25, 0, 50, 25]
    assert output["review"] == "review_required"
    for season in ("annual", "winter"):
        assert main([*args, "--season", season]) == 2
        assert "Unsupported duration/season group" in json.loads(capsys.readouterr().err)["message"]
    assert main([*args, "--season", "summer", "--zone", "unknown"]) == 2
    assert "Unsupported temporal method/zone" in json.loads(capsys.readouterr().err)["message"]


def test_polygon_input_evidence_requires_a_factor() -> None:
    with pytest.raises(ValueError):
        polygon_overrides(
            area_evidence=None,
            mean_elevation_m=None,
            eaf=None,
            smooth_fraction=None,
            rough_fraction=None,
            input_evidence="unbound",
        )


def test_polygon_rejects_conflicting_elevation_inputs_including_zero() -> None:
    with pytest.raises(ValueError, match="not both"):
        polygon_overrides(
            area_evidence="survey",
            mean_elevation_m=0,
            eaf=1,
            smooth_fraction=None,
            rough_fraction=None,
            input_evidence="survey",
        )
