"""Synthetic spatial arithmetic and overlay cases, not BoM template geometry."""

from pathlib import Path

import pytest
from shapely.geometry import MultiPolygon, Polygon, box

from pmp_toolkit.core.models import RawDepth
from pmp_toolkit.data.contract import TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.gis.catchments import ResolvedCatchment, resolve_geometry
from pmp_toolkit.methods.gsdm.dda import GsdmError, LoadedDda, load_dda
from pmp_toolkit.methods.gsdm.engine import Elevation, GsdmInput, Moisture, calculate_gsdm
from pmp_toolkit.methods.gsdm.spatial import (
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


@pytest.fixture
def dda(tmp_path: Path) -> LoadedDda:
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
    assert fit_template(parent, TEMPLATE, Placement(10000, PLACEMENT.y_m, 0, "offset")).outer_index is None
    offset = SpatialTemplate(
        (TemplateEllipse("a", box(-250, -250, 250, 250)), TemplateEllipse("b", box(-300, -1000, 700, 1000))),
        "synthetic offset centres",
    )
    placed = fit_template(parent, offset, Placement(0, PLACEMENT.y_m, 90, "clockwise"))
    assert placed.ellipses[1].polygon.centroid.y == pytest.approx(PLACEMENT.y_m - 200)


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
        calculate_spatial(parent, TEMPLATE, Placement(10000, PLACEMENT.y_m, 0, "offset"), estimate, dda, TABLE)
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
