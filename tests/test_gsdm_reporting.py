"""Output projections of existing synthetic spatial calculations, not qualification."""

# GIS libraries have incomplete third-party annotations.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false

import csv
import hashlib
import io
import json
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest
import rasterio
from docx import Document
from pyogrio.raw import read
from pyproj import CRS
from shapely.geometry import MultiPolygon, Polygon, box

from pmp_toolkit.data.contract import file_digest
from pmp_toolkit.gis.catchments import resolve_geometry
from pmp_toolkit.gsdm_plotting import gsdm_grid_figure, gsdm_spatial_figure
from pmp_toolkit.gsdm_reporting import (
    gsdm_grid_report_data,
    gsdm_spatial_report_data,
    write_gsdm_geopackage,
    write_gsdm_geotiff,
)
from pmp_toolkit.methods.gsdm.dda import LoadedDda
from pmp_toolkit.methods.gsdm.engine import calculate_gsdm
from pmp_toolkit.methods.gsdm.grid import GridSpec, grid_rainfall
from pmp_toolkit.methods.gsdm.spatial import GsdmSpatialResult, SpatialScaling, aggregate_subareas, calculate_spatial
from pmp_toolkit.reporting import ReportData, render_docx
from tests.test_gsdm_spatial import PLACEMENT, TABLE, TEMPLATE, estimate_input, parent_box
from tests.test_gsdm_spatial import dda as dda


@pytest.fixture(scope="module")
def spatial(dda: LoadedDda) -> GsdmSpatialResult:
    # Reporting tests consume one immutable result without rerunning the method.
    parent = parent_box()
    return calculate_spatial(
        parent,
        TEMPLATE,
        PLACEMENT,
        calculate_gsdm(estimate_input(parent), dda),
        dda,
        TABLE,
        scaling=SpatialScaling(250.1234567890123, "synthetic adoption reference", 1.2, "synthetic scenario"),
    )


def test_ring_report_keeps_all_canonical_stages(spatial: GsdmSpatialResult) -> None:
    children = (
        ("left", resolve_geometry(box(-1500, -3_000_750, 0, -2_999_250), "EPSG:9473")),
        ("right", resolve_geometry(box(0, -3_000_750, 1500, -2_999_250), "EPSG:9473")),
    )
    subareas = aggregate_subareas(spatial, children)
    report = gsdm_spatial_report_data(spatial, event_reference="invented event", subareas=subareas)
    assert report.result is spatial
    assert report.subareas is subareas
    manifest = json.loads(report.manifest_json)
    assert manifest["event_kind"] == "scenario"
    assert manifest["review"] == "review_required"
    assert manifest["scaling"] == asdict(spatial.scaling)
    assert manifest["raw_depth_mm"] == spatial.raw_depth_mm
    assert manifest["gross_depth_mm"] == spatial.gross_depth_mm
    assert (
        manifest["input_estimate"]["depth"]["preliminary_rounded_mm"]
        == spatial.input_estimate.depth.preliminary_rounded_mm
    )
    assert manifest["spatial_area_estimate"]["depth"]["adjusted_mm"] == spatial.estimate.depth.adjusted_mm
    rows = list(csv.DictReader(io.StringIO(report.rings_csv)))
    for row, ring in zip(rows, spatial.rings, strict=True):
        assert row["ellipse_id"] == ring.ellipse_id
        assert float(row["area_km2"]) == ring.area_km2
        assert float(row["volume_mm_km2"]) == ring.volume_mm_km2
        assert float(row["depth_mm"]) == ring.depth_mm
    subarea_rows = list(csv.DictReader(io.StringIO(report.subareas_csv)))
    for row, canonical in zip(subarea_rows, subareas, strict=True):
        assert row["event_reference"] == "invented event"
        assert int(row["duration_s"]) == spatial.estimate.inputs.duration_s
        assert float(row["gross_depth_mm"]) == canonical.gross_depth_mm
        assert float(row["normalised_depth_mm"]) == canonical.normalised_depth_mm
        assert float(row["gross_volume_mm_km2"]) == canonical.gross_volume_mm_km2
        assert row["geometry_sha256"] == canonical.geometry_sha256
    reopened = Document(
        io.BytesIO(render_docx(ReportData("Synthetic", "{}", "", {}, ()), appendices=(report.appendix,)))
    )
    text = "\n".join(cell.text for table in reopened.tables for row in table.rows for cell in row.cells)
    assert "synthetic scenario" in text
    assert str(spatial.scaling.adopted_depth_mm) in text
    with pytest.raises(ValueError, match="area"):
        gsdm_spatial_report_data(spatial, event_reference="partial", subareas=subareas[:1])


