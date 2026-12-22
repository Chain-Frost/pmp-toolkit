"""Exercise the pinned provider with invented depth tables and native grids."""

# Rasterio lacks complete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import csv
import json
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path
from typing import Literal

import numpy as np
import pytest
import rasterio
from docx import Document
from pyogrio.raw import read
from pyproj import CRS, Geod
from pyrorb.rorb_codec import parse_design_stm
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
    ManualCatchment,
    ManualOverride,
    Method,
    ParameterValue,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import PackError, Resource, TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.raster import RasterCoverageError
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.gis.applicability import ZoneRule
from pmp_toolkit.gis.catchments import resolve_catchment
from pmp_toolkit.methods.gtsmr import (
    ANNUAL_EPW_ID,
    DAF_ID,
    GRID_SCHEMA,
    TABLE_SCHEMA,
    TAF_ID,
    WINTER_EPW_ID,
    AreaInterpolation,
    CatchmentFactors,
    TableKind,
    calculate_from_registry,
    calculate_with_manual_factors,
    resource_id,
    standard_durations,
)
from pmp_toolkit.rainfall.envelope import TwelveHourPolicy
from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, distribute_from_registry
from pmp_toolkit.rainfall.model_exports import (
    ParentGrossTarget,
    design_storm_from_spatial_depths,
    render_rorb_stm,
    render_tuflow_csv,
    storm_from_spatial_depths,
)
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern
from pmp_toolkit.reporting import (
    candidate_report_data,
    envelope_run_report_data,
    render_docx,
    rule_assessment_report_data,
)
from pmp_toolkit.spatial_reporting import gtsmr_spatial_report_data, write_gtsmr_geopackage
from pmp_toolkit.workflow import (
    CandidateOptions,
    FactorRoute,
    assess_with_rules,
    calculate_candidate,
    fit_candidate_envelope,
)
from scripts.synthetic_pack import DATASET, make_pack, stage_synthetic, stage_synthetic_gsdm

POLYGON = "POLYGON ((140 -30,140.01 -30,140.01 -30.01,140 -30.01,140 -30))"


def install_fixture(
    tmp_path: Path,
    root: Path,
    *,
    profile: Literal["core", "gtsmr", "spatial"] = "core",
    crs: str = "EPSG:4326",
    interpolation: AreaInterpolation = AreaInterpolation.LINEAR_AREA,
    missing: bool = False,
    shifted: bool = False,
    taf_values: tuple[float, float, float, float] = (1.0, 1.0, 1.5, 1.5),
) -> tuple[TrustedIndex, Registry]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1", profile=profile)
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = manifest["resources"].pop()
    old = template["path"]
    (staged / old).unlink()
    del manifest["files"][old]

    def add_resource(identifier: str, path: str, schema: str, units: str, format_: str) -> Resource:
        item = deepcopy(template)
        item.update(
            id=identifier,
            path=path,
            schema=schema,
            units=units,
            format=format_,
            locator="Invented GTSMR integration fixture",
            precision="Synthetic binary64 values",
            coverage="Synthetic test only",
            interpolation="Invented test policy",
        )
        manifest["resources"].append(item)
        return item

    for kind in () if profile == "spatial" else tuple(TableKind):
        identifier = resource_id(kind)
        path = f"resources/{kind.value}.json"
        payload = {
            "table_kind": kind.value,
            "interpolation": interpolation.value,
            "policy_evidence": "invented test",
            "curves": [
                {
                    "duration_s": duration,
                    "samples": [
                        {"area_km2": 1, "depth_mm": 200, "missing_reason": None},
                        {"area_km2": 100, "depth_mm": 100, "missing_reason": None},
                    ],
                }
                for duration in standard_durations(kind)
            ],
        }
        (staged / path).write_bytes(json_bytes(payload))
        item = add_resource(identifier, path, TABLE_SCHEMA, "mm", "json")
        item["interpolation"] = interpolation.value
        manifest["files"][path] = file_digest(staged / path)

    grids = (
        (ANNUAL_EPW_ID, "mm", (30, 50, 70, 90)),
        (WINTER_EPW_ID, "mm", (41.15, 41.15, 41.15, 41.15)),
        (DAF_ID, "dimensionless", (0.8, 0.8, 0.8, 0.8)),
        (TAF_ID, "dimensionless", taf_values),
    )
    for identifier, units, values in () if profile == "gtsmr" else grids:
        path = f"resources/{identifier}.tif"
        item = add_resource(identifier, path, GRID_SCHEMA, units, "geotiff")
        item["crs"] = crs
        grid = np.array(values, dtype=np.float64).reshape(2, 2)
        if identifier == DAF_ID and missing:
            grid[0, 0] = -9999
        # Shift one grid by less than the distance from a centre to the polygon boundary.
        # A slightly larger grid extent keeps the polygon covered while changing the affine.
        if identifier == DAF_ID and shifted:
            grid = np.full((3, 3), 0.8, dtype=np.float64)
            origin = Affine(0.005, 0, 139.999, 0, -0.005, -29.999)
        else:
            origin = Affine(0.005, 0, 140, 0, -0.005, -30)
        with rasterio.open(
            staged / path,
            "w",
            driver="GTiff",
            width=grid.shape[1],
            height=grid.shape[0],
            count=1,
            dtype="float64",
            crs=crs,
            transform=origin,
            nodata=-9999,
        ) as dataset:
            dataset.write(grid, 1)
        manifest["files"][path] = file_digest(staged / path)

    source = staged.parent / "invented-gtsmr-fixture.json"
    source.write_bytes(json_bytes({"test": "invented GTSMR table and factor grid fixture"}))
    source_record = manifest["sources"]["synthetic.samples"]
    source_record["title"] = "Invented GTSMR test fixture"
    source_record["original_name"] = source.name
    source_record["sha256"] = file_digest(source)["sha256"]
    manifest_path.write_bytes(json_bytes(manifest))
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    install_pack(trusted, bundle, root)
    return trusted, Registry(root, trusted, allow_synthetic=True)


