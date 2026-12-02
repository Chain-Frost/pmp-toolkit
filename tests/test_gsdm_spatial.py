"""Synthetic spatial arithmetic and overlay cases, not BoM template geometry."""

from dataclasses import replace
from math import fsum
from pathlib import Path

import numpy as np
import pytest
from pyproj import CRS, Transformer
from shapely import union_all
from shapely.geometry import MultiPolygon, Point, Polygon, box

from pmp_toolkit.core.models import RawDepth
from pmp_toolkit.data.contract import TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.gis.catchments import (
    AREA_CRS,
    ResolvedCatchment,
    reproject_polygon,
    resolve_geometry,
    validate_polygon_partition,
)
from pmp_toolkit.methods.gsdm.dda import GsdmError, LoadedDda, load_dda
from pmp_toolkit.methods.gsdm.engine import Elevation, GsdmInput, Moisture, calculate_gsdm
from pmp_toolkit.methods.gsdm.grid import GridSpec, grid_rainfall
from pmp_toolkit.methods.gsdm.spatial import (
    EllipseParameters,
    Placement,
    RingInput,
    SpatialScaling,
    SpatialTemplate,
    Table2Depths,
    Table2Row,
    TemplateEllipse,
    aggregate_subareas,
    calculate_spatial,
    derive_ring_depths,
    fit_template,
)
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
from scripts.synthetic_pack import make_pack, stage_synthetic_gsdm

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false

PLACEMENT = Placement(0, -3_000_000, 0, "synthetic anchor")
TEMPLATE = SpatialTemplate(
    (
        TemplateEllipse("inner", box(-500, -500, 500, 500), 1),
        TemplateEllipse("middle", box(-1000, -1000, 1000, 1000), 4),
        TemplateEllipse("outer", box(-2000, -2000, 2000, 2000), 16),
    ),
    "invented square contours, not the GSDM figure",
)
TABLE = Table2Depths(
    3600,
    (Table2Row("inner", (RawDepth("combined", 300),)),),
    "invented full-contour depth",
)


def parent_box() -> ResolvedCatchment:
    return resolve_geometry(box(-1500, -3_000_750, 1500, -2_999_250), "EPSG:9473")


@pytest.fixture(scope="module")
def dda(tmp_path_factory: pytest.TempPathFactory) -> LoadedDda:
    # The decoded table and resource reference are immutable.
    tmp_path = tmp_path_factory.mktemp("gsdm-dda")
    staged = tmp_path / "staged"
    stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    return load_dda(Registry(root, trusted, allow_synthetic=True))


def estimate_input(parent: ResolvedCatchment) -> GsdmInput:
    return GsdmInput(
        parent.area_km2,
        3600,
        21600,
        "synthetic area",
        "synthetic duration",
        Moisture(0.8, "synthetic MAF"),
        Elevation(1, "synthetic EAF"),
    )


def test_ring_arithmetic_and_empty_intervals() -> None:
    rings = derive_ring_depths(
        (
            RingInput("empty inner", 0, None, "empty"),
            RingInput("a", 1, 100, "table2"),
            RingInput("empty middle", 0, None, "empty"),
            RingInput("b", 3, 70, "dda"),
        ),
        maf=0.8,
        eaf=0.5,
    )
    assert rings[0].depth_mm is None
    assert rings[1].volume_mm_km2 == pytest.approx(40)
    assert rings[2].depth_mm is None
    assert rings[2].enclosed_volume_mm_km2 == pytest.approx(40)
    assert rings[3].enclosed_volume_mm_km2 == pytest.approx(112)
    assert rings[3].depth_mm == pytest.approx(24)


def test_negative_volume_and_degenerate_refusals() -> None:
    with pytest.raises(GsdmError, match="incremental volume"):
        derive_ring_depths((RingInput("a", 1, 100, "dda"), RingInput("b", 1, 10, "dda")), maf=1, eaf=1)
    with pytest.raises(GsdmError, match="no positive area"):
        derive_ring_depths((RingInput("a", 0, None, "empty"),), maf=1, eaf=1)
    with pytest.raises(GsdmError, match="empty rings"):
        derive_ring_depths((RingInput("a", 0, 100, "dda"),), maf=1, eaf=1)
    with pytest.raises(GsdmError, match="nested"):
        SpatialTemplate((TEMPLATE.ellipses[1], TEMPLATE.ellipses[0]), "wrong order")


def test_smallest_enclosing_at_explicit_placement() -> None:
    parent = parent_box()
    fit = fit_template(parent, TEMPLATE, PLACEMENT)
    assert fit.outer_index == 2
    assert [row.enclosed_area_km2 for row in fit.ellipses] == pytest.approx([1, 3, 4.5])
    assert [row.completely_filled for row in fit.ellipses] == [True, False, False]
    assert fit_template(parent, TEMPLATE, Placement(10000, PLACEMENT.y, 0, "offset")).outer_index is None
    offset = SpatialTemplate(
        (TemplateEllipse("a", box(-250, -250, 250, 250)), TemplateEllipse("b", box(-300, -1000, 700, 1000))),
        "synthetic offset centres",
    )
    placed = fit_template(parent, offset, Placement(0, PLACEMENT.y, 90, "clockwise"))
    assert placed.ellipses[1].polygon.centroid.y == pytest.approx(PLACEMENT.y - 200)