def test_empty_rings_remain_missing_and_survive_gis_roundtrip(dda: LoadedDda, tmp_path: Path) -> None:
    west = box(-1400, -3_000_400, -1100, -2_999_600)
    east = box(1100, -3_000_400, 1400, -2_999_600)
    hole = box(1200, -3_000_100, 1300, -2_999_900)
    parent = resolve_geometry(MultiPolygon([west, Polygon(east.exterior.coords, [hole.exterior.coords])]), "EPSG:9473")
    result = calculate_spatial(parent, TEMPLATE, PLACEMENT, calculate_gsdm(estimate_input(parent), dda), dda, TABLE)
    report = gsdm_spatial_report_data(result, event_reference="empty rings")
    rows = list(csv.DictReader(io.StringIO(report.rings_csv)))
    assert rows[0]["depth_mm"] == rows[1]["depth_mm"] == ""
    assert rows[0]["volume_mm_km2"] == "0.0"
    assert json.loads(report.manifest_json)["rings"][0]["depth_mm"] is None
    path = write_gsdm_geopackage(result, tmp_path / "holes.gpkg", event_reference="empty rings")
    meta, _, geometries, columns = read(path, layer="gsdm_rings")
    fields = dict(zip(meta["fields"], columns, strict=True))
    assert geometries is not None
    assert list(geometries[:2]) == [None, None]
    assert np.isnan(fields["raw_depth_mm"][:2]).all()
    assert fields["raw_volume_mm_km2"][0] == 0
    figure = gsdm_spatial_figure(result, event_reference="empty rings")
    # The multipart outer ring retains both exterior components and its hole.
    codes = figure.axes[0].patches[0].get_path().codes
    assert codes is not None
    assert np.count_nonzero(np.asarray(codes) == 1) == 3


def test_grid_machine_outputs_preserve_arrays_and_nodata(spatial: GsdmSpatialResult) -> None:
    grid = grid_rainfall(spatial, GridSpec(-2000, -2_999_000, 1000, 1000, 4, 2))
    report = gsdm_grid_report_data(grid, spatial, event_reference="grid event")
    assert report.result is grid
    assert report.spatial_result is spatial
    manifest = json.loads(report.manifest_json)
    for name in (
        "full_area_km2",
        "covered_area_km2",
        "raw_volume_mm_km2",
        "gross_volume_mm_km2",
        "raw_depth_mm",
        "gross_depth_mm",
        "full_cell_gross_depth_mm",
    ):
        np.testing.assert_array_equal(np.array(manifest["arrays"][name], dtype=np.float64), getattr(grid, name))
    assert "caller" in manifest["association"].lower()
    rows = list(csv.DictReader(io.StringIO(report.cells_csv)))
    assert len(rows) == grid.spec.width * grid.spec.height
    assert rows[0]["row"] == "0" and rows[0]["column"] == "0"
    assert float(rows[0]["gross_depth_mm"]) == grid.gross_depth_mm[0, 0]
    assert not grid.gross_depth_mm.flags.writeable
    json.loads(report.manifest_json, parse_constant=lambda value: pytest.fail(f"Nonfinite JSON number: {value}"))