def make_registry(tmp_path: Path, *, missing: bool = False, shifted: bool = False) -> RegistrySet:
    _, registry = install_fixture(tmp_path, tmp_path / "installed", missing=missing, shifted=shifted)
    return RegistrySet((registry,))


@pytest.fixture(scope="module")
def spatial_registry(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Registry]:
    # Reuse only the unchanged, valid spatial pack. Invalid-grid cases create separate packs.
    tmp_path = tmp_path_factory.mktemp("gtsmr-spatial")
    _, registry = install_fixture(tmp_path, tmp_path / "installed", profile="spatial", crs="EPSG:4283")
    yield registry
    registry.verify()


def test_native_and_manual_results(tmp_path: Path) -> None:
    registries = make_registry(tmp_path)
    annual = calculate_from_registry(registries, TableKind.COASTAL_ANNUAL, 1, wkt=POLYGON, crs="EPSG:4326")
    assert annual.preliminary.factors.maf == pytest.approx(0.5)
    assert annual.preliminary.depths[0].adjusted_mm == pytest.approx(100)
    assert annual.preliminary.depths[0].preliminary_rounded_mm == 100
    assert len(annual.preliminary.depths) == 6
    assert tuple(grid.centre_count for grid in annual.grid_means) == (4, 4, 4)
    assert tuple(grid.resource.resource_id for grid in annual.grid_means) == (ANNUAL_EPW_ID, DAF_ID, TAF_ID)
    assert annual.table_reference.resource_id == resource_id(TableKind.COASTAL_ANNUAL)
    winter = calculate_from_registry(registries, TableKind.SWWA_WINTER, 1, wkt=POLYGON, crs="EPSG:4326")
    assert winter.preliminary.factors.maf == pytest.approx(0.5)
    assert winter.grid_means[0].resource.resource_id == WINTER_EPW_ID
    assert len(winter.preliminary.depths) == 5
    manual = CatchmentFactors(60, SeasonKind.ANNUAL, 0.8, 1.25, "test", "test", "test", "manual comparison")
    explicit = calculate_with_manual_factors(registries, TableKind.COASTAL_ANNUAL, 1, manual)
    assert explicit.preliminary.depths == annual.preliminary.depths
    assert explicit.grid_means == ()


def test_no_point_refusal(tmp_path: Path) -> None:
    registries = make_registry(tmp_path)
    polygon = "POLYGON ((140 -30,140.001 -30,140.001 -30.001,140 -30.001,140 -30))"
    with pytest.raises(RasterCoverageError, match="No native"):
        calculate_from_registry(registries, TableKind.INLAND_ANNUAL, 1, wkt=polygon, crs="EPSG:4326")


def test_nodata_refusal(tmp_path: Path) -> None:
    registries = make_registry(tmp_path, missing=True)
    with pytest.raises(RasterCoverageError):
        calculate_from_registry(registries, TableKind.INLAND_ANNUAL, 1, wkt=POLYGON, crs="EPSG:4326")


def test_grid_alignment_refusal(tmp_path: Path) -> None:
    registries = make_registry(tmp_path, shifted=True)
    with pytest.raises(ValueError, match="identical native geometry"):
        calculate_from_registry(registries, TableKind.INLAND_ANNUAL, 1, wkt=POLYGON, crs="EPSG:4326")


@pytest.mark.parametrize("interpolation", [AreaInterpolation.EXACT_ONLY, AreaInterpolation.LOG_AREA])
def test_gda94_split_profile_replay(tmp_path: Path, interpolation: AreaInterpolation) -> None:
    """Invented same-version profiles, with the owner-adopted CRS assignment."""
    root = tmp_path / "installed"
    numeric_index, numeric = install_fixture(tmp_path / "numeric", root, profile="gtsmr", interpolation=interpolation)
    spatial_index, spatial = install_fixture(tmp_path / "spatial", root, profile="spatial", crs="EPSG:4283")
    registries = RegistrySet.open_selected(
        root,
        (numeric_index, spatial_index),
        requested=(numeric.pack, spatial.pack),
        allow_synthetic=True,
    )
    assert registries.packs == (numeric.pack, spatial.pack)
    for kind, epw_id, count in (
        (TableKind.COASTAL_ANNUAL, ANNUAL_EPW_ID, 6),
        (TableKind.SWWA_WINTER, WINTER_EPW_ID, 5),
    ):
        exact = calculate_from_registry(registries, kind, 1, wkt=POLYGON, crs="EPSG:4283")
        assert exact.table_reference.pack == numeric.pack
        assert len(exact.preliminary.depths) == count
        assert exact.preliminary.depths[0].adjusted_mm == pytest.approx(100)
        assert tuple(grid.resource.resource_id for grid in exact.grid_means) == (epw_id, DAF_ID, TAF_ID)
        assert all(grid.resource.pack == spatial.pack for grid in exact.grid_means)
        assert all(grid.crs == "EPSG:4283" and grid.centre_count == grid.valid_count == 4 for grid in exact.grid_means)
        if interpolation is AreaInterpolation.EXACT_ONLY:
            with pytest.raises(ValueError, match="No admitted area interpolation"):
                calculate_from_registry(registries, kind, 10, wkt=POLYGON, crs="EPSG:4283")
        else:
            midpoint = calculate_from_registry(registries, kind, 10, wkt=POLYGON, crs="EPSG:4283")
            assert midpoint.preliminary.lookups[0].interpolation is AreaInterpolation.LOG_AREA
            assert midpoint.preliminary.depths[0].raw_depths[0].depth_mm == pytest.approx(150)
            assert midpoint.preliminary.depths[0].adjusted_mm == pytest.approx(75)
            assert midpoint.preliminary.depths[0].preliminary_rounded_mm == 80
    with pytest.raises(PackError, match="CRS"):
        calculate_from_registry(registries, TableKind.COASTAL_ANNUAL, 1, wkt=POLYGON, crs="EPSG:4326")


