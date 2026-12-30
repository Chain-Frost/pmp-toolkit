"""Independent planar area, GSDM ring mass and exported storm controls.

Areas in km² use absolute 1e-10 tolerance. Depths, volumes and temporal fractions use relative
1e-12 or absolute 1e-9 in the reported units for float64 roundoff.
"""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false

import csv
import sqlite3
from contextlib import closing
from dataclasses import replace
from fractions import Fraction
from io import StringIO
from math import fsum, log10
from pathlib import Path

import pytest
from shapely.geometry import box

from pmp_toolkit.core.models import Method
from pmp_toolkit.gis.catchments import resolve_geometry
from pmp_toolkit.methods.gsdm.dda import LoadedDda
from pmp_toolkit.methods.gsdm.engine import calculate_gsdm
from pmp_toolkit.methods.gsdm.sensitivity import StormCentre, compare_placements
from pmp_toolkit.methods.gsdm.spatial import SpatialScaling, TemplateEllipse, calculate_spatial
from pmp_toolkit.rainfall.model_exports import render_rorb_stm, render_tuflow_csv, storm_from_spatial_depths
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern
from tests.gsdm_fixtures import PLACEMENT, TABLE, TEMPLATE, estimate_input, parent_box
from tests.gsdm_fixtures import dda as dda

CRS = "EPSG:9473"
Y = PLACEMENT.y
REFERENCE = StormCentre("reference", 0, Y, CRS, 0, PLACEMENT.evidence)
AREA_TOL = 1e-10
ABS_TOL = 1e-9
REL_TOL = 1e-12


def test_symmetric_reference_preserves_raw_depth_imbalance(dda: LoadedDda) -> None:
    parent = resolve_geometry(box(-500, Y - 500, 500, Y + 500), CRS)
    children = (
        ("west", resolve_geometry(box(-500, Y - 500, 0, Y + 500), CRS)),
        ("east", resolve_geometry(box(0, Y - 500, 500, Y + 500), CRS)),
    )
    estimate = calculate_gsdm(estimate_input(parent), dda)
    single = compare_placements(parent, TEMPLATE, REFERENCE, (), estimate, dda, TABLE, children)
    standalone = calculate_spatial(parent, TEMPLATE, replace(PLACEMENT, crs=CRS), estimate, dda, TABLE)
    (row,) = single.rows
    assert row.spatial == standalone
    assert row.delta_mm == (0, 0)
    assert standalone.fit.outer_index == 0
    # The parent fills the Table 2 contour. The independent DDA estimate at
    # 1 km² uses the 240 mm ordinate, while Table 2 supplies 300 mm.
    assert standalone.raw_volume_mm_km2 == pytest.approx(240, abs=ABS_TOL)
    assert standalone.raw_minus_adjusted_mm == pytest.approx((300 - 240) * 0.8, abs=ABS_TOL)
    assert tuple(item.raw_volume_mm_km2 for item in row.subareas) == pytest.approx((120, 120), abs=ABS_TOL)

    rotated = replace(REFERENCE, identifier="quarter-turn", clockwise_deg=90)
    scaled = compare_placements(
        parent,
        TEMPLATE,
        REFERENCE,
        (rotated,),
        estimate,
        dda,
        TABLE,
        children,
        scaling=SpatialScaling(250, "synthetic adopted target", 1.2, "synthetic climate scenario"),
    )
    for row in scaled.rows:
        assert row.spatial is not None
        assert row.spatial.raw_minus_adjusted_mm == pytest.approx(48, abs=ABS_TOL)
        assert row.spatial.normalisation_factor == pytest.approx(250 / 240, rel=REL_TOL)
        assert tuple(item.gross_volume_mm_km2 for item in row.subareas) == pytest.approx((150, 150), abs=ABS_TOL)
        assert row.delta_mm == pytest.approx((0, 0), abs=ABS_TOL)