def test_bound_dda_table_selection_and_volume(dda: LoadedDda) -> None:
    parent = parent_box()
    estimate = calculate_gsdm(estimate_input(parent), dda)
    raw = calculate_spatial(parent, TEMPLATE, PLACEMENT, estimate, dda, TABLE)
    assert [row.source for row in raw.rings] == ["table2", "dda", "dda"]
    assert [row.area_km2 for row in raw.rings] == pytest.approx([1, 2, 1.5])
    assert raw.rings[0].adjusted_mean_mm == pytest.approx(240)
    assert raw.raw_depth_mm == pytest.approx(estimate.depth.adjusted_mm)
    assert raw.normalisation_factor == 1
    assert raw.resources == (dda.reference,)
    assert raw.gross_volume_mm_km2 == raw.raw_volume_mm_km2

    scaled = calculate_spatial(
        parent,
        TEMPLATE,
        PLACEMENT,
        estimate,
        dda,
        TABLE,
        scaling=SpatialScaling(250, "explicit adoption", 1.2, "duration scenario"),
    )
    assert scaled.rings == raw.rings
    assert scaled.raw_volume_mm_km2 == raw.raw_volume_mm_km2
    assert scaled.gross_depth_mm == pytest.approx(300)
    children = (
        ("left", resolve_geometry(box(-1500, -3_000_750, 0, -2_999_250), "EPSG:9473")),
        ("right", resolve_geometry(box(0, -3_000_750, 1500, -2_999_250), "EPSG:9473")),
    )
    depths = aggregate_subareas(scaled, children)
    assert [item.raw_depth_mm for item in depths] == pytest.approx([raw.raw_depth_mm] * 2)
    assert [item.gross_depth_mm for item in depths] == pytest.approx([300, 300])
    assert sum(item.gross_volume_mm_km2 for item in depths) == pytest.approx(scaled.gross_volume_mm_km2)
    with pytest.raises(ValueError, match="does not cover"):
        aggregate_subareas(scaled, children[:1])
    with pytest.raises(ValueError, match="overlap"):
        aggregate_subareas(scaled, (children[0], ("duplicate area", children[0][1])))


def test_holes_and_multipart_empty_ring(dda: LoadedDda) -> None:
    west = box(-1400, -3_000_400, -1100, -2_999_600)
    east = box(1100, -3_000_400, 1400, -2_999_600)
    hole = box(1200, -3_000_100, 1300, -2_999_900)
    east_with_hole = Polygon(east.exterior.coords, [hole.exterior.coords])
    parent = resolve_geometry(MultiPolygon([west, east_with_hole]), "EPSG:9473")
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(parent, TEMPLATE, PLACEMENT, estimate, dda, TABLE)
    assert [row.source for row in result.rings] == ["empty", "empty", "dda"]
    assert result.rings[0].depth_mm is None
    assert result.output.rings[:2] == (None, None)
    assert result.output.rings[2] is not None
    assert result.rings[2].area_km2 == pytest.approx(0.46)
    parts = aggregate_subareas(
        result,
        (("west", resolve_geometry(west, "EPSG:9473")), ("east", resolve_geometry(east_with_hole, "EPSG:9473"))),
    )
    assert [part.raw_depth_mm for part in parts] == pytest.approx([result.raw_depth_mm] * 2)


def test_missing_table_and_invalid_scaling(dda: LoadedDda) -> None:
    parent = parent_box()
    estimate = calculate_gsdm(estimate_input(parent), dda)
    with pytest.raises(GsdmError, match="missing Table 2"):
        calculate_spatial(parent, TEMPLATE, PLACEMENT, estimate, dda, Table2Depths(3600, (), "empty"))
    with pytest.raises(GsdmError, match="no supplied ellipse"):
        calculate_spatial(parent, TEMPLATE, Placement(10000, PLACEMENT.y, 0, "offset"), estimate, dda, TABLE)
    with pytest.raises(GsdmError, match="requires evidence"):
        SpatialScaling(100)
    with pytest.raises(GsdmError, match="scenario evidence"):
        SpatialScaling(climate_factor=1.1)


def test_full_outer_contour_retains_table2_residual(dda: LoadedDda) -> None:
    parent = resolve_geometry(box(-500, -3_000_500, 500, -2_999_500), "EPSG:9473")
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(parent, TEMPLATE, PLACEMENT, estimate, dda, TABLE)
    assert result.fit.outer_index == 0
    assert len(result.rings) == 1
    assert result.raw_depth_mm == pytest.approx(240)
    assert result.raw_minus_adjusted_mm == pytest.approx(48)
    assert result.gross_depth_mm == result.raw_depth_mm