def test_candidate_workflow_native_and_manual(tmp_path: Path) -> None:
    root = tmp_path / "installed"
    _, numeric = install_fixture(tmp_path / "numeric", root, profile="gtsmr")
    _, spatial = install_fixture(tmp_path / "spatial", root, profile="spatial", crs="EPSG:4283")
    registries = RegistrySet((numeric, spatial))
    # Stay clear of the outer raster boundary after the library CRS round trip.
    geometry = GeometryCatchment(
        "POLYGON ((140.0001 -30.0001,140.0099 -30.0001,140.0099 -30.0099,140.0001 -30.0099,140.0001 -30.0001))",
        "EPSG:4283",
    )
    request = AssessmentRequest(
        geometry, methods=(Method.GTSMR,), seasons=(Season(SeasonKind.ANNUAL),), durations_s=(43200, 86400)
    )
    native = calculate_candidate(request, registries, CandidateOptions(FactorRoute.NATIVE, "invented", "coastal"))
    assert native.calculation is CalculationStatus.PARTIAL
    assert native.gtsmr is not None
    assert native.catchment.geometry_sha256 is not None
    assert tuple(grid.centre_count for grid in native.gtsmr.grid_means) == (4, 4, 4)
    assert native.depths[0].duration_s == 86400
    assert native.depths[0].adopted_mm is None
    report = candidate_report_data(native)
    assert report.sections[0].applicability == "not_assessed"
    assert json.loads(report.manifest_json)["record"]["run"] == json.loads(json.dumps(asdict(native)))
    nan_grid = replace(native.gtsmr.grid_means[0], nodata=float("nan"))
    nan_run = replace(native, gtsmr=replace(native.gtsmr, grid_means=(nan_grid, *native.gtsmr.grid_means[1:])))
    assert (
        json.loads(candidate_report_data(nan_run).manifest_json)["record"]["run"]["gtsmr"]["grid_means"][0]["nodata"]
        == "nan"
    )

    manual = AssessmentRequest(
        ManualCatchment(native.catchment.area_km2),
        methods=request.methods,
        seasons=request.seasons,
        durations_s=(86400,),
        overrides=tuple(
            ManualOverride(ParameterValue(name, value, unit, "invented"), "invented", Method.GTSMR)
            for name, value, unit in (
                ("epw_mm", 60, "mm"),
                ("daf", 0.8, "dimensionless"),
                ("taf", 1.25, "dimensionless"),
            )
        ),
    )
    replay = calculate_candidate(manual, registries, CandidateOptions(FactorRoute.MANUAL, "invented", "coastal"))
    assert replay.depths == native.depths
    assert replay.gtsmr is not None
    assert replay.gtsmr.grid_means == ()

    gsdm_work = tmp_path / "gsdm"
    gsdm_work.mkdir()
    stage_synthetic_gsdm(gsdm_work / "staged", "0.1.0-synthetic.1")
    index, archive = make_pack(gsdm_work / "staged", gsdm_work)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    install_pack(trusted, archive, root)
    gsdm = Registry(root, trusted, allow_synthetic=True)
    gsdm_request = AssessmentRequest(
        geometry,
        methods=(Method.GSDM,),
        seasons=request.seasons,
        durations_s=(3600,),
        overrides=(
            ManualOverride(ParameterValue("maximum_duration_s", 3600, "s", "invented"), "invented"),
            ManualOverride(ParameterValue("eaf", 1, "dimensionless", "invented"), "invented"),
        ),
    )
    result = calculate_candidate(
        gsdm_request, RegistrySet((gsdm, spatial)), CandidateOptions(FactorRoute.NATIVE, "invented")
    )
    assert result.calculation is CalculationStatus.COMPUTED
    mean = result.gsdm[0].inputs.moisture.native_mean
    assert mean is not None
    assert mean.centre_count == 4 and mean.mean == 60
    assert result.gsdm[0].raw_maf == 60 / 104.5