@pytest.mark.parametrize("y_resolution, height", [(1000, 3), (750, 4)])
def test_geotiff_exact_bands_mask_crs_and_no_overwrite(
    spatial: GsdmSpatialResult, tmp_path: Path, y_resolution: int, height: int
) -> None:
    spec = GridSpec(-2500, -2_998_500, 1000, y_resolution, 5, height)
    grid = grid_rainfall(spatial, spec)
    report = gsdm_grid_report_data(grid, spatial, event_reference="grid export")
    path = write_gsdm_geotiff(report, tmp_path / "rainfall.tif")
    with rasterio.open(path) as dataset:
        assert dataset.count == 7
        assert dataset.dtypes == ("float64",) * 7
        assert dataset.transform.to_gdal() == (-2500, 1000, 0, -2_998_500, 0, -y_resolution)
        assert tuple(dataset.bounds) == (-2500, -3_001_500, 2500, -2_998_500)
        assert CRS(dataset.crs) == CRS(grid.crs_wkt)
        for index, name in enumerate(dataset.descriptions, start=1):
            assert name is not None
            np.testing.assert_array_equal(dataset.read(index), getattr(grid, name))
        full, covered, raw, gross, raw_depth, gross_depth, equivalent = dataset.read()
        inside = covered > 0
        assert (covered <= full).all()
        for depth, area, volume in (
            (raw_depth, covered, raw),
            (gross_depth, covered, gross),
            (equivalent, full, gross),
        ):
            np.testing.assert_allclose(depth[inside] * area[inside], volume[inside], rtol=1e-12, atol=0)
            assert np.isnan(depth[~inside]).all()
            assert (volume[~inside] == 0).all()
        np.testing.assert_allclose(gross, raw * spatial.normalisation_factor * 1.2, rtol=1e-12, atol=0)
        assert dataset.tags()["report_manifest_sha256"] == hashlib.sha256(report.manifest_json.encode()).hexdigest()
        assert np.isnan(dataset.nodata)
        np.testing.assert_array_equal(dataset.read(6, masked=True).mask, grid.covered_area_km2 == 0)
        # Full area remains a meaningful, unmasked value outside the catchment.
        assert not np.any(dataset.read(1, masked=True).mask)
        assert dataset.tags()["event_reference"] == "grid export"
        assert json.loads(dataset.tags()["provenance_json"])["resources"]
    before = file_digest(path)
    with pytest.raises(FileExistsError):
        write_gsdm_geotiff(report, path)
    assert file_digest(path) == before


@pytest.mark.parametrize("output_crs", [None, "EPSG:4283"])
def test_geopackage_crs_changes_only_coordinates(
    spatial: GsdmSpatialResult, tmp_path: Path, output_crs: str | None
) -> None:
    path = write_gsdm_geopackage(spatial, tmp_path / "rings.gpkg", event_reference="gpkg", output_crs=output_crs)
    meta, _, geometries, columns = read(path, layer="gsdm_rings")
    assert CRS.from_user_input(meta["crs"]) == CRS.from_user_input(output_crs or spatial.output.crs_wkt)
    assert geometries is not None and len(geometries) == len(spatial.rings)
    fields = dict(zip(meta["fields"], columns, strict=True))
    for index, row in enumerate(spatial.rings):
        assert fields["area_km2"][index] == row.area_km2
        assert fields["raw_volume_mm_km2"][index] == row.volume_mm_km2
        assert fields["raw_depth_mm"][index] == row.depth_mm
        assert fields["physical_area_km2"][index] == spatial.physical_ring_areas_km2[index]
    parent_meta, _, parent_geometry, parent_columns = read(path, layer="gsdm_catchment")
    assert parent_geometry is not None and len(parent_geometry) == 1
    parent_fields = dict(zip(parent_meta["fields"], parent_columns, strict=True))
    assert parent_fields["gross_depth_mm"][0] == spatial.gross_depth_mm
    assert parent_fields["geometry_sha256"][0] == spatial.parent.geometry_sha256


def test_grid_receipt_mismatches_are_refused(spatial: GsdmSpatialResult) -> None:
    grid = grid_rainfall(spatial, GridSpec(-2500, -2_998_500, 1000, 1000, 5, 3))
    with pytest.raises(ValueError, match="duration"):
        gsdm_grid_report_data(replace(grid, duration_s=7200), spatial, event_reference="wrong")
    with pytest.raises(ValueError, match="scaling"):
        gsdm_grid_report_data(replace(grid, climate_factor=1), spatial, event_reference="wrong")
    invalid = grid.gross_depth_mm.copy()
    invalid[grid.covered_area_km2 == 0] = 0
    with pytest.raises(ValueError, match="NoData"):
        gsdm_grid_report_data(replace(grid, gross_depth_mm=invalid), spatial, event_reference="wrong")
    invalid = grid.gross_volume_mm_km2.copy()
    invalid[grid.covered_area_km2 > 0] *= 2
    with pytest.raises(ValueError, match="gross volume"):
        gsdm_grid_report_data(replace(grid, gross_volume_mm_km2=invalid), spatial, event_reference="wrong")