def test_nonuniform_partition_exact_cell_volumes(dda: LoadedDda) -> None:
    parent = parent_box()
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(parent, TEMPLATE, PLACEMENT, estimate, dda, TABLE)
    centre = resolve_geometry(box(-500, -3_000_500, 500, -2_999_500), "EPSG:9473")
    assert parent.geometry is not None
    assert centre.geometry is not None
    remainder = resolve_geometry(parent.geometry.difference(centre.geometry), "EPSG:9473")
    inner, outer = aggregate_subareas(result, (("centre", centre), ("remainder", remainder)))
    assert inner.raw_volume_mm_km2 == pytest.approx(240)
    assert inner.area_km2 == pytest.approx(1)
    assert outer.area_km2 == pytest.approx(3.5)
    assert outer.raw_volume_mm_km2 == pytest.approx(result.raw_volume_mm_km2 - 240)
    assert outer.raw_depth_mm < inner.raw_depth_mm


@pytest.mark.parametrize("index", [0, 1, 2, 3])
@pytest.mark.parametrize("bad", [False, True, float("nan"), float("inf"), 10**400])
def test_shared_receipt_rejects_invalid_numeric_fields(index: int, bad: float) -> None:
    values = [1.0, 100.0, 1.0, 1.0]
    values[index] = bad
    with pytest.raises(ValueError, match="finite"):
        SubareaGrossDepth("cell", "synthetic geometry", values[0], values[1], values[2], values[3])


@pytest.mark.parametrize("epsg", [28355, 7855])
def test_projected_input_defaults_to_native_placement_and_output(dda: LoadedDda, epsg: int) -> None:
    crs = f"EPSG:{epsg}"
    x, y = 500_000, 5_800_000
    parent = resolve_geometry(box(x - 1500, y - 750, x + 1500, y + 750), crs)
    estimate = calculate_gsdm(estimate_input(parent), dda)
    placement = Placement(x, y, 0, "native MGA grid")
    result = calculate_spatial(parent, TEMPLATE, placement, estimate, dda, TABLE)
    assert CRS.from_wkt(result.fit.placement_crs_wkt).to_epsg() == epsg
    assert CRS.from_wkt(result.fit.frame_crs_wkt).to_epsg() == epsg
    assert CRS.from_wkt(result.fit.area_crs_wkt).to_epsg() == epsg
    assert result.fit.catchment_polygon.equals(box(x - 1500, y - 750, x + 1500, y + 750))
    assert result.area_km2 == 4.5
    assert result.input_estimate == estimate
    assert result.estimate.inputs.area_km2 == 4.5
    assert result.fit.orientation_reference == "grid"
    assert CRS.from_wkt(result.output.crs_wkt).to_epsg() == epsg
    assert result.fit.outer_index == 2
    assert [ring.source for ring in result.rings] == ["table2", "dda", "dda"]
    assert result.fit.ellipses[0].polygon.area / 1e6 == pytest.approx(1, rel=1e-9)
    assert result.output.contours[0].equals(box(x - 500, y - 500, x + 500, y + 500))
    assert all(ring is not None and ring.is_valid for ring in result.output.rings)
    assert result.raw_depth_mm == pytest.approx(result.estimate.depth.adjusted_mm)

    alternate = calculate_spatial(parent, TEMPLATE, placement, estimate, dda, TABLE, output_crs="EPSG:4283")
    assert CRS.from_wkt(alternate.output.crs_wkt).to_epsg() == 4283
    assert alternate.rings == result.rings
    assert alternate.gross_volume_mm_km2 == result.gross_volume_mm_km2
    assert alternate.fit == result.fit
    assert alternate.output.rings[0] is not None
    lon, lat = Transformer.from_crs(crs, "EPSG:4283", always_xy=True).transform(x, y)
    assert alternate.output.contours[0].centroid.x == pytest.approx(lon, abs=1e-6)
    assert alternate.output.contours[0].centroid.y == pytest.approx(lat, abs=1e-6)


