"""Candidate GSAM pack replay using only invented nodes and native factor grids."""

# Rasterio lacks complete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import csv
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import rasterio
from docx import Document
from pyogrio.raw import read
from pyrorb.rorb_codec import parse_direct_design_stm
from rasterio.transform import Affine
from shapely.geometry import box

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import request_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    Availability,
    CalculationStatus,
    GeometryCatchment,
    Method,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import PackError, Resource, TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack, verify_installed
from pmp_toolkit.data.raster import RasterCoverageError
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.gis.applicability import ZoneRule
from pmp_toolkit.gis.catchments import resolve_catchment
from pmp_toolkit.methods.gsam import (
    ANNUAL_EPW_ID,
    AUTUMN_EPW_ID,
    GRID_SCHEMA,
    TABLE_SCHEMA,
    TAF_ID,
    AreaInterpolation,
    CatchmentFactors,
    LoadedDepthArea,
    MissingSeasonalDepth,
    calculate_with_manual_factors,
    calculate_with_native_factors,
)
from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, distribute_gsam_from_registry
from pmp_toolkit.rainfall.model_exports import (
    ParentGrossTarget,
    design_storm_from_spatial_depths,
    render_rorb_stm,
    render_tuflow_csv,
)
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern
from pmp_toolkit.spatial_reporting import gtsmr_spatial_report_data, write_gtsmr_geopackage
from pmp_toolkit.workflow import CandidateOptions, FactorRoute, assess_with_rules, calculate_candidate
from scripts.synthetic_pack import make_pack, stage_synthetic

POLYGON = "POLYGON ((140 -30,140.04 -30,140.04 -30.04,140 -30.04,140 -30))"


def _registry(tmp_path: Path, *, area_km2: float, masked: bool = False) -> RegistrySet:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1", profile="gsam")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = manifest["resources"].pop()
    old = template["path"]
    (staged / old).unlink()
    del manifest["files"][old]

    def resource(identifier: str, path: str, schema: str, units: str, format_: str) -> Resource:
        item = deepcopy(template)
        item.update(
            id=identifier,
            path=path,
            schema=schema,
            units=units,
            format=format_,
            locator="Invented GSAM fixture",
            precision="Synthetic binary64 values",
            coverage="Synthetic test only",
            interpolation="none",
        )
        manifest["resources"].append(item)
        return item

    path = "resources/coastal.json"
    resource("gsam.depth-area.coastal", path, TABLE_SCHEMA, "mm", "json")
    payload = {
        "zone": "coastal",
        "policy_evidence": "invented exact-node policy",
        "nodes": [
            {
                "season": season,
                "duration_s": 86400,
                "area_km2": area_km2,
                "depth_mm": depth,
                "source_locator": "invented source",
                "missing_reason": None,
            }
            for season, depth in (("summer", 400), ("autumn", 500))
        ],
    }
    (staged / path).write_bytes(json_bytes(payload))
    manifest["files"][path] = file_digest(staged / path)
    for identifier, units, values in (
        (ANNUAL_EPW_ID, "mm", (60.0, 61.0, 60.4, 61.0)),
        (AUTUMN_EPW_ID, "mm", (34.0, 35.0, 36.0, 37.0)),
        (TAF_ID, "dimensionless", (1.0, 1.5, 1.5, 2.0)),
    ):
        path = f"resources/{identifier}.tif"
        item = resource(identifier, path, GRID_SCHEMA, units, "geotiff")
        item["crs"] = "EPSG:4283"
        grid = np.array(values, dtype=np.float64).reshape(2, 2)
        if masked and identifier == AUTUMN_EPW_ID:
            grid[0, 0] = -9999
        with rasterio.open(
            staged / path,
            "w",
            driver="GTiff",
            width=2,
            height=2,
            count=1,
            dtype="float64",
            crs="EPSG:4283",
            transform=Affine(0.02, 0, 140, 0, -0.02, -30),
            nodata=-9999,
        ) as dataset:
            dataset.write(grid, 1)
        manifest["files"][path] = file_digest(staged / path)

    source = staged.parent / "invented-gsam-fixture.json"
    source.write_bytes(json_bytes({"test": "invented GSAM table and factor grid fixture"}))
    source_record = manifest["sources"]["synthetic.samples"]
    source_record["title"] = "Invented GSAM test fixture"
    source_record["original_name"] = source.name
    source_record["sha256"] = file_digest(source)["sha256"]
    manifest_path.write_bytes(json_bytes(manifest))
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    (tmp_path / "project.json").write_bytes(
        json_bytes(
            {
                "schema_version": 1,
                "data_root": root.name,
                "indices": [{"path": index.name, "sha256": trusted.sha256}],
            }
        )
    )
    return RegistrySet((Registry(root, trusted, allow_synthetic=True),))