def test_candidate_envelope_replay(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "installed"
    tropical_index, tropical = install_fixture(tmp_path / "long", root, profile="gtsmr")
    short_work = tmp_path / "short"
    short_work.mkdir()
    stage_synthetic_gsdm(short_work / "staged", "0.1.0-synthetic.1")
    index, archive = make_pack(short_work / "staged", short_work)
    short_index = TrustedIndex(index, file_digest(index)["sha256"])
    install_pack(short_index, archive, root)
    short = Registry(root, short_index, allow_synthetic=True)
    registries = RegistrySet((tropical, short))
    long_request = AssessmentRequest(
        ManualCatchment(1),
        methods=(Method.GTSMR,),
        seasons=(Season(SeasonKind.ANNUAL),),
        durations_s=(86400, 129600),
        overrides=tuple(
            ManualOverride(ParameterValue(name, value, unit, "invented"), "invented")
            for name, value, unit in (
                ("epw_mm", 60, "mm"),
                ("daf", 0.8, "dimensionless"),
                ("taf", 1.25, "dimensionless"),
            )
        ),
    )
    short_request = AssessmentRequest(
        long_request.catchment,
        methods=(Method.GSDM,),
        seasons=long_request.seasons,
        durations_s=(3600,),
        overrides=tuple(
            ManualOverride(ParameterValue(name, value, unit, "invented"), "invented")
            for name, value, unit in (
                ("maximum_duration_s", 3600, "s"),
                ("eaf", 1, "dimensionless"),
                ("maf", 1, "dimensionless"),
            )
        ),
    )
    long_run = calculate_candidate(
        long_request, registries, CandidateOptions(FactorRoute.MANUAL, "invented", "coastal")
    )
    short_run = calculate_candidate(short_request, registries, CandidateOptions(FactorRoute.MANUAL, "invented"))
    fitted = fit_candidate_envelope(
        long_run,
        short_run,
        case_reference="invented",
        eligibility_reference="invented",
        twelve_hour_policy=TwelveHourPolicy.PROVIDED,
        twelve_hour_reference="invented",
        twelve_hour_depth_mm=240,
    )
    assert [depth.candidate_mm for depth in fitted.envelope.depths] == [240, 240, 240, 240]
    assert all(depth.adopted_mm is None for depth in fitted.envelope.depths)
    with pytest.raises(ValueError, match="same catchment"):
        fit_candidate_envelope(
            long_run,
            replace(short_run, catchment=replace(short_run.catchment, area_km2=2)),
            case_reference="invented",
            eligibility_reference="invented",
        )
    with pytest.raises(ValueError, match="absent GSDM"):
        fit_candidate_envelope(long_run, None, case_reference="invented", eligibility_reference="invented")
    long_path = tmp_path / "long.json"
    short_path = tmp_path / "short.json"
    long_path.write_text(request_to_json(long_request), encoding="utf-8")
    short_path.write_text(request_to_json(short_request), encoding="utf-8")
    args = [
        "envelope",
        str(long_path),
        "--gsdm-request",
        str(short_path),
        "--data-root",
        str(root),
        "--index",
        str(tropical_index.path),
        tropical_index.sha256,
        "--index",
        str(short_index.path),
        short_index.sha256,
        "--allow-synthetic",
        "--route",
        "manual",
        "--zone",
        "coastal",
        "--area-evidence",
        "invented",
        "--case-reference",
        "invented",
        "--eligibility-reference",
        "invented",
        "--twelve-hour-policy",
        "provided",
        "--twelve-hour-reference",
        "invented",
        "--twelve-hour-depth-mm",
        "240",
    ]
    assert main(args) == 0
    first = capsys.readouterr().out
    assert json.loads(first)["run"]["envelope"]["rounded_candidate_mm"] == [240, 240, 240, 240]
    report = envelope_run_report_data(fitted)
    assert json.loads(report.manifest_json)["record"] == json.loads(first)
    assert {row.record_id for row in report.depth_rows} == {"gsdm_preliminary", "gtsmr_preliminary", "historical"}
    assert all(row.depth_mm is None for row in report.depth_rows if row.stage == "adopted")
    assert main(args) == 0
    assert capsys.readouterr().out == first


def test_cli_native_coverage_refusal(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "installed"
    numeric_index, numeric = install_fixture(tmp_path / "numeric", root, profile="gtsmr")
    spatial_index, spatial = install_fixture(
        tmp_path / "spatial", root, profile="spatial", crs="EPSG:4283", missing=True
    )
    geometry = GeometryCatchment(
        "POLYGON ((140.0001 -30.0001,140.0099 -30.0001,140.0099 -30.0099,140.0001 -30.0099,140.0001 -30.0001))",
        "EPSG:4283",
    )
    request = AssessmentRequest(
        geometry,
        methods=(Method.GTSMR,),
        seasons=(Season(SeasonKind.ANNUAL),),
        durations_s=(86400,),
        packs=(numeric.pack, spatial.pack),
    )
    path = tmp_path / "request.json"
    path.write_text(request_to_json(request), encoding="utf-8")
    options = [
        "--data-root",
        str(root),
        "--index",
        str(numeric_index.path),
        numeric_index.sha256,
        "--index",
        str(spatial_index.path),
        spatial_index.sha256,
        "--allow-synthetic",
        "--route",
        "native",
        "--zone",
        "coastal",
        "--area-evidence",
        "invented",
    ]
    assert main(["calculate", str(path), *options]) == 7
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["status"] == "data_error"
    assert error["coverage"] == {
        "status": "unavailable",
        "centre_count": 4,
        "valid_count": 3,
        "nodata_count": 1,
        "invalid_count": 0,
    }
    assert main(["batch", str(path), *options]) == 8
    row = json.loads(capsys.readouterr().out)["rows"][0]
    assert row == {"line": 1, "exit_code": 7, **error}
    assert "candidate" not in row


def _partition(split: float) -> tuple[str, tuple[tuple[str, str], ...]]:
    # Node the parent at the endpoints of the shared edge before area projection.
    parent = f"POLYGON ((140 -30,140.01 -30,140.01 {split},140.01 -30.01,140 -30.01,140 {split},140 -30))"
    north = f"POLYGON ((140 -30,140.01 -30,140.01 {split},140 {split},140 -30))"
    south = f"POLYGON ((140 {split},140.01 {split},140.01 -30.01,140 -30.01,140 {split}))"
    return parent, (("north", north), ("south", south))


def _geodetic_area(top: float, bottom: float, width: float = 0.01) -> float:
    # Independent GRS80 polygon-area check on the small synthetic rectangles.
    # Split each horizontal edge into 100 equal segments to follow parallels.
    longitudes = [140 + i * width / 100 for i in range(101)]
    area, _ = Geod(ellps="GRS80").polygon_area_perimeter(
        longitudes + list(reversed(longitudes)), [top] * 101 + [bottom] * 101
    )
    return abs(area) / 1e6


def test_spatial_taf_native_receipts_and_fractional_physical_volume(spatial_registry: Registry) -> None:
    registry = spatial_registry
    registries = RegistrySet((registry,))
    parent, children = _partition(-30.004)
    depth = SelectedGrossDepth(86400, 100, "synthetic historical")
    result = distribute_from_registry(
        registries,
        depth,
        catchment_wkt=parent,
        subareas=children,
        crs="EPSG:4283",
        normalization_reference="synthetic conservative comparison",
    )
    assert result.catchment.native_mean.mean == 1.25
    assert result.catchment.native_mean.centre_count == 4
    assert [receipt.native_mean.mean for _, receipt in result.subareas] == [1, 1.5]
    assert [receipt.native_mean.centre_count for _, receipt in result.subareas] == [2, 2]
    assert result.shared_boundary_centre_excess == 0
    assert result.catchment.native_mean.resource == registry.reference(TAF_ID)
    for _, receipt in result.subareas:
        assert receipt.native_mean.resource == result.catchment.native_mean.resource
        assert receipt.native_mean.crs == "EPSG:4283"
        assert receipt.geometry.area_method == "equal_area_9473_segmentized_v1"
        assert receipt.geometry.geometry_sha256 is not None
        assert receipt.native_mean.valid_count == receipt.native_mean.centre_count
    distribution = result.distribution
    report = gtsmr_spatial_report_data(result, event_reference="synthetic event")
    assert report.result is result
    record = json.loads(report.manifest_json)
    assert record["distribution"] == json.loads(json.dumps(asdict(distribution)))
    assert record["native"]["catchment"]["geometry"]["geometry_sha256"] == result.catchment.geometry.geometry_sha256
    assert record["native"]["subareas"][0]["native_mean"]["centre_count"] == 2
    assert record["native"]["subareas"][1]["native_mean"]["resource"]["resource_id"] == TAF_ID
    assert [row.raw_depth_mm for row in distribution.subareas] == [80, 120]
    # Independent physical integration, splitting at the raster cell-row
    # boundary. The southern subarea covers a fraction of the northern row.
    north = _geodetic_area(-30, -30.004)
    middle = _geodetic_area(-30.004, -30.005)
    south = _geodetic_area(-30.005, -30.01)
    expected_raw = 1000 * (80 * north + 120 * (middle + south))
    expected_target = 100_000 * (north + middle + south)
    assert distribution.raw_volume_m3 == pytest.approx(expected_raw, rel=1e-6)
    assert distribution.target_volume_m3 == pytest.approx(expected_target, rel=1e-6)
    assert distribution.raw_volume_imbalance_m3 > 0
    assert distribution.normalized_volume_m3 == pytest.approx(distribution.target_volume_m3, rel=1e-12)
    for row, shared, (_, receipt) in zip(distribution.subareas, result.gross_subareas, result.subareas, strict=True):
        assert shared.identifier == row.identifier
        assert shared.geometry_sha256 == receipt.geometry.geometry_sha256
        assert shared.area_km2 == row.area_km2
        assert shared.raw_depth_mm == pytest.approx(row.raw_depth_mm)
        assert shared.gross_depth_mm == pytest.approx(row.normalized_depth_mm)
        assert shared.raw_volume_mm_km2 * 1000 == pytest.approx(row.raw_volume_m3)
        assert shared.gross_volume_mm_km2 * 1000 == pytest.approx(row.normalized_volume_m3)
        assert shared.climate_factor == 1
    replay = distribute_from_registry(
        registries,
        SelectedGrossDepth(86400, 125, "synthetic historical", "synthetic +25%"),
        catchment_wkt=parent,
        subareas=children,
        crs="EPSG:4283",
        expected_catchment_taf=result.catchment.native_mean,
        normalization_reference="synthetic conservative comparison",
    )
    assert replay.distribution.raw_volume_m3 == pytest.approx(1.25 * distribution.raw_volume_m3)
    assert replay.distribution.normalized_volume_m3 == pytest.approx(1.25 * distribution.target_volume_m3)
    for historical, scenario in zip(result.gross_subareas, replay.gross_subareas, strict=True):
        assert scenario.climate_factor == 1
        assert scenario.gross_depth_mm == pytest.approx(1.25 * historical.gross_depth_mm)
    for changed in (
        replace(result.catchment.native_mean, mean=1.5),
        replace(result.catchment.native_mean, coverage="partial"),
        replace(result.catchment.native_mean, nodata_count=1),
        replace(result.catchment.native_mean, boundary_rule="strict contains"),
    ):
        with pytest.raises(ValueError, match="receipt does not match"):
            distribute_from_registry(
                registries,
                depth,
                catchment_wkt=parent,
                subareas=children,
                crs="EPSG:4283",
                expected_catchment_taf=changed,
            )


def test_spatial_taf_shared_boundary_and_refusals(spatial_registry: Registry) -> None:
    registry = spatial_registry
    registries = RegistrySet((registry,))
    depth = SelectedGrossDepth(86400, 100, "synthetic")
    parent, children = _partition(-30.0025)
    result = distribute_from_registry(registries, depth, catchment_wkt=parent, subareas=children, crs="EPSG:4283")
    assert result.shared_boundary_centre_excess == 2
    assert [receipt.native_mean.centre_count for _, receipt in result.subareas] == [2, 4]
    assert [row.raw_depth_mm for row in result.distribution.subareas] == [80, 100]
    assert [row.gross_depth_mm for row in result.gross_subareas] == pytest.approx([80, 100])
    assert all(row.normalisation_factor == row.climate_factor == 1 for row in result.gross_subareas)
    with pytest.raises(ValueError, match="cover the parent"):
        distribute_from_registry(registries, depth, catchment_wkt=parent, subareas=children[:1], crs="EPSG:4283")
    with pytest.raises(ValueError, match="overlap"):
        distribute_from_registry(
            registries, depth, catchment_wkt=parent, subareas=children + (("whole", parent),), crs="EPSG:4283"
        )
    with pytest.raises(PackError, match="CRS"):
        distribute_from_registry(registries, depth, catchment_wkt=parent, subareas=children, crs="EPSG:4326")
    parent, children = _partition(-30.001)
    with pytest.raises(RasterCoverageError, match="No native"):
        distribute_from_registry(registries, depth, catchment_wkt=parent, subareas=children, crs="EPSG:4283")
    outside = "POLYGON ((140 -30,140.02 -30,140.02 -30.01,140 -30.01,140 -30))"
    with pytest.raises(RasterCoverageError, match="outside"):
        distribute_from_registry(
            registries, depth, catchment_wkt=outside, subareas=(("whole", outside),), crs="EPSG:4283"
        )


@pytest.mark.parametrize("values", [(-9999, 1, 1.5, 1.5), (0.5, 0.5, 0.5, 0.5)])
def test_spatial_taf_invalid_native_data(tmp_path: Path, values: tuple[float, float, float, float]) -> None:
    _, registry = install_fixture(
        tmp_path, tmp_path / "installed", profile="spatial", crs="EPSG:4283", taf_values=values
    )
    parent, children = _partition(-30.005)
    with pytest.raises((RasterCoverageError, ValueError), match="masked|TAF"):
        distribute_from_registry(
            RegistrySet((registry,)),
            SelectedGrossDepth(86400, 100, "synthetic"),
            catchment_wkt=parent,
            subareas=children,
            crs="EPSG:4283",
        )


def test_spatial_taf_multipart_and_hole(tmp_path: Path) -> None:
    _, registry = install_fixture(
        tmp_path, tmp_path / "installed", profile="spatial", crs="EPSG:4283", taf_values=(1, 1.25, 1.5, 2)
    )
    registries = RegistrySet((registry,))
    depth = SelectedGrossDepth(86400, 100, "synthetic")
    west = "(140 -30,140.004 -30,140.004 -30.01,140 -30.01,140 -30)"
    east = "(140.006 -30,140.01 -30,140.01 -30.01,140.006 -30.01,140.006 -30)"
    result = distribute_from_registry(
        registries,
        depth,
        catchment_wkt=f"MULTIPOLYGON (({west}),({east}))",
        subareas=(("west", f"POLYGON ({west})"), ("east", f"POLYGON ({east})")),
        crs="EPSG:4283",
    )
    assert result.catchment.native_mean.centre_count == 4
    assert result.catchment.native_mean.mean == 1.4375
    assert [receipt.native_mean.mean for _, receipt in result.subareas] == [1.25, 1.625]
    assert [row.raw_depth_mm for row in result.distribution.subareas] == pytest.approx(
        [100 * 1.25 / 1.4375, 100 * 1.625 / 1.4375]
    )
    assert result.shared_boundary_centre_excess == 0
    # Exclude the northwest native centre using a hole fully within its cell.
    polygon = (
        "POLYGON ((140 -30,140.01 -30,140.01 -30.01,140 -30.01,140 -30),"
        "(140.002 -30.002,140.003 -30.002,140.003 -30.003,140.002 -30.003,140.002 -30.002))"
    )
    hole = distribute_from_registry(
        registries, depth, catchment_wkt=polygon, subareas=(("whole", polygon),), crs="EPSG:4283"
    )
    assert hole.catchment.native_mean.centre_count == 3
    assert hole.catchment.native_mean.mean == pytest.approx((1.25 + 1.5 + 2) / 3)
    assert hole.distribution.subareas[0].raw_depth_mm == 100
    assert hole.distribution.raw_volume_imbalance_m3 == 0


@pytest.mark.parametrize(
    ("zone", "season_kind", "table", "epw"),
    [
        ("coastal", SeasonKind.ANNUAL, TableKind.COASTAL_ANNUAL, ANNUAL_EPW_ID),
        ("inland", SeasonKind.ANNUAL, TableKind.INLAND_ANNUAL, ANNUAL_EPW_ID),
        ("swwa", SeasonKind.WINTER, TableKind.SWWA_WINTER, WINTER_EPW_ID),
    ],
)
def test_qualified_rule_native_gtsmr_dispatch(
    tmp_path: Path, zone: str, season_kind: SeasonKind, table: TableKind, epw: str
) -> None:
    """Invented zones, tables and patterns exercise routing and mass balance only."""
    root = tmp_path / "installed"
    _, numeric = install_fixture(tmp_path / "numeric", root, profile="gtsmr")
    _, spatial = install_fixture(tmp_path / "spatial", root, profile="spatial", crs="EPSG:4283")
    zones_work = tmp_path / "zones"
    zones_work.mkdir()
    stage_synthetic(zones_work / "staged", "0.1.0-synthetic.1")
    index, archive = make_pack(zones_work / "staged", zones_work)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    install_pack(trusted, archive, root)
    zones = Registry(root, trusted, allow_synthetic=True)
    geometry = GeometryCatchment(
        "POLYGON ((140.0001 -30.0001,140.0099 -30.0001,140.0099 -30.004,"
        "140.0099 -30.0099,140.0001 -30.0099,140.0001 -30.004,140.0001 -30.0001))",
        "EPSG:4283",
    )
    resolved = resolve_catchment(geometry)
    assert resolved.geometry is not None
    west, south, east, north = resolved.geometry.bounds
    season = Season(season_kind)
    rule = ZoneRule(
        Method.GTSMR,
        season,
        zone,
        box(west - 100, south - 100, east + 100, north + 100),
        box(west - 200, south - 200, east + 200, north + 200),
        (86400,),
        1,
        100,
        0,
        zones.reference(DATASET),
    )
    # The GTSMR fixture's minimum area is 1 km²; this source polygon is larger.
    assert 1 < resolved.area_km2 < 100
    request = AssessmentRequest(geometry, methods=(Method.GTSMR,), seasons=(season,), durations_s=(86400,))
    options = {(Method.GTSMR, season, zone): CandidateOptions(FactorRoute.NATIVE, "invented")}
    registries = RegistrySet((numeric, spatial, zones))
    run = assess_with_rules(request, registries, (rule,), qualification_reference="invented", case_options=options)
    (case,) = run.result.cases
    assert case.applicability is Applicability.APPLICABLE
    assert case.calculation is CalculationStatus.COMPUTED
    assert case.availability is Availability.READY
    assert case.depths[0].adopted_mm is None
    assert case.resources[0] == rule.resource
    assert {resource.resource_id for resource in case.resources} == {
        DATASET,
        resource_id(table),
        epw,
        DAF_ID,
        TAF_ID,
    }
    ((_, candidate),) = run.candidates
    assert candidate.gtsmr is not None
    assert candidate.options.zone == zone
    assert tuple(mean.centre_count for mean in candidate.gtsmr.grid_means) == (4, 4, 4)
    assert candidate.catchment == run.catchment
    refused = assess_with_rules(
        request, RegistrySet((numeric, zones)), (rule,), qualification_reference="invented", case_options=options
    )
    assert refused.result.cases[0].availability is Availability.MISSING
    assert refused.result.cases[0].calculation is CalculationStatus.BLOCKED
    assert refused.result.cases[0].depths == ()

    # The invented linear table falls by 100 mm over 99 km². Both EPW ratios
    # are 1/2, DAF × mean TAF is 1. Neither the engine nor its subarea totals
    # supply the independent area and depth references.
    north_area = _geodetic_area(-30.0001, -30.004, 0.0098)
    south_area = _geodetic_area(-30.004, -30.0099, 0.0098)
    area = north_area + south_area
    assert resolved.area_km2 == pytest.approx(area, rel=1e-6)
    (depth,) = case.depths
    assert depth.adjusted_mm == pytest.approx((200 - (area - 1) * 100 / 99) / 2, rel=1e-6)
    assert depth.preliminary_rounded_mm == 100
    report = tmp_path / "assessment.docx"
    report.write_bytes(render_docx(rule_assessment_report_data(run)))
    cells = {cell.text for tab in Document(str(report)).tables for row in tab.rows for cell in row.cells}
    assert {epw, resource_id(table), TAF_ID} <= cells

    # Explicitly select the preliminary value for a gross rainfall test only.
    parent = ParentGrossTarget(
        zone, "historical", "synthetic 24 h", 86400, resolved.area_km2, depth.preliminary_rounded_mm
    )
    spatial_run = distribute_from_registry(
        registries,
        SelectedGrossDepth(86400, parent.gross_depth_mm, parent.depth_reference),
        catchment_wkt=geometry.wkt,
        subareas=(
            ("north", box(140.0001, -30.004, 140.0099, -30.0001).wkt),
            ("south", box(140.0001, -30.0099, 140.0099, -30.004).wkt),
        ),
        crs=geometry.crs,
        normalization_reference="synthetic area closure",
        expected_catchment_taf=candidate.gtsmr.grid_means[2],
    )
    # Native TAFs 1 and 1.5 imply raw depths of 80 and 120 mm.
    scale = 100 * area / (80 * north_area + 120 * south_area)
    expected = (80 * scale, 120 * scale)
    gpkg = write_gtsmr_geopackage(spatial_run, tmp_path / "design.gpkg", event_reference=zone)
    metadata, _, _, columns = read(gpkg, layer="gtsmr_subareas")
    fields = dict(zip(metadata["fields"], columns, strict=True))
    assert list(fields["identifier"]) == ["north", "south"]
    assert list(fields["normalized_depth_mm"]) == pytest.approx(expected, rel=1e-6)

    pattern = TemporalPattern(
        "synthetic", "individual", 100, 86400, "invented", (0, 0.25, 0.5, 0.75, 1), (0, 0.25, 0.25, 0.75, 1)
    )
    storm = design_storm_from_spatial_depths(
        parent=parent,
        subareas=spatial_run.gross_subareas,
        selection=SelectedPattern(Method.GTSMR, zone, season_kind, 86400, resolved.area_km2, pattern),
        timestep_seconds=21600,
    )
    stm, boundary = tmp_path / "design.stm", tmp_path / "design.csv"
    render_rorb_stm(storm, ("south", "north"), 200, title=zone).write_stm(stm)
    render_tuflow_csv(storm, (("north", "N"), ("south", "S"))).write_csv(boundary)
    payload = stm.read_bytes()
    totals = tuple(map(float, parse_design_stm(payload).model.depths_mm))
    assert totals == pytest.approx(expected[::-1], rel=1e-6)
    lines = payload.decode().splitlines()
    assert float(lines[2].split(",")[0]) == 6
    weights = tuple(float(w) for w in lines[5].split(",")[:-1])
    fractions = (0.25, 0, 0.5, 0.25)
    assert tuple(w / sum(weights) for w in weights) == pytest.approx(fractions, rel=1e-12)
    with boundary.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [float(r["Time_hours"]) for r in rows] == [0, 6, 12, 18, 24, 30]
    for key, total in zip(("S", "N"), totals, strict=True):
        assert [float(r[key]) for r in rows] == pytest.approx([0, *(f * total for f in fractions), 0], rel=1e-12)
    volumes = [(north_area * float(r["N"]) + south_area * float(r["S"])) * 1000 for r in rows[1:5]]
    assert volumes == pytest.approx([100_000 * area * f for f in fractions], rel=1e-6)


@pytest.mark.parametrize("normalize", [False, True])
def test_spatial_taf_to_model_exports_preserves_selected_scenario(spatial_registry: Registry, normalize: bool) -> None:
    registry = spatial_registry
    parent, children = _partition(-30.004)
    selected_depth = SelectedGrossDepth(86400, 125, "synthetic historical", "synthetic +25%")
    result = distribute_from_registry(
        RegistrySet((registry,)),
        selected_depth,
        catchment_wkt=parent,
        subareas=children,
        crs="EPSG:4283",
        normalization_reference="synthetic conservative comparison" if normalize else None,
    )
    # An explicitly chosen synthetic parent pattern, not a BoM pattern or
    # source applicability assertion. Preserve the native TAF receipt above.
    pattern = TemporalPattern(
        "synthetic", "individual", 100, 86400, "invented", (0, 0.25, 0.5, 0.75, 1), (0, 0.25, 0.25, 0.75, 1)
    )
    selection = SelectedPattern(
        Method.GTSMR, "coastal", SeasonKind.ANNUAL, 86400, result.distribution.catchment_area_km2, pattern
    )
    storm = storm_from_spatial_depths(
        event_id="synthetic spatial scenario",
        depth_kind="scenario",
        depth_reference="synthetic historical +25%",
        subareas=result.gross_subareas,
        duration_seconds=selected_depth.duration_s,
        selection=selection,
        timestep_seconds=21600,
    )
    assert storm.depth_kind == "scenario"
    assert storm.time_edges_seconds == (0, 21600, 43200, 64800, 86400)
    expected_volume = result.distribution.normalized_volume_m3 if normalize else result.distribution.raw_volume_m3
    assert expected_volume is not None
    assert storm.total_volume_m3 == pytest.approx(expected_volume, rel=1e-12)
    assert storm.interval_volumes_m3 == pytest.approx(
        (expected_volume / 4, 0, expected_volume / 2, expected_volume / 4), rel=1e-12
    )
    for shared, area in zip(result.gross_subareas, storm.subareas, strict=True):
        assert shared.climate_factor == 1
        assert area.gross_depth_mm == shared.gross_depth_mm
        assert area.volume_m3 == pytest.approx(shared.gross_volume_mm_km2 * 1000, rel=1e-12)
    rorb = render_rorb_stm(storm, ("south", "north"), 200, title="Synthetic TAF scenario")
    parsed = parse_design_stm(rorb.payload).model
    expected_depths = tuple(area.gross_depth_mm for area in reversed(storm.subareas))
    assert tuple(map(float, parsed.depths_mm)) == pytest.approx(expected_depths, rel=1e-12)
    tuflow = render_tuflow_csv(storm, (("south", "Rain_S"), ("north", "Rain_N")))
    assert tuple(map(float, tuflow.boundary.totals_mm)) == pytest.approx(expected_depths, rel=1e-12)
    assert tuflow.boundary.time_edges_seconds == storm.time_edges_seconds
    assert tuflow.boundary.trailing_zero_added
    assert tuflow.storm == rorb.inputs.storm == storm


@pytest.mark.parametrize("normalize", [False, True])
@pytest.mark.parametrize("output_crs", [None, "EPSG:28355"])
def test_spatial_geopackage_roundtrip(
    tmp_path: Path, spatial_registry: Registry, normalize: bool, output_crs: str | None
) -> None:
    registry = spatial_registry
    parent, children = _partition(-30.004)
    result = distribute_from_registry(
        RegistrySet((registry,)),
        SelectedGrossDepth(86400, 125, "synthetic depth", "synthetic scenario"),
        catchment_wkt=parent,
        subareas=children,
        crs="EPSG:4283",
        normalization_reference="synthetic normalization" if normalize else None,
    )
    path = tmp_path / "rainfall.gpkg"
    assert write_gtsmr_geopackage(result, path, event_reference="test", output_crs=output_crs) == path
    metadata, _, geometries, columns = read(path, layer="gtsmr_subareas")
    assert CRS.from_user_input(metadata["crs"]) == CRS.from_user_input(output_crs or "EPSG:4283")
    assert geometries is not None and len(geometries) == 2
    fields = dict(zip(metadata["fields"], columns, strict=True))
    assert list(fields["identifier"]) == [row.identifier for row in result.distribution.subareas]
    assert list(fields["scenario_reference"]) == ["synthetic scenario"] * 2
    assert list(fields["geometry_sha256"]) == [receipt.geometry.geometry_sha256 for _, receipt in result.subareas]
    for index, row in enumerate(result.distribution.subareas):
        assert fields["area_km2"][index] == row.area_km2
        assert fields["raw_depth_mm"][index] == row.raw_depth_mm
        assert fields["raw_volume_m3"][index] == row.raw_volume_m3
        if normalize:
            assert fields["normalized_depth_mm"][index] == row.normalized_depth_mm
            assert fields["normalized_volume_m3"][index] == row.normalized_volume_m3
        else:
            assert np.isnan(fields["normalized_depth_mm"][index])
            assert np.isnan(fields["normalized_volume_m3"][index])
    before = file_digest(path)
    with pytest.raises(FileExistsError):
        write_gtsmr_geopackage(result, path, event_reference="duplicate")
    assert file_digest(path) == before


def test_native_gtsmr_keeps_grid_centre_on_source_boundary(tmp_path: Path) -> None:
    """A notch places the 50 mm EPW centre on the eastern edge at 140.0075°E."""
    _, registry = install_fixture(tmp_path, tmp_path / "installed", crs="EPSG:4283")
    geometry = GeometryCatchment(
        "POLYGON ((140.0001 -30.0001,140.0099 -30.0001,140.0099 -30.0024,"
        "140.0075 -30.0024,140.0075 -30.0026,140.0099 -30.0026,"
        "140.0099 -30.0099,140.0001 -30.0099,140.0001 -30.0001))",
        "EPSG:4283",
    )
    request = AssessmentRequest(
        geometry, methods=(Method.GTSMR,), seasons=(Season(SeasonKind.ANNUAL),), durations_s=(86400,)
    )
    run = calculate_candidate(
        request, RegistrySet((registry,)), CandidateOptions(FactorRoute.NATIVE, "synthetic", "coastal")
    )
    assert run.gtsmr is not None
    epw, daf, taf = run.gtsmr.grid_means
    assert (epw.centre_count, daf.centre_count, taf.centre_count) == (4, 4, 4)
    assert (epw.mean, daf.mean, taf.mean) == (60, 0.8, 1.25)
    assert run.depths[0].preliminary_rounded_mm == 100