@pytest.mark.parametrize("epsg", [4283, 7844])
def test_geographic_anchor_uses_local_metric_frame(dda: LoadedDda, epsg: int) -> None:
    crs = f"EPSG:{epsg}"
    parent = resolve_geometry(box(144.98, -38.007, 145.02, -37.993), crs)
    estimate = calculate_gsdm(estimate_input(parent), dda)
    placement = Placement(145, -38, 0, "geographic origin")
    result = calculate_spatial(parent, TEMPLATE, placement, estimate, dda, TABLE)
    frame = CRS.from_wkt(result.fit.frame_crs_wkt)
    assert frame.is_projected
    assert frame.axis_info[0].unit_conversion_factor == 1
    assert frame.geodetic_crs == CRS.from_epsg(epsg)
    assert CRS.from_wkt(result.fit.area_crs_wkt) == frame
    assert result.estimate.inputs.area_km2 == result.area_km2
    assert result.fit.orientation_reference == "true_north_at_anchor"
    assert CRS.from_wkt(result.fit.placement_crs_wkt).to_epsg() == epsg
    assert CRS.from_wkt(result.output.crs_wkt).to_epsg() == epsg
    assert result.fit.ellipses[0].frame_polygon.equals(TEMPLATE.ellipses[0].polygon)
    assert result.fit.ellipses[0].polygon.area == pytest.approx(1_000_000, rel=1e-5)
    assert result.fit.outer_index == 2
    assert result.raw_depth_mm == pytest.approx(result.estimate.depth.adjusted_mm)
    assert result.output.contours[0].centroid.x == pytest.approx(145, abs=1e-6)
    assert result.output.contours[0].centroid.y == pytest.approx(-38, abs=1e-6)


def test_output_bands_clip_nested_contours_across_a_shared_parent_edge(dda: LoadedDda) -> None:
    parent_polygon = box(-1750, -3_002_300, 1800, -2_996_800)
    parent = resolve_geometry(parent_polygon, "EPSG:9473")
    template = SpatialTemplate(
        tuple(
            TemplateEllipse(name, Point(0, index * 110 - 100).buffer(radius, quad_segs=4))
            for index, (name, radius) in enumerate((("inner", 900), ("middle", 2250), ("outer", 3900)))
        ),
        "invented offset contours",
    )
    placement = Placement(0, -3_000_000, 13, "invented rotation")
    estimate = calculate_gsdm(estimate_input(parent), dda)
    canonical = calculate_spatial(parent, template, placement, estimate, dda, TABLE)
    geographic = calculate_spatial(parent, template, placement, estimate, dda, TABLE, output_crs="EPSG:4283")
    assert geographic.rings == canonical.rings
    assert CRS.from_wkt(geographic.output.crs_wkt).to_epsg() == 4283
    footprint = reproject_polygon(parent_polygon, AREA_CRS, "EPSG:4283", densify=True)
    bands = tuple(ring for ring in geographic.output.rings if ring is not None)
    assert len(bands) == 3 and all(ring.is_valid for ring in bands)
    assert union_all(bands).symmetric_difference(footprint).area <= 1e-12 * footprint.area
    assert sum(ring.area for ring in bands) == pytest.approx(footprint.area, rel=1e-12, abs=0)


def test_explicit_placement_crs_is_independent_of_output(dda: LoadedDda) -> None:
    parent = resolve_geometry(box(144.98, -38.007, 145.02, -37.993), "EPSG:7844")
    estimate = calculate_gsdm(estimate_input(parent), dda)
    x, y = Transformer.from_crs("EPSG:7844", "EPSG:7855", always_xy=True).transform(145, -38)
    placement = Placement(x, y, 90, "explicit projected anchor", crs="EPSG:7855")
    result = calculate_spatial(parent, TEMPLATE, placement, estimate, dda, TABLE, output_crs="EPSG:28355")
    assert CRS.from_wkt(result.fit.placement_crs_wkt).to_epsg() == 7855
    assert CRS.from_wkt(result.fit.area_crs_wkt).to_epsg() == 7855
    assert result.estimate.inputs.area_km2 == result.area_km2
    assert result.fit.orientation_reference == "grid"
    assert CRS.from_wkt(result.output.crs_wkt).to_epsg() == 28355
    assert result.fit.outer_index == 2
    assert result.raw_depth_mm == pytest.approx(result.estimate.depth.adjusted_mm)
    with pytest.raises(ValueError, match="unsupported input datum"):
        calculate_spatial(parent, TEMPLATE, placement, estimate, dda, TABLE, output_crs="EPSG:4202")
    with pytest.raises(ValueError, match="longitude/latitude"):
        fit_template(parent, TEMPLATE, replace(placement, x=500_000, y=5_800_000, crs="EPSG:7844"))


def test_clipped_grid_closure(dda: LoadedDda) -> None:
    parent = parent_box()
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(
        parent, TEMPLATE, PLACEMENT, estimate, dda, TABLE, scaling=SpatialScaling(250, "target", 1.2, "scenario")
    )
    spec = GridSpec(-2000, -2_999_000, 1000, 1000, 4, 3)
    grid = grid_rainfall(result, spec)
    assert CRS.from_wkt(grid.crs_wkt).to_epsg() == 9473
    assert grid.duration_s == 3600
    assert grid.covered_area_km2.sum() == pytest.approx(4.5)
    assert grid.gross_volume_mm_km2.sum() == pytest.approx(1350)
    assert grid.raw_volume_mm_km2.sum() == pytest.approx(result.raw_volume_mm_km2)
    assert np.allclose(grid.covered_area_km2[0], [0.375, 0.75, 0.75, 0.375])
    assert np.all(grid.covered_area_km2[2] == 0)
    assert np.isnan(grid.gross_depth_mm[2]).all()
    assert np.nansum(grid.full_cell_gross_depth_mm * grid.full_area_km2) == pytest.approx(1350)
    assert np.nansum(grid.gross_depth_mm * grid.covered_area_km2) == pytest.approx(1350)
    assert not grid.gross_depth_mm.flags.writeable
    with pytest.raises(GsdmError, match="grid coverage"):
        grid_rainfall(result, GridSpec(-500, -2_999_500, 1000, 1000, 1, 1))