def test_same_zone_tables_keep_their_own_source_reference(tmp_path: Path) -> None:
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()
    first = _registry(tmp_path / "first", area_km2=100)
    second = _registry(tmp_path / "second", area_km2=200)
    identifier = "gsam.depth-area.coastal"
    first_ref = first.resolve(identifier).reference(identifier)
    second_ref = second.resolve(identifier).reference(identifier)
    assert first_ref != second_ref
    a = LoadedDepthArea(first, "coastal")
    b = LoadedDepthArea(second, "coastal")
    factors = CatchmentFactors(60.6, 35.5, 1.5, "test", "test", "test")
    for loaded, area, expected in ((a, 100, first_ref), (b, 200, second_ref)):
        result = loaded.calculate(
            area, 86400, factors, eligibility_evidence="test", interpolation=AreaInterpolation.EXACT
        )
        assert result.table_reference == expected
        assert result.preliminary.depth.adjusted_mm == pytest.approx(450)
    with pytest.raises(MissingSeasonalDepth):
        b.calculate(100, 86400, factors, eligibility_evidence="test", interpolation=AreaInterpolation.EXACT)
    with pytest.raises(TypeError):
        replace(a, reference=second_ref)


def test_pinned_native_and_manual_worksheet(tmp_path: Path) -> None:
    area = resolve_catchment(GeometryCatchment(POLYGON, "EPSG:4283")).area_km2
    registries = _registry(tmp_path, area_km2=area)
    result = calculate_with_native_factors(
        registries, "coastal", 86400, wkt=POLYGON, crs="EPSG:4283", eligibility_evidence="invented"
    )
    assert result.preliminary.depth.adjusted_mm == pytest.approx(450)
    assert result.preliminary.summer_adjusted_mm == pytest.approx(450)
    assert result.preliminary.autumn_adjusted_mm == pytest.approx(375)
    assert [mean.centre_count for mean in result.grid_means] == [4, 4, 4]
    assert result.area_km2 == area
    assert result.table_reference.resource_id == "gsam.depth-area.coastal"
    assert [mean.resource.resource_id for mean in result.grid_means] == [ANNUAL_EPW_ID, AUTUMN_EPW_ID, TAF_ID]
    manual = CatchmentFactors(60.6, 35.5, 1.5, "invented", "invented", "invented")
    replay = calculate_with_manual_factors(registries, "coastal", area, 86400, manual, eligibility_evidence="invented")
    assert replay.preliminary.depth == result.preliminary.depth
    assert not replay.grid_means
    with pytest.raises(ValueError, match="no exact"):
        calculate_with_manual_factors(registries, "coastal", area + 1, 86400, manual, eligibility_evidence="invented")
    with pytest.raises(ValueError, match="area bound"):
        calculate_with_manual_factors(registries, "coastal", 40001, 86400, manual, eligibility_evidence="invented")


@pytest.mark.parametrize("unexpected", [True, False])
def test_group_verifies_changes_before_return(tmp_path: Path, unexpected: bool) -> None:
    registry = _registry(tmp_path, area_km2=100).resolve(TAF_ID)
    with pytest.raises(PackError, match="unexpected|pinned size|SHA-256"):
        with registry.file_resources((ANNUAL_EPW_ID, TAF_ID), GRID_SCHEMA, "geotiff") as grids:
            path, _ = grids[TAF_ID]
            target = path.with_name("unexpected.txt") if unexpected else path
            target.write_bytes(b"changed")
    with pytest.raises(PackError):
        with registry.file_resources((ANNUAL_EPW_ID, TAF_ID), GRID_SCHEMA, "geotiff"):
            pytest.fail("changed profile should fail verification on entry")


def test_native_selected_nodata_refused(tmp_path: Path) -> None:
    area = resolve_catchment(GeometryCatchment(POLYGON, "EPSG:4283")).area_km2
    with pytest.raises(RasterCoverageError):
        calculate_with_native_factors(
            _registry(tmp_path, area_km2=area, masked=True),
            "coastal",
            86400,
            wkt=POLYGON,
            crs="EPSG:4283",
            eligibility_evidence="invented",
        )


