"""Exact native EPSG:4283 sampling with the shared synthetic GSDM and GTSMR grids."""

import json
from hashlib import sha256
from math import log10
from pathlib import Path

import pytest
from pyproj import CRS
from shapely import from_wkt, to_wkb, to_wkt
from shapely.geometry import box

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import request_to_json
from pmp_toolkit.core.models import (
    AssessmentRequest,
    CalculationStatus,
    GeometryCatchment,
    ManualOverride,
    Method,
    ParameterValue,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.raster import RasterCoverageError
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.gis.applicability import ZoneRule
from pmp_toolkit.gis.catchments import resolve_catchment
from pmp_toolkit.workflow import CandidateOptions, FactorRoute, assess_with_rules, calculate_candidate
from scripts.synthetic_pack import DATASET, make_pack, stage_synthetic
from tests.native_fixtures import NOTCH_WKT, install_fixture, install_gsdm

ANNUAL = Season(SeasonKind.ANNUAL)
NATIVE = CandidateOptions(FactorRoute.NATIVE, "synthetic area")
HOLE = (
    "POLYGON ((140.0001 -30.0001,140.0099 -30.0001,140.0099 -30.0099,140.0001 -30.0099,140.0001 -30.0001),"
    "(140.0075 -30.0024,140.0075 -30.0026,140.008 -30.0026,140.008 -30.0024,140.0075 -30.0024))"
)


def _request(wkt: str, crs: str = "EPSG:4283") -> AssessmentRequest:
    return AssessmentRequest(
        GeometryCatchment(wkt, crs),
        methods=(Method.GSDM,),
        seasons=(ANNUAL,),
        durations_s=(3600,),
        overrides=(
            ManualOverride(ParameterValue("maximum_duration_s", 10800, "s", "control"), "synthetic", Method.GSDM),
            ManualOverride(ParameterValue("eaf", 1, "dimensionless", "control"), "synthetic", Method.GSDM),
        ),
    )


@pytest.fixture(scope="module")
def registries(tmp_path_factory: pytest.TempPathFactory) -> RegistrySet:
    work = tmp_path_factory.mktemp("native-gsdm")
    root = work / "installed"
    _, table = install_gsdm(work / "table", root)
    _, grids = install_fixture(work / "grids", root, profile="spatial", crs="EPSG:4283")
    return RegistrySet((table, grids))


@pytest.mark.parametrize(
    ("wkt", "count", "epw"),
    [
        pytest.param(NOTCH_WKT, 4, 60, id="edge"),
        pytest.param(NOTCH_WKT.replace("-30.0024", "-30.0025"), 4, 60, id="vertex"),
        pytest.param(NOTCH_WKT.replace("140.0075", "140.00750001"), 4, 60, id="just-inside"),
        pytest.param(NOTCH_WKT.replace("140.0075", "140.00749999"), 3, 190 / 3, id="just-outside"),
        pytest.param(HOLE, 4, 60, id="hole-edge"),
        pytest.param(HOLE.replace("140.0075", "140.0074"), 3, 190 / 3, id="hole-interior"),
    ],
)
def test_native_gsdm_centres(registries: RegistrySet, wkt: str, count: int, epw: float) -> None:
    request = _request(wkt)
    result = calculate_candidate(request, registries, NATIVE)
    assert result.calculation is CalculationStatus.COMPUTED
    sample = result.gsdm[0].inputs.moisture.native_mean
    assert sample is not None
    assert sample.geometry_wkb_sha256 == sha256(to_wkb(from_wkt(wkt), byte_order=1, output_dimension=2)).hexdigest()
    assert (sample.centre_count, sample.mean) == (count, epw)
    assert result.catchment.area_method == "equal_area_9473_segmentized_v1"
    area = result.catchment.area_km2
    assert area == resolve_catchment(request.catchment).area_km2
    # The synthetic one-hour depth is affine in log-area above 1 km².
    assert area > 1
    expected = 240 - 40 * log10(area)
    depth = result.depths[0]
    assert depth.raw_depths[0].depth_mm == pytest.approx(expected, rel=1e-12)
    assert depth.adjusted_mm == pytest.approx(expected * epw / 104.5, rel=1e-12)
    assert depth.preliminary_rounded_mm == (140 if count == 4 else 150)
    assert depth.adopted_mm is None


def test_esri_gda94_xy_keeps_original_centres(registries: RegistrySet) -> None:
    crs = CRS.from_epsg(4283).to_wkt(version="WKT1_ESRI")
    result = calculate_candidate(_request(NOTCH_WKT, crs), registries, NATIVE)
    sample = result.gsdm[0].inputs.moisture.native_mean
    assert sample is not None
    original = to_wkb(from_wkt(NOTCH_WKT), byte_order=1, output_dimension=2)
    assert sample.geometry_wkb_sha256 == sha256(original).hexdigest()
    assert (sample.centre_count, sample.mean, result.depths[0].preliminary_rounded_mm) == (4, 60, 140)


def test_projected_gsdm_preserves_the_working_area(registries: RegistrySet) -> None:
    # Keep all four grid centres away from the boundary for a non-native input.
    resolved = resolve_catchment(GeometryCatchment(NOTCH_WKT.replace("140.0075", "140.008"), "EPSG:4283"))
    assert resolved.geometry is not None
    projected = _request(to_wkt(resolved.geometry, rounding_precision=-1), "EPSG:9473")
    result = calculate_candidate(projected, registries, NATIVE)
    assert result.catchment.area_km2 == pytest.approx(resolved.area_km2, rel=1e-12)
    sample = result.gsdm[0].inputs.moisture.native_mean
    assert sample is not None
    assert sample.crs == "EPSG:4283"
    assert (sample.centre_count, sample.mean) == (4, 60)


def test_nodata_at_boundary_blocks_only_when_selected(tmp_path: Path) -> None:
    root = tmp_path / "installed"
    _, table = install_gsdm(tmp_path / "table", root)
    _, grids = install_fixture(tmp_path / "grids", root, profile="spatial", crs="EPSG:4283", missing_epw=True)
    registries = RegistrySet((table, grids))
    with pytest.raises(RasterCoverageError) as error:
        calculate_candidate(_request(NOTCH_WKT), registries, NATIVE)
    assert (error.value.centre_count, error.value.nodata_count) == (4, 1)
    outside = calculate_candidate(_request(HOLE.replace("140.0075", "140.0074")), registries, NATIVE)
    assert outside.depths[0].preliminary_rounded_mm == 150


def test_native_gsdm_rule_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "installed"
    table_index, table = install_gsdm(tmp_path / "table", root)
    grid_index, grids = install_fixture(tmp_path / "grids", root, profile="spatial", crs="EPSG:4283")
    stage_synthetic(tmp_path / "zones", "0.1.0-synthetic.1")
    index, archive = make_pack(tmp_path / "zones", tmp_path)
    trust = TrustedIndex(index, file_digest(index)["sha256"])
    install_pack(trust, archive, root)
    zones = Registry(root, trust, allow_synthetic=True)
    request = _request(NOTCH_WKT)
    resolved = resolve_catchment(request.catchment)
    assert resolved.geometry is not None
    w, s, e, n = resolved.geometry.bounds
    region = box(w - 100, s - 100, e + 100, n + 100)
    rule = ZoneRule(Method.GSDM, ANNUAL, "synthetic", region, region, (3600,), 0, 1000, 0, zones.reference(DATASET))
    assessed = assess_with_rules(
        request,
        RegistrySet((table, grids, zones)),
        (rule,),
        qualification_reference="synthetic",
        case_options={(Method.GSDM, ANNUAL, rule.zone_id): NATIVE},
    )
    assert assessed.result.cases[0].depths[0].preliminary_rounded_mm == 140
    candidate = assessed.candidates[0][1]
    sample = candidate.gsdm[0].inputs.moisture.native_mean
    assert sample is not None and sample.centre_count == 4
    path = tmp_path / "request.json"
    path.write_text(request_to_json(request), encoding="utf-8")
    args = [
        str(path),
        "--data-root",
        str(root),
        "--allow-synthetic",
        "--route",
        "native",
        "--area-evidence",
        "synthetic area",
        "--index",
        str(table_index.path),
        table_index.sha256,
        "--index",
        str(grid_index.path),
        grid_index.sha256,
    ]
    assert main(["calculate", *args]) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["depths"][0]["preliminary_rounded_mm"] == 140
    assert (
        record["run"]["gsdm"][0]["inputs"]["moisture"]["native_mean"]["geometry_wkb_sha256"]
        == sample.geometry_wkb_sha256
    )
    assert main(["batch", *args]) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["candidate"] == record