def test_geographic_grid_with_explicit_output_crs(dda: LoadedDda) -> None:
    parent = resolve_geometry(box(144.98, -38.007, 145.02, -37.993), "EPSG:7844")
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(
        parent, TEMPLATE, Placement(145, -38, 0, "geographic anchor"), estimate, dda, TABLE, output_crs="EPSG:7855"
    )
    grid = grid_rainfall(result, GridSpec(144.97, -37.98, 0.01, 0.01, 6, 4, crs="EPSG:7844"))
    assert CRS.from_wkt(grid.crs_wkt).to_epsg() == 7844
    assert grid.covered_area_km2.sum() == pytest.approx(result.area_km2)
    assert grid.gross_volume_mm_km2.sum() == pytest.approx(result.gross_volume_mm_km2)
    assert np.nanmax(grid.full_area_km2) != np.nanmin(grid.full_area_km2)


@pytest.mark.parametrize("resolution", [0, -1, True, float("inf"), float("nan")])
def test_invalid_grid_resolution(resolution: float) -> None:
    with pytest.raises(GsdmError):
        GridSpec(0, 0, resolution, 1, 1, 1)


def test_grid_budget() -> None:
    with pytest.raises(GsdmError, match="cell budget"):
        GridSpec(0, 0, 1, 1, 1001, 1001)


def test_finite_volume_cannot_hide_infinite_catchment_depth(dda: LoadedDda) -> None:
    parent = resolve_geometry(box(-5, -3_000_005, 5, -2_999_995), "EPSG:9473")
    estimate = calculate_gsdm(estimate_input(parent), dda)
    extreme = SpatialScaling(climate_factor=1e307, climate_evidence="synthetic overflow test")
    with pytest.raises(GsdmError, match="gross depth"):
        calculate_spatial(parent, TEMPLATE, PLACEMENT, estimate, dda, TABLE, scaling=extreme)
    baseline = calculate_spatial(parent, TEMPLATE, PLACEMENT, estimate, dda, TABLE)
    # A caller-created receipt must not allow grid calculations to emit inf.
    invalid = replace(baseline, scaling=extreme)
    with pytest.raises(GsdmError, match="gross grid depth"):
        grid_rainfall(invalid, GridSpec(-5, -2_999_995, 10, 10, 1, 1))


def test_finite_catchment_depth_cannot_hide_infinite_ring_depth(dda: LoadedDda) -> None:
    parent = resolve_geometry(box(-20, -3_000_020, 20, -2_999_980), "EPSG:9473")
    template = SpatialTemplate(
        (
            TemplateEllipse("inner", box(-5, -5, 5, 5)),
            TemplateEllipse("outer", box(-50, -50, 50, 50)),
        ),
        "synthetic small contours",
    )
    estimate = calculate_gsdm(estimate_input(parent), dda)
    extreme = SpatialScaling(climate_factor=8e305, climate_evidence="synthetic overflow test")
    with pytest.raises(GsdmError, match="gross ring depth"):
        calculate_spatial(parent, template, PLACEMENT, estimate, dda, TABLE, scaling=extreme)


def test_parametric_calibration_and_prescribed_areas(dda: LoadedDda) -> None:
    # Deliberately biased traced sizes, independently displaced/rotated centres.
    params = EllipseParameters(0, 0, 620, 480, 30)
    inner = TemplateEllipse.from_parameters("inner", params, 0.8)
    outer = TemplateEllipse.from_parameters("outer", EllipseParameters(0, 100, 2100, 1800, 20), 10)
    assert inner.parameters == params
    assert inner.polygon.area / 1e6 == pytest.approx(0.8, rel=1e-12)
    a, b = params.axes(0.8)
    assert a / b == pytest.approx(620 / 480)
    assert a * b * np.pi / 1e6 == pytest.approx(0.8)
    template = SpatialTemplate((inner, outer), "synthetic fitted ellipses")
    parent = parent_box()
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(parent, template, PLACEMENT, estimate, dda, TABLE)
    assert result.rings[0].area_km2 == 0.8
    assert result.rings[0].enclosed_area_km2 == 0.8
    assert result.rings[1].area_km2 == pytest.approx(3.7)
    assert result.rings[0].source == "table2"
    assert result.rings[1].source == "dda"
    assert estimate.depth.adjusted_mm is not None
    assert result.raw_volume_mm_km2 == pytest.approx(estimate.depth.adjusted_mm * parent.area_km2)
    grid = grid_rainfall(result, GridSpec(-2000, -2_999_000, 1000, 1000, 4, 3))
    assert grid.raw_volume_mm_km2.sum() == pytest.approx(result.raw_volume_mm_km2)