def test_rule_based_gsam_requires_applicable_rule_and_retains_resources(tmp_path: Path) -> None:
    catchment = GeometryCatchment(POLYGON, "EPSG:4283")
    resolved = resolve_catchment(catchment)
    assert resolved.geometry is not None
    registries = _registry(tmp_path, area_km2=resolved.area_km2)
    annual = Season(SeasonKind.ANNUAL)
    request = AssessmentRequest(catchment, methods=(Method.GSAM,), seasons=(annual,), durations_s=(86400,))
    option = CandidateOptions(FactorRoute.NATIVE, "invented area", gsam_eligibility_reference="invented evidence")
    candidate = calculate_candidate(request, registries, replace(option, zone="coastal"))
    assert candidate.applicability is Applicability.NOT_ASSESSED
    assert candidate.calculation is CalculationStatus.COMPUTED
    xmin, ymin, xmax, ymax = resolved.geometry.bounds
    region = box(xmin - 1000, ymin - 1000, xmax + 1000, ymax + 1000)
    identifier = "gsam.depth-area.coastal"
    rule = ZoneRule(
        Method.GSAM,
        annual,
        "coastal",
        region,
        region,
        (86400,),
        1,
        40_000,
        0,
        registries.resolve(identifier).reference(identifier),
    )
    options = {(Method.GSAM, annual, "coastal"): option}
    run = assess_with_rules(request, registries, (rule,), qualification_reference="invented", case_options=options)
    (case,) = run.result.cases
    assert case.applicability is Applicability.APPLICABLE
    assert case.calculation is CalculationStatus.COMPUTED
    assert case.availability is Availability.READY
    assert case.depths == candidate.depths
    assert {resource.resource_id for resource in case.resources} == {identifier, ANNUAL_EPW_ID, AUTUMN_EPW_ID, TAF_ID}
    assert case.depths[0].adopted_mm is None
    two_durations = replace(rule, durations_s=(86400, 129600))
    for durations in ((86400, 129600), (129600, 86400), (129600,)):
        with patch("pmp_toolkit.data.registry.verify_installed", wraps=verify_installed) as checks:
            mixed_run = assess_with_rules(
                replace(request, durations_s=durations),
                registries,
                (two_durations,),
                qualification_reference="invented",
                case_options=options,
            )
        assert checks.call_count == 4  # rule, raster entry and exit, table
        (partial,) = mixed_run.result.cases
        assert partial.calculation is (CalculationStatus.PARTIAL if 86400 in durations else CalculationStatus.BLOCKED)
        assert partial.depths == (candidate.depths if 86400 in durations else ())
        assert any(d.code == "duration_blocked" and "129600 s" in d.message for d in partial.diagnostics)

    excluded = assess_with_rules(
        request,
        registries,
        (replace(rule, max_area_km2=1),),
        qualification_reference="invented",
        case_options=options,
    )
    assert excluded.result.cases[0].applicability is Applicability.NOT_APPLICABLE
    assert not excluded.result.cases[0].depths
    blocked = assess_with_rules(request, registries, (rule,), qualification_reference="invented")
    assert blocked.result.cases[0].calculation is CalculationStatus.BLOCKED
    assert not blocked.result.cases[0].depths

    # A qualified conditional 12 h decision must not suppress the ordinary 24 h result.
    mixed_rule = replace(rule, durations_s=(43200, 86400))
    mixed_request = replace(request, durations_s=(43200, 86400, 345600))
    mixed = assess_with_rules(
        mixed_request, registries, (mixed_rule,), qualification_reference="invented", case_options=options
    )
    (mixed_case,) = mixed.result.cases
    assert mixed_case.calculation is CalculationStatus.PARTIAL
    assert mixed_case.depths == candidate.depths
    assert [decision.duration_s for decision in mixed.decisions] == [43200, 86400, 345600]
    assert mixed.decisions[0].applicability is Applicability.APPLICABLE
    assert mixed.decisions[2].applicability is Applicability.NOT_ASSESSED
    assert any(item.code == "gsam_no_preliminary_duration" for item in mixed_case.diagnostics)

    conditional = assess_with_rules(
        replace(request, durations_s=(43200,)),
        registries,
        (mixed_rule,),
        qualification_reference="invented",
        case_options=options,
    )
    assert conditional.result.cases[0].calculation is CalculationStatus.BLOCKED
    assert not conditional.result.cases[0].depths