def test_grid_checks_depth_area_and_scaling_in_every_cell(spatial: GsdmSpatialResult, tmp_path: Path) -> None:
    grid = grid_rainfall(spatial, GridSpec(-2000, -2_999_000, 1000, 1000, 4, 2))
    report = gsdm_grid_report_data(grid, spatial, event_reference="control")
    path = tmp_path / "refused.tif"
    depth = grid.gross_depth_mm.copy()
    depth[0, 0] *= 2
    invalid = replace(grid, gross_depth_mm=depth)
    with pytest.raises(ValueError, match=r"cell \(0, 0\).*gross volume"):
        gsdm_grid_report_data(invalid, spatial, event_reference="bad cell")
    with pytest.raises(ValueError, match="gross volume"):
        write_gsdm_geotiff(replace(report, result=invalid), path)
    assert not path.exists()

    with pytest.raises(ValueError, match="raw volume"):
        replace(grid, raw_depth_mm=grid.raw_depth_mm * 2).validate(spatial)
    with pytest.raises(ValueError, match="full-cell gross volume"):
        replace(grid, full_cell_gross_depth_mm=grid.full_cell_gross_depth_mm * 2).validate(spatial)
    with pytest.raises(ValueError, match="covered area limit"):
        replace(grid, full_area_km2=grid.covered_area_km2 * 0.9).validate(spatial)

    # Keep total gross mass and both depth/area identities. Only the local scaling is wrong.
    gross = grid.gross_volume_mm_km2.copy()
    gross[0, 0] += 1
    gross[0, 1] -= 1
    assert gross.sum() == pytest.approx(grid.gross_volume_mm_km2.sum(), rel=1e-14)
    redistributed = replace(
        grid,
        gross_volume_mm_km2=gross,
        gross_depth_mm=gross / grid.covered_area_km2,
        full_cell_gross_depth_mm=gross / grid.full_area_km2,
    )
    with pytest.raises(ValueError, match="gross scaling"):
        redistributed.validate(spatial)


def test_geotiff_requires_matching_grid_manifest(spatial: GsdmSpatialResult, tmp_path: Path) -> None:
    spec = GridSpec(-2000, -2_999_000, 1000, 1000, 4, 2)
    grid = grid_rainfall(spatial, spec)
    report = gsdm_grid_report_data(grid, spatial, event_reference="control")
    other = grid_rainfall(spatial, replace(spec, west=-1900))
    path = tmp_path / "refused.tif"
    for stale in (
        replace(report, result=other),
        replace(report, event_reference="another event"),
        replace(report, manifest_json="{}"),
    ):
        with pytest.raises(ValueError, match="manifest"):
            write_gsdm_geotiff(stale, path)
        assert not path.exists()


def test_editable_maps_retain_selected_array_and_explicit_crs(spatial: GsdmSpatialResult) -> None:
    grid = grid_rainfall(spatial, GridSpec(-2500, -2_998_500, 1000, 1000, 5, 3))
    report = gsdm_grid_report_data(grid, spatial, event_reference="plot event")
    figure = gsdm_grid_figure(report, field="full_cell_gross_depth_mm")
    shown = figure.axes[0].images[0].get_array()
    assert shown is not None
    np.testing.assert_array_equal(np.ma.asarray(shown).filled(np.nan), grid.full_cell_gross_depth_mm)
    assert any("Output CRS" in text.get_text() for text in figure.axes[0].texts)
    figure.axes[0].set_title("Caller edited")
    svg = io.BytesIO()
    figure.savefig(svg, format="svg")
    assert b"Caller edited" in svg.getvalue()
    rings = gsdm_spatial_figure(spatial, event_reference="ring event")
    assert "raw physical ring" in rings.axes[0].get_title()
    assert "normalis" not in rings.axes[0].get_title().lower()