def test_uncalibrated_trace_is_diagnostic_only(dda: LoadedDda) -> None:
    inner = TemplateEllipse("inner", box(-500, -500, 500, 500), 0.97)
    template = SpatialTemplate((inner, *TEMPLATE.ellipses[1:]), "invented uncalibrated trace")
    parent = parent_box()
    fit = fit_template(parent, template, PLACEMENT)
    assert fit.ellipses[0].polygon.area / 1e6 == pytest.approx(1)
    estimate = calculate_gsdm(estimate_input(parent), dda)
    with pytest.raises(GsdmError, match="uncalibrated nominal ellipse area"):
        calculate_spatial(parent, template, PLACEMENT, estimate, dda, TABLE)


def test_native_projected_grid_and_subarea_use_same_area_convention(dda: LoadedDda) -> None:
    crs = "EPSG:7855"
    x, y = 500_000, 5_800_000
    parent = resolve_geometry(box(x - 1500, y - 750, x + 1500, y + 750), crs)
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(parent, TEMPLATE, Placement(x, y, 0, "native MGA grid"), estimate, dda, TABLE)
    children = (
        ("left", resolve_geometry(box(x - 1500, y - 750, x, y + 750), crs)),
        ("right", resolve_geometry(box(x, y - 750, x + 1500, y + 750), crs)),
    )
    depths = aggregate_subareas(result, children)
    assert [item.area_km2 for item in depths] == pytest.approx([2.25, 2.25])
    grid = grid_rainfall(result, GridSpec(x - 1500, y + 750, 1500, 1500, 2, 1))
    assert grid.covered_area_km2.sum() == pytest.approx(4.5)
    assert grid.raw_volume_mm_km2.sum() == pytest.approx(sum(item.raw_volume_mm_km2 for item in depths))
    assert grid.gross_volume_mm_km2.sum() == pytest.approx(result.gross_volume_mm_km2)


@pytest.mark.parametrize("epsg", [4283, 7844])
@pytest.mark.parametrize("use_mga", [False, True], ids=["local-laea", "mga"])
def test_geographic_partition_preserves_shared_subdivided_boundaries(dda: LoadedDda, epsg: int, use_mga: bool) -> None:
    crs = f"EPSG:{epsg}"
    source = box(144.98, -38.007, 145.02, -37.993)
    junction = 145.003
    # The cut and extra source vertices do not coincide with the parent's
    # 0.01-degree segmentization. Only one child subdivides the shared edge.
    left = Polygon(
        [
            (144.98, -38.007),
            (144.991, -38.007),
            (junction, -38.007),
            (junction, -38.0009),
            (junction, -37.993),
            (144.988, -37.993),
            (144.98, -37.993),
        ]
    )
    right = Polygon(
        list(
            reversed(
                [
                    (junction, -38.007),
                    (145.02, -38.007),
                    (145.02, -37.9979),
                    (145.02, -37.993),
                    (junction, -37.993),
                ]
            )
        )
    )
    validate_polygon_partition(source, (("left", left), ("right", right)))
    parent = resolve_geometry(source, crs)
    children = (("left", resolve_geometry(left, crs)), ("right", resolve_geometry(right, crs)))
    placement = Placement(145, -38, 0, "synthetic geographic anchor")
    x, y = 0.0, 0.0
    if use_mga:
        placement_crs = f"EPSG:{28355 if epsg == 4283 else 7855}"
        x, y = Transformer.from_crs(crs, placement_crs, always_xy=True).transform(145, -38)
        placement = Placement(x, y, 0, "synthetic projected anchor", crs=placement_crs)
    estimate = calculate_gsdm(estimate_input(parent), dda)
    scaling = SpatialScaling(250, "explicit synthetic normalization", 1.23, "explicit synthetic scenario")
    result = calculate_spatial(parent, TEMPLATE, placement, estimate, dda, TABLE, scaling=scaling)
    canonical_parent = result.fit.catchment_polygon.wkb
    canonical_rings = tuple(ring.wkb for ring in result.ring_geometries)

    depths = aggregate_subareas(result, children)

    assert tuple(row.identifier for row in depths) == ("left", "right")
    assert tuple(row.geometry_sha256 for row in depths) == tuple(child.geometry_sha256 for _, child in children)
    assert fsum(row.area_km2 for row in depths) == pytest.approx(result.area_km2, rel=1e-9, abs=1e-12)
    assert fsum(row.raw_volume_mm_km2 for row in depths) == pytest.approx(result.raw_volume_mm_km2, rel=1e-9)
    assert fsum(row.normalised_volume_mm_km2 for row in depths) == pytest.approx(
        result.normalised_volume_mm_km2, rel=1e-9
    )
    assert fsum(row.gross_volume_mm_km2 for row in depths) == pytest.approx(result.gross_volume_mm_km2, rel=1e-9)
    assert all(row.normalisation_factor == result.normalisation_factor for row in depths)
    assert all(row.climate_factor == 1.23 for row in depths)
    assert result.gross_depth_mm == pytest.approx(250 * 1.23)
    assert result.fit.catchment_polygon.wkb == canonical_parent
    assert tuple(ring.wkb for ring in result.ring_geometries) == canonical_rings
    assert [ring.source for ring in result.rings] == ["table2", "dda", "dda"]
    assert result.rings[0].area_km2 == 1.0
    assert result.physical_ring_areas_km2[1] == pytest.approx(
        result.fit.catchment_polygon.intersection(result.fit.ellipses[1].polygon)
        .difference(result.fit.ellipses[0].polygon)
        .area
        * result.fit.km2_per_square_unit,
        rel=1e-9,
    )
    assert aggregate_subareas(result, tuple(reversed(children))) == tuple(reversed(depths))

    # Output reprojection cannot change canonical calculations or receipts.
    alternate = calculate_spatial(
        parent, TEMPLATE, placement, estimate, dda, TABLE, scaling=scaling, output_crs="EPSG:9473"
    )
    assert CRS.from_wkt(alternate.output.crs_wkt).to_epsg() == 9473
    assert alternate.fit.catchment_polygon.wkb == canonical_parent
    assert alternate.rings == result.rings
    assert aggregate_subareas(alternate, children) == depths
    grid = grid_rainfall(result, GridSpec(x - 2000, y + 2000, 1000, 1000, 4, 4, crs=result.fit.frame_crs_wkt))
    assert grid.raw_volume_mm_km2.sum() == pytest.approx(fsum(row.raw_volume_mm_km2 for row in depths), rel=1e-9)
    assert grid.gross_volume_mm_km2.sum() == pytest.approx(result.gross_volume_mm_km2, rel=1e-9)


