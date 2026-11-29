"""Exercise the pinned provider with invented depth tables and native grids."""

# Rasterio lacks complete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import Literal

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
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
        (TAF_ID, "dimensionless", (1.0, 1.0, 1.5, 1.5)),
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
            origin = from_origin(139.999, -29.999, 0.005, 0.005)
        else:
            origin = from_origin(140, -30, 0.005, 0.005)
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


def test_qualified_rule_native_gtsmr_dispatch(tmp_path: Path) -> None:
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
        "POLYGON ((140.0001 -30.0001,140.0099 -30.0001,140.0099 -30.0099,140.0001 -30.0099,140.0001 -30.0001))",
        "EPSG:4283",
    )
    resolved = resolve_catchment(geometry)
    assert resolved.geometry is not None
    west, south, east, north = resolved.geometry.bounds
    season = Season(SeasonKind.ANNUAL)
    rule = ZoneRule(
        Method.GTSMR,
        season,
        "coastal",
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
    options = {(Method.GTSMR, season, "coastal"): CandidateOptions(FactorRoute.NATIVE, "invented")}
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
        resource_id(TableKind.COASTAL_ANNUAL),
        ANNUAL_EPW_ID,
        DAF_ID,
        TAF_ID,
    }
    ((_, candidate),) = run.candidates
    assert candidate.gtsmr is not None
    assert candidate.options.zone == "coastal"
    assert tuple(mean.centre_count for mean in candidate.gtsmr.grid_means) == (4, 4, 4)
    assert candidate.catchment == run.catchment
    refused = assess_with_rules(
        request, RegistrySet((numeric, zones)), (rule,), qualification_reference="invented", case_options=options
    )
    assert refused.result.cases[0].availability is Availability.MISSING
    assert refused.result.cases[0].calculation is CalculationStatus.BLOCKED
    assert refused.result.cases[0].depths == ()