@pytest.mark.parametrize("apply_scaling", [False, True])
def test_independent_candidate_ring_volumes_and_export_mass(
    dda: LoadedDda, apply_scaling: bool, tmp_path: Path
) -> None:
    parent = parent_box()
    estimate = calculate_gsdm(estimate_input(parent), dda)
    children = (
        ("west", resolve_geometry(box(-1500, Y - 750, -400, Y + 750), CRS)),
        ("east", resolve_geometry(box(-400, Y - 750, 1500, Y + 750), CRS)),
    )
    template = replace(
        TEMPLATE,
        ellipses=(
            TemplateEllipse("inner", box(-625, -400, 625, 400), 1),
            TEMPLATE.ellipses[1],
            TemplateEllipse("outer", box(-4000, -4000, 4000, 4000), 64),
        ),
    )
    candidates = (
        replace(REFERENCE, identifier="rotated", clockwise_deg=90),
        replace(REFERENCE, identifier="axial", clockwise_deg=180),
        replace(REFERENCE, identifier="offset", x=2200),
        replace(REFERENCE, identifier="outside", x=2600),
    )
    scaling = SpatialScaling(250, "synthetic target", 1.2, "synthetic climate") if apply_scaling else SpatialScaling()
    compared = compare_placements(
        parent, template, REFERENCE, candidates, estimate, dda, TABLE, children, scaling=scaling
    )
    reordered = compare_placements(
        parent, template, REFERENCE, tuple(reversed(candidates)), estimate, dda, TABLE, children, scaling=scaling
    )
    assert {row.request.identifier: row for row in compared.rows} == {
        row.request.identifier: row for row in reordered.rows
    }
    refused = compared.rows[-1]
    assert refused.spatial is None and refused.subareas == () and refused.delta_mm == ()
    assert refused.refusal == "no supplied ellipse encloses the catchment at this placement"
    compared.write(tmp_path)
    with (tmp_path / "placements.csv").open(newline="", encoding="utf-8") as records:
        published = tuple(csv.DictReader(records))
    assert len(published) == 9
    assert published[-1]["id"] == "outside"
    assert published[-1]["geopackage"] == ""
    assert published[-1]["refusal"] == refused.refusal

    # Intersections derived by multiplying axis-aligned widths and heights.
    # Each pair describes cumulative inner and middle coverage in one child.
    west_enclosed = ((0.18, 0.90), (0.0, 0.90), (0.18, 0.90), (0.0, 0.0))
    east_enclosed = ((0.82, 2.10), (1.0, 2.10), (0.82, 2.10), (0.0, 0.45))
    child_areas = (1.65, 2.85)
    # The 60-minute control uses linear point-to-1 km² interpolation, then
    # an affine curve in log10(area). MAF is 0.8.
    raw_total = 4.5 * (240 - 40 * log10(4.5)) * 0.8
    factor = 250 * 4.5 / raw_total if apply_scaling else 1.0
    fractions = (0.0, 0.25, 0.75, 0.0)
    pattern = TemporalPattern(
        "synthetic", "gsdm", None, None, "dry endpoint control", (0.0, 0.25, 0.5, 0.75, 1.0), (0.0, 0.0, 0.25, 1.0, 1.0)
    )
    selection = SelectedPattern(Method.GSDM, None, None, 3600, 4.5, pattern)
    reference_depths: tuple[float, ...] = ()
    for row, west, east in zip(compared.rows[:-1], west_enclosed, east_enclosed, strict=True):
        spatial = row.spatial
        assert spatial is not None
        assert spatial.fit.outer_index == 2
        inner_area, middle_area = (west[0] + east[0], west[1] + east[1])
        inner_mass = inner_area * 300 * 0.8
        middle_depth = (1 - middle_area) * 252 + middle_area * 240 if middle_area < 1 else 240 - 40 * log10(middle_area)
        middle_mass = middle_area * middle_depth * 0.8
        ring_areas = (inner_area, middle_area - inner_area, 4.5 - middle_area)
        ring_volumes = (inner_mass, middle_mass - inner_mass, raw_total - middle_mass)
        ring_depths = tuple(
            volume / area if area else 0.0 for volume, area in zip(ring_volumes, ring_areas, strict=True)
        )
        assert tuple(ring.area_km2 for ring in spatial.rings) == pytest.approx(ring_areas, abs=AREA_TOL)
        assert tuple(ring.volume_mm_km2 for ring in spatial.rings) == pytest.approx(
            ring_volumes, rel=REL_TOL, abs=ABS_TOL
        )
        if inner_area == 0:
            assert spatial.rings[0].source == "empty" and spatial.rings[0].depth_mm is None
            assert spatial.ring_geometries[0].is_empty

        raw_children = tuple(
            inner * ring_depths[0] + (middle - inner) * ring_depths[1] + (area - middle) * ring_depths[2]
            for (inner, middle), area in zip((west, east), child_areas, strict=True)
        )
        expected_depths = tuple(
            volume * factor * scaling.climate_factor / area
            for volume, area in zip(raw_children, child_areas, strict=True)
        )
        assert tuple(child.area_km2 for child in row.subareas) == pytest.approx(child_areas, abs=AREA_TOL)
        assert tuple(child.raw_volume_mm_km2 for child in row.subareas) == pytest.approx(raw_children, rel=REL_TOL)
        assert tuple(child.gross_depth_mm for child in row.subareas) == pytest.approx(expected_depths, rel=REL_TOL)
        assert spatial.raw_volume_mm_km2 == pytest.approx(raw_total, rel=REL_TOL)
        assert spatial.normalisation_factor == pytest.approx(factor, rel=REL_TOL)
        assert row.layer_file is not None
        with closing(sqlite3.connect(tmp_path / row.layer_file)) as geopackage:
            layers = geopackage.execute("SELECT table_name FROM gpkg_geometry_columns").fetchall()
            assert set(layers) == {("gsdm_catchment",), ("gsdm_contours",), ("gsdm_rings",)}
            rings = geopackage.execute(
                "SELECT area_km2, raw_volume_mm_km2, geom IS NULL FROM gsdm_rings ORDER BY fid"
            ).fetchall()
            assert tuple(record[0] for record in rings) == pytest.approx(ring_areas, abs=AREA_TOL)
            assert tuple(record[1] for record in rings) == pytest.approx(ring_volumes, rel=REL_TOL, abs=ABS_TOL)
            assert tuple(bool(record[2]) for record in rings) == tuple(area == 0 for area in ring_areas)
        if row.request == REFERENCE:
            reference_depths = expected_depths
        assert row.delta_mm == pytest.approx(
            tuple(depth - baseline for depth, baseline in zip(expected_depths, reference_depths, strict=True)),
            abs=ABS_TOL,
        )
        storm = storm_from_spatial_depths(
            event_id=row.request.identifier,
            depth_kind="scenario" if apply_scaling else "historical",
            depth_reference="synthetic placement comparison",
            subareas=row.subareas,
            duration_seconds=3600,
            selection=selection,
            timestep_seconds=900,
        )
        assert storm.time_edges_seconds == (0, 900, 1800, 2700, 3600)
        assert tuple(child.subarea_id for child in storm.subareas) == ("west", "east")

        # Read native RORB uniform temporal weights and subarea totals independently.
        rorb_lines = (
            render_rorb_stm(storm, ("west", "east"), 200, title="Placement control").payload.decode().splitlines()
        )
        assert Fraction(rorb_lines[2].split(",")[0]) * 3600 == 900
        assert rorb_lines[3] == "0,4"
        weights = tuple(Fraction(value.strip()) for value in rorb_lines[5].split(",")[:-1])
        relative_weights = tuple(float(weight / sum(weights)) for weight in weights)
        assert relative_weights == pytest.approx(fractions, rel=REL_TOL, abs=0)
        assert tuple(weight == 0 for weight in weights) == (True, False, False, True)
        totals = tuple(float(value.strip()) for value in rorb_lines[7].split(",")[:-1])
        assert totals == pytest.approx(expected_depths, rel=REL_TOL)
        expected_mass = raw_total * factor * scaling.climate_factor * 1000
        rorb_mass = fsum(total * area * 1000 for total, area in zip(totals, child_areas, strict=True))
        assert rorb_mass == pytest.approx(expected_mass, rel=REL_TOL)
        assert tuple(weight * rorb_mass for weight in relative_weights) == pytest.approx(
            tuple(fraction * expected_mass for fraction in fractions), rel=REL_TOL
        )

        mapping = (("east", "rain_east"), ("west", "rain_west"))
        tuflow_rows = tuple(csv.DictReader(StringIO(render_tuflow_csv(storm, mapping).to_csv())))
        assert tuple(Fraction(record["Time_hours"]) * 3600 for record in tuflow_rows) == storm.time_edges_seconds
        for column, depth in zip(("rain_west", "rain_east"), expected_depths, strict=True):
            values = tuple(float(record[column]) for record in tuflow_rows)
            assert values == pytest.approx((0.0, *(fraction * depth for fraction in fractions)), rel=REL_TOL)
            assert values[0] == values[1] == values[-1] == 0
        tuflow_masses = tuple(
            (float(record["rain_west"]) * child_areas[0] + float(record["rain_east"]) * child_areas[1]) * 1000
            for record in tuflow_rows
        )
        assert tuflow_masses == pytest.approx((0.0, *(fraction * expected_mass for fraction in fractions)), rel=REL_TOL)
        assert fsum(tuflow_masses) == pytest.approx(expected_mass, rel=REL_TOL)