def test_geographic_partition_preserves_holes_and_multipart_components(dda: LoadedDda) -> None:
    crs = "EPSG:7844"
    west = box(144.98, -38.007, 144.994, -37.993)
    east = box(145.006, -38.007, 145.02, -37.993)
    hole = box(145.011, -38.004, 145.014, -37.998)
    source = MultiPolygon([west, Polygon(east.exterior.coords, [hole.exterior.coords])])
    south = source.intersection(box(144.9, -38.1, 145.1, -38.0009))
    north = source.intersection(box(144.9, -38.0009, 145.1, -37.9))
    assert isinstance(south, MultiPolygon) and isinstance(north, MultiPolygon)
    validate_polygon_partition(source, (("south", south), ("north", north)))
    parent = resolve_geometry(source, crs)
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(
        parent, TEMPLATE, Placement(145, -38, 0, "synthetic multipart anchor"), estimate, dda, TABLE
    )
    canonical = result.fit.catchment_polygon.wkb
    depths = aggregate_subareas(
        result, (("south", resolve_geometry(south, crs)), ("north", resolve_geometry(north, crs)))
    )
    assert result.fit.catchment_polygon.wkb == canonical
    assert result.rings[0].source == "empty"
    assert fsum(row.area_km2 for row in depths) == pytest.approx(result.area_km2, rel=1e-9, abs=1e-12)
    assert fsum(row.raw_volume_mm_km2 for row in depths) == pytest.approx(result.raw_volume_mm_km2, rel=1e-9)
    assert fsum(row.gross_volume_mm_km2 for row in depths) == pytest.approx(result.gross_volume_mm_km2, rel=1e-9)


@pytest.mark.parametrize("offset", [1e-5, 1e-12], ids=["visible", "submicrometre"])
@pytest.mark.parametrize("defect", ["gap", "overlap", "outside"])
def test_geographic_partition_refuses_true_source_defects(dda: LoadedDda, offset: float, defect: str) -> None:
    crs = "EPSG:7844"
    source = box(144.98, -38.007, 145.02, -37.993)
    junction = 145.003
    left = box(144.98, -38.007, junction, -37.993)
    right = box(junction, -38.007, 145.02, -37.993)
    if defect == "gap":
        right = box(junction + offset, -38.007, 145.02, -37.993)
        message = "does not cover the parent exactly"
    elif defect == "overlap":
        right = box(junction - offset, -38.007, 145.02, -37.993)
        message = "interiors overlap"
    else:
        right = box(junction, -38.007, 145.02 + offset, -37.993)
        message = "must be covered by the parent"
    # The smaller perturbation is below the spatial volume tolerance, but
    # it is a real, representable source defect and must still be refused.
    with pytest.raises(ValueError, match=message):
        validate_polygon_partition(source, (("left", left), ("right", right)))
    parent = resolve_geometry(source, crs)
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(
        parent, TEMPLATE, Placement(145, -38, 0, "synthetic refusal anchor"), estimate, dda, TABLE
    )
    children = (("left", resolve_geometry(left, crs)), ("right", resolve_geometry(right, crs)))
    with pytest.raises(ValueError, match=message):
        aggregate_subareas(result, children)


