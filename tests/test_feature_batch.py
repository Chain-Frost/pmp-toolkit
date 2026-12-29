"""Check independent feature batches and reuse of assessment sessions."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import csv
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zipfile import is_zipfile

import numpy as np
import pytest
import shapely
from pyogrio.raw import write
from shapely.geometry import box

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import result_from_json
from pmp_toolkit.core.models import (
    Method,
)
from pmp_toolkit.gis.bom_rules import (
    ANNUAL,
    load_australian_rules,
)
from pmp_toolkit.session import AssessmentSession
from tests.bom_fixtures import (
    native_project,
)
from tests.native_fixtures import NOTCH_WKT


@pytest.fixture(scope="module")
def native_config(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Share read-only inputs. Keep output and overwrite tests in private directories."""
    config, _ = native_project(tmp_path_factory.mktemp("batch-input"))
    return config


def test_independent_features_csv(native_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from pmp_toolkit.gis import bom_rules, vector

    config = native_config
    gpkg = tmp_path / "sites.gpkg"
    write(
        gpkg,
        shapely.to_wkb((box(140.50, -31, 140.52, -30.98), box(140.50, -31, 140.51, -30.99))),
        [np.array(["001", "B"], dtype=object)],
        ["site_id"],
        driver="GPKG",
        layer="catchments",
        geometry_type="Polygon",
        crs="EPSG:4283",
    )
    features = tmp_path / "sites.csv"
    args = [
        "assess-polygon",
        str(gpkg),
        "--config",
        str(config),
        "--allow-synthetic",
        "--layer",
        "catchments",
        "--id-field",
        "site_id",
        "--method",
        "gsdm",
        "--season",
        "annual",
        "--duration-s",
        "3600",
        "--duration-s",
        "7200",
    ]
    table = ["--features-csv", str(features)]
    area = ["--area-evidence", "invented source"]
    features.write_text(
        "feature_id,mean_elevation_m,eaf,smooth_fraction,rough_fraction,input_evidence\n"
        '001,1200,,0.6,0.4,"worksheet, A"\n'
        "absent,,,,,\n"
        "invalid,2000,1,,,conflict\n"
        "nonnumeric,,NaN,,,invalid\n"
        "no-evidence,,1,,,\n"
        "B,,0.9,0.5,0.5,worksheet B\n",
        encoding="utf-8-sig",
    )
    with (
        patch.object(bom_rules, "load_australian_rules", wraps=load_australian_rules) as load,
        patch.object(vector, "read", wraps=vector.read) as read_layer,
        patch.object(vector, "sha256_file", wraps=vector.sha256_file) as digest,
    ):
        assert main([*args, *table, *area]) == 8
        load.assert_called_once()
        read_layer.assert_called_once()
        assert digest.call_count == 2  # One GeoPackage hash before resolution, one before acceptance.
    output = json.loads(capsys.readouterr().out)
    assert output["kind"] == "australian_rule_assessment_batch"
    rows = output["rows"]
    assert [r["line"] for r in rows] == list(range(2, 8))
    assert [r["exit_code"] for r in rows] == [0, 2, 2, 2, 2, 0]
    assert "do not exist" in rows[1]["message"]
    assert "Explicit evidence" in rows[4]["message"]
    for index, identifier, inputs in [
        (
            0,
            "001",
            [
                "--mean-elevation-m",
                "1200",
                "--smooth-fraction",
                "0.6",
                "--rough-fraction",
                "0.4",
                "--input-evidence",
                "worksheet, A",
            ],
        ),
        (
            5,
            "B",
            ["--eaf", "0.9", "--smooth-fraction", "0.5", "--rough-fraction", "0.5", "--input-evidence", "worksheet B"],
        ),
    ]:
        assert main([*args, *area, "--feature-id", identifier, *inputs]) == 0
        assert rows[index]["feature_id"] == identifier
        assert rows[index]["run"] == json.loads(capsys.readouterr().out)["run"]

    # One out-of-range row must stay blocked without losing its valid neighbour.
    features.write_text("feature_id,eaf,input_evidence\n001,1,line 1\nB,0.8,line 2\n", encoding="utf-8")
    assert main([*args[:-2], *table, *area]) == 8
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [row["exit_code"] for row in rows] == [0, 8]
    refused = rows[1]["run"]["result"]["cases"][0]
    assert not refused["depths"] and refused["calculation"] == "blocked"
    assert any("EAF outside the worksheet range" in item["message"] for item in refused["diagnostics"])

    features.write_text("feature_id,eaf,input_evidence\n001,1,line 1\nB,0.9,line 2\n", encoding="utf-8")
    assert main([*args[:-2], *table, *area]) == 0
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert all(row["exit_code"] == 0 for row in rows)

    assert main([*args, "--feature-id", "001", "--eligibility-only", "--input-evidence", "unbound"]) == 2
    assert "explicit GSDM factor" in capsys.readouterr().err
    features.write_text("feature_id,input_evidence\n001,unbound\nB,\n", encoding="utf-8")
    assert main([*args, *table, "--eligibility-only"]) == 8
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [row["exit_code"] for row in rows] == [2, 0]
    assert "explicit GSDM factor" in rows[0]["message"]

    features.write_text("feature_id\nB\n001\n", encoding="utf-8")
    assert main([*args, *table, "--eligibility-only"]) == 0
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [row["feature_id"] for row in rows] == ["B", "001"]
    assert all(not row["run"]["candidates"] for row in rows)
    assert main([*args, *table, *area]) == 8
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert all(row["exit_code"] == 8 and not row["run"]["result"]["cases"][0]["depths"] for row in rows)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "feature_id\n",
        "feature_id,feature_id\nA,B",
        "feature_id,extra\nA,B",
        "id\nA",
        "feature_id\nA\nA",
        "feature_id\n  ",
        "feature_id\nA,B",
        'feature_id\n"A',
    ],
)
def test_features_csv_rejects_ambiguous_tables(
    text: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    features = tmp_path / "features.csv"
    features.write_text(text, encoding="utf-8")
    assert (
        main(["assess-polygon", "a.gpkg", "--id-field", "id", "--features-csv", str(features), "--eligibility-only"])
        == 2
    )
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["status"] == "invalid_input"


def test_features_csv_rejects_conflicting_options(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["assess-polygon", "a.gpkg", "--features-csv", "table.csv", "--eligibility-only"]
    for options in [
        [],
        ["--id-field", "id", "--eaf", "1"],
        ["--id-field", "id", "--wa-transition"],
        ["--id-field", "id", "--result-json", "out.json"],
        ["--id-field", "id", "--run-json", "run.json"],
        ["--id-field", "id", "--report-docx", "out.docx"],
    ]:
        assert main([*args, *options]) == 2
        assert json.loads(capsys.readouterr().err)["status"] == "invalid_input"
    with pytest.raises(SystemExit) as error:
        main([*args, "--feature-id", "A"])
    assert error.value.code == 2


def test_example_feature_summary(native_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = native_config
    examples = Path(__file__).resolve().parents[1] / "examples"
    summary = tmp_path / "summary.csv"
    args = [
        "assess-polygon",
        str(examples / "catchments.geojson"),
        "--config",
        str(config),
        "--allow-synthetic",
        "--id-field",
        "site_id",
        "--method",
        "gsdm",
        "--season",
        "annual",
        "--duration-s",
        "3600",
        "--duration-s",
        "7200",
        "--summary-csv",
        str(summary),
    ]
    table = ["--features-csv", str(examples / "catchments.csv")]
    area = ["--area-evidence", "Invented tributaries"]

    def read() -> list[dict[str, str]]:
        with summary.open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    assert main([*args, *table, *area]) == 0
    runs = json.loads(capsys.readouterr().out)["rows"]
    records = read()
    assert [(r["feature_id"], r["duration_s"]) for r in records] == [
        (i, d) for i in ("002", "001") for d in ("3600", "7200")
    ]
    for record in records:
        run = runs[int(record["line"]) - 2]["run"]
        case = run["result"]["cases"][0]
        depth = next(d for d in case["depths"] if d["duration_s"] == int(record["duration_s"]))
        assert float(record["area_km2"]) == run["catchment"]["area_km2"]
        assert json.loads(record["raw_depths_mm"]) == {d["component"]: d["depth_mm"] for d in depth["raw_depths"]}
        assert float(record["adjusted_mm"]) == depth["adjusted_mm"]
        assert float(record["preliminary_rounded_mm"]) == depth["preliminary_rounded_mm"]
        assert record["review"] == case["review"] and not record["adopted_mm"]
    assert main([*args, *table, *area]) == 7
    assert read() == records
    assert not capsys.readouterr().out
    summary.unlink()
    assert main([*args, "--eligibility-only"]) == 2
    assert not summary.exists()
    ids = tmp_path / "ids.csv"
    ids.write_text("feature_id\n002\n001\n", encoding="utf-8")
    assert main([*args, "--features-csv", str(ids), "--eligibility-only"]) == 0
    assert len(read()) == 4 and all(not r["adjusted_mm"] for r in read())
    summary.unlink()
    mixed = tmp_path / "mixed.csv"
    mixed.write_text(
        "feature_id,eaf,smooth_fraction,rough_fraction,input_evidence\n001,0.8,0.6,0.4,blocked\n=1+2,,,,\n002,1,0.6,0.4,valid\n",
        encoding="utf-8",
    )
    assert main([*args, "--features-csv", str(mixed), *area]) == 8
    first, second, error, *valid = read()
    assert first["case_calculation"] == second["case_calculation"] == "blocked"
    assert "EAF" in first["diagnostics"] and not first["adjusted_mm"]
    assert error["feature_id"] == "'=1+2" and error["exit_code"] == "2" and error["reason"]
    assert len(valid) == 2 and all(r["adjusted_mm"] for r in valid)


def test_session_reuse_and_batch_equivalence(
    native_config: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from pmp_toolkit import AssessmentSession
    from pmp_toolkit.gis import bom_rules
    from pmp_toolkit.reporting import write_assessment

    config = native_config
    examples = Path(__file__).resolve().parents[1] / "examples"
    source = examples / "catchments.geojson"
    with AssessmentSession.open(config, allow_synthetic=True) as session:
        with patch.object(bom_rules, "load_australian_rules", wraps=load_australian_rules) as load:
            runs = [
                session.assess_polygon(
                    source,
                    id_field="site_id",
                    feature_ids=(identifier,),
                    methods=(Method.GSDM,),
                    seasons=(ANNUAL,),
                    durations_s=(3600,),
                )
                for identifier in ("002", "001")
            ]
            load.assert_called_once()
        parameters = tmp_path / "ids.csv"
        parameters.write_text("feature_id\n002\nabsent\n001\n", encoding="utf-8")
        batch = session.assess_batch(
            source,
            parameters=parameters,
            id_field="site_id",
            methods=(Method.GSDM,),
            seasons=(ANNUAL,),
            durations_s=(3600,),
        )
        assert [row.feature_id for row in batch.rows] == ["002", "absent", "001"]
        assert batch.rows[1].exit_code == 2 and batch.rows[1].error
        assert [row.run for row in batch.rows if row.run is not None] == runs
        assert all(not case.depths for run in runs for case in run.cases)
        batch.write_summary(tmp_path / "summary.csv")
        cli_summary = tmp_path / "cli.csv"
        args = [
            "assess-polygon",
            str(source),
            "--config",
            str(config),
            "--allow-synthetic",
            "--features-csv",
            str(parameters),
            "--id-field",
            "site_id",
            "--method",
            "gsdm",
            "--season",
            "annual",
            "--duration-s",
            "3600",
            "--eligibility-only",
            "--summary-csv",
            str(cli_summary),
        ]
        assert main(args) == batch.exit_code == 8
        document = json.loads(capsys.readouterr().out)
        assert document == batch.record()
        assert set(document) == {"kind", "schema_version", "rows"}
        assert document["kind"] == "australian_rule_assessment_batch" and document["schema_version"] == 1
        assert set(document["rows"][0]) == {"line", "feature_id", "exit_code", "run"}
        assert set(document["rows"][1]) == {"line", "feature_id", "exit_code", "status", "message"}
        assert cli_summary.read_bytes() == (tmp_path / "summary.csv").read_bytes()
        assert cli_summary.read_text(encoding="utf-8").splitlines()[0] == (
            "line,feature_id,exit_code,status,area_km2,case_id,method,season,zone_id,duration_s,applicability,"
            "case_availability,case_calculation,review,raw_depths_mm,adjusted_mm,preliminary_rounded_mm,"
            "candidate_mm,adopted_mm,reason,diagnostics"
        )
        with pytest.raises(FileExistsError):
            batch.write_summary(tmp_path / "summary.csv")
        runs[0].write_json(tmp_path / "result.json")
        assert result_from_json((tmp_path / "result.json").read_text()) == runs[0].result
        runs[0].write_docx(tmp_path / "report.docx")
        assert is_zipfile(tmp_path / "report.docx")
        record = write_assessment(runs[0], run_json=tmp_path / "audit.json")
        assert json.loads((tmp_path / "audit.json").read_text()) == record


def test_csv_batch_keeps_native_boundary_centres(tmp_path: Path) -> None:
    config, _ = native_project(tmp_path, grid_left=140.5, grid_top=-30.98)
    notch = NOTCH_WKT.replace("140.00", "140.50").replace("-30.00", "-30.98")
    polygons = tuple(
        shapely.from_wkt(notch.replace("140.5075", edge)) for edge in ("140.5075", "140.50749999", "140.50750001")
    )
    gpkg = tmp_path / "sites.gpkg"
    write(
        gpkg,
        shapely.to_wkb(polygons),
        [np.array(["edge", "outside", "inside"], dtype=object)],
        ["id"],
        driver="GPKG",
        layer="catchments",
        geometry_type="Polygon",
        crs="EPSG:4283",
    )
    parameters = tmp_path / "params.csv"
    parameters.write_text(
        "feature_id,eaf,input_evidence\nedge,1,line 1\noutside,1,line 2\ninside,1,line 3\n", encoding="utf-8"
    )
    with AssessmentSession.open(config, allow_synthetic=True) as session:
        batch = session.assess_batch(
            gpkg,
            parameters=parameters,
            id_field="id",
            layer="catchments",
            methods=(Method.GSDM,),
            seasons=(ANNUAL,),
            durations_s=(3600,),
            area_evidence="synthetic",
        )
    for row, polygon, count in zip(batch.rows, polygons, (4, 3, 4), strict=True):
        assert row.exit_code == 0 and row.run is not None
        sample = row.run.candidates[0][1].gsdm[0].inputs.moisture.native_mean
        assert sample is not None
        original = shapely.to_wkb(polygon, byte_order=1, output_dimension=2)
        assert sample.geometry_wkb_sha256 == sha256(original).hexdigest()
        assert (sample.centre_count, sample.mean) == (count, 104.5)