def test_gsam_cli_preliminary_with_pinned_config_and_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    catchment = GeometryCatchment(POLYGON, "EPSG:4283")
    registries = _registry(tmp_path, area_km2=resolve_catchment(catchment).area_km2)
    request = AssessmentRequest(
        catchment,
        methods=(Method.GSAM,),
        seasons=(Season(SeasonKind.ANNUAL),),
        durations_s=(86400,),
        packs=registries.packs,
    )
    request_file = tmp_path / "request.json"
    request_file.write_text(request_to_json(request), encoding="utf-8")
    args = [
        "calculate",
        str(request_file),
        "--config",
        str(tmp_path / "project.json"),
        "--allow-synthetic",
        "--route",
        "native",
        "--area-evidence",
        "invented",
        "--zone",
        "coastal",
    ]
    assert main(args) != 0
    assert "evidence" in capsys.readouterr().err
    report = tmp_path / "candidate.docx"
    assert main([*args, "--gsam-eligibility-reference", "invented", "--report-docx", str(report)]) == 0
    result = json.loads(capsys.readouterr().out)
    candidate = calculate_candidate(
        request,
        registries,
        CandidateOptions(FactorRoute.NATIVE, "invented", "coastal", gsam_eligibility_reference="invented"),
    )
    assert result["run"]["applicability"] == "not_assessed"
    assert result["depths"][0]["adjusted_mm"] == candidate.depths[0].adjusted_mm
    assert result["depths"][0]["preliminary_rounded_mm"] == candidate.depths[0].preliminary_rounded_mm
    cells = {cell.text for table in Document(str(report)).tables for row in table.rows for cell in row.cells}
    assert {TAF_ID, ANNUAL_EPW_ID, AUTUMN_EPW_ID} <= cells

    # The synthetic summer estimate is 400 × (60.6 / 80.8) × 1.5 = 450 mm.
    # Autumn is 500 × (35.5 / 71) × 1.5 = 375 mm. Retain the larger for this test.
    (depth,) = candidate.depths
    assert depth.preliminary_rounded_mm == 450 and depth.adopted_mm is None
    target = ParentGrossTarget(
        "gsam", "historical", "invented", 86400, candidate.catchment.area_km2, depth.preliminary_rounded_mm
    )
    spatial = distribute_gsam_from_registry(
        registries,
        SelectedGrossDepth(86400, target.gross_depth_mm, target.depth_reference),
        catchment_wkt=POLYGON,
        subareas=(("parent", POLYGON),),
        crs="EPSG:4283",
        eligibility_reference="invented",
        normalization_reference="invented normalization",
        expected_catchment_taf=candidate.gsam[0].grid_means[2],
    )
    path = write_gtsmr_geopackage(spatial, tmp_path / "parent.gpkg", event_reference=target.event_id)
    metadata, _, _, columns = read(path, layer="gtsmr_subareas")
    fields = dict(zip(metadata["fields"], columns, strict=True))
    assert list(fields["identifier"]) == ["parent"]
    assert list(fields["normalized_depth_mm"]) == pytest.approx([450], rel=1e-12)

    times = tuple(i / 8 for i in range(9))
    pattern = TemporalPattern("avm", "avm", 100, 86400, "synthetic", times, (0, 0, 0.25, 0.5, 0.5, 0.5, 0.75, 1, 1))
    storm = design_storm_from_spatial_depths(
        parent=target,
        subareas=spatial.gross_subareas,
        selection=SelectedPattern(Method.GSAM, "coastal", SeasonKind.ANNUAL, 86400, target.area_km2, pattern),
        timestep_seconds=10800,
    )
    stm, csv_path = tmp_path / "control.stm", tmp_path / "control.csv"
    render_rorb_stm(storm, ("parent",), 200, title="GSAM").write_stm(stm)
    render_tuflow_csv(storm, (("parent", "Rain"),)).write_csv(csv_path)
    expected = (0, 112.5, 112.5, 0, 0, 112.5, 112.5, 0)
    direct = parse_direct_design_stm(stm.read_bytes()).model
    assert tuple(map(float, direct.interval_depths_mm)) == expected
    with csv_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert tuple(float(row["Time_hours"]) for row in rows) == tuple(range(0, 25, 3))
    assert tuple(float(row["Rain"]) for row in rows) == (0, *expected)


def test_gsam_spatial_parent_bound_and_eligibility(tmp_path: Path) -> None:
    catchment = GeometryCatchment(POLYGON, "EPSG:4283")
    registries = _registry(tmp_path, area_km2=resolve_catchment(catchment).area_km2)
    depth = SelectedGrossDepth(86400, 100, "invented selected case")
    result = distribute_gsam_from_registry(
        registries,
        depth,
        catchment_wkt=POLYGON,
        subareas=(("parent", POLYGON),),
        crs="EPSG:4283",
        eligibility_reference="invented eligibility",
        normalization_reference="invented normalization",
    )
    assert result.eligibility_reference == "invented eligibility"
    assert result.distribution.selected_depth == depth
    assert result.distribution.normalized_volume_m3 == pytest.approx(result.distribution.target_volume_m3)
    assert result.catchment.native_mean.resource.resource_id == TAF_ID
    report = gtsmr_spatial_report_data(result, event_reference="invented event")
    assert "invented eligibility" in report.manifest_json
    large = "POLYGON ((140 -30,143 -30,143 -33,140 -33,140 -30))"
    with pytest.raises(ValueError, match="ordinary parent area bound"):
        distribute_gsam_from_registry(
            registries,
            depth,
            catchment_wkt=large,
            subareas=(("parent", large),),
            crs="EPSG:4283",
            eligibility_reference="invented",
        )