def test_geographic_partition_refuses_invalid_child_geometry() -> None:
    crossed = Polygon([(144.98, -38.007), (145.003, -37.993), (145.003, -38.007), (144.98, -37.993)])
    assert not crossed.is_valid
    with pytest.raises(ValueError, match="invalid catchment topology"):
        resolve_geometry(crossed, "EPSG:7844")


def test_geographic_partition_nodes_slanted_edge_at_three_child_junction(dda: LoadedDda) -> None:
    # Dyadic coordinates keep the source diagonal and its intermediate nodes
    # exactly collinear, independently of floating-point decimal conversion.
    west, east = 145 - 1 / 64, 145 + 1 / 64
    south, north = -38 - 1 / 128, -38 + 1 / 128
    bottom, top = (145 - 1 / 256, south), (145 + 1 / 256, north)
    junction = (145, -38)
    source = box(west, south, east, north)
    polygons = (
        ("west", Polygon([(west, south), bottom, top, (west, north)])),
        (
            "southeast",
            Polygon([bottom, (east, south), (east, -38), junction, (145 - 1 / 512, -38 - 1 / 256)]),
        ),
        ("northeast", Polygon([junction, (east, -38), (east, north), top])),
    )
    validate_polygon_partition(source, polygons)
    crs = "EPSG:7844"
    parent = resolve_geometry(source, crs)
    children = tuple((identifier, resolve_geometry(polygon, crs)) for identifier, polygon in polygons)
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(
        parent,
        TEMPLATE,
        Placement(145, -38, 0, "synthetic slanted T-junction"),
        estimate,
        dda,
        TABLE,
        scaling=SpatialScaling(220, "explicit normalization", 1.18, "explicit scenario"),
    )
    canonical = result.fit.catchment_polygon.wkb
    depths = aggregate_subareas(result, children)
    assert tuple(row.identifier for row in depths) == ("west", "southeast", "northeast")
    assert result.fit.catchment_polygon.wkb == canonical
    assert fsum(row.area_km2 for row in depths) == pytest.approx(result.area_km2, rel=1e-9, abs=1e-12)
    assert fsum(row.raw_volume_mm_km2 for row in depths) == pytest.approx(result.raw_volume_mm_km2, rel=1e-9)
    assert fsum(row.normalised_volume_mm_km2 for row in depths) == pytest.approx(220 * result.area_km2, rel=1e-9)
    assert fsum(row.gross_volume_mm_km2 for row in depths) == pytest.approx(220 * 1.18 * result.area_km2, rel=1e-9)


def test_projected_partition_preserves_topology_in_different_projected_placement(dda: LoadedDda) -> None:
    crs = "EPSG:7855"
    source = box(498_500, 5_799_250, 501_500, 5_800_750)
    junction = 500_123
    left = Polygon(
        [
            (498_500, 5_799_250),
            (499_111, 5_799_250),
            (junction, 5_799_250),
            (junction, 5_800_023),
            (junction, 5_800_750),
            (498_500, 5_800_750),
        ]
    )
    right = box(junction, 5_799_250, 501_500, 5_800_750)
    validate_polygon_partition(source, (("left", left), ("right", right)))
    parent = resolve_geometry(source, crs)
    children = (("left", resolve_geometry(left, crs)), ("right", resolve_geometry(right, crs)))
    x, y = Transformer.from_crs(crs, AREA_CRS, always_xy=True).transform(500_000, 5_800_000)
    placement = Placement(x, y, 0, "explicit different projected placement", crs="EPSG:9473")
    estimate = calculate_gsdm(estimate_input(parent), dda)
    result = calculate_spatial(parent, TEMPLATE, placement, estimate, dda, TABLE, output_crs="EPSG:4283")
    canonical = result.fit.catchment_polygon.wkb
    assert canonical == reproject_polygon(source, crs, AREA_CRS, densify=True).wkb
    assert parent.source_geometry is not None and parent.source_geometry.wkb == source.wkb
    depths = aggregate_subareas(result, children)
    assert CRS.from_wkt(result.fit.frame_crs_wkt).to_epsg() == 9473
    assert CRS.from_wkt(result.output.crs_wkt).to_epsg() == 4283
    assert result.fit.catchment_polygon.wkb == canonical
    assert fsum(row.area_km2 for row in depths) == pytest.approx(result.area_km2, rel=1e-9, abs=1e-12)
    assert fsum(row.raw_volume_mm_km2 for row in depths) == pytest.approx(result.raw_volume_mm_km2, rel=1e-9)
    assert fsum(row.gross_volume_mm_km2 for row in depths) == pytest.approx(result.gross_volume_mm_km2, rel=1e-9)
