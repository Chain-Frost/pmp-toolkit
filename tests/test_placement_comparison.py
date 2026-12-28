"""Analytic partitions in metre coordinates. Allow 1e-9 mm or mm km² for roundoff."""

from dataclasses import replace
from pathlib import Path

import pytest
from shapely.geometry import box

from pmp_toolkit.gis.catchments import resolve_geometry
from pmp_toolkit.methods.gsdm.dda import LoadedDda
from pmp_toolkit.methods.gsdm.engine import calculate_gsdm
from pmp_toolkit.methods.gsdm.sensitivity import StormCentre, compare_placements
from pmp_toolkit.methods.gsdm.spatial import SpatialScaling, TemplateEllipse, calculate_spatial
from tests.gsdm_fixtures import PLACEMENT, TABLE, TEMPLATE, estimate_input, parent_box
from tests.gsdm_fixtures import dda as dda

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false


def test_placement_matrix(dda: LoadedDda, tmp_path: Path) -> None:
    parent = parent_box()
    estimate = calculate_gsdm(estimate_input(parent), dda)
    ref = StormCentre("ref", 0, PLACEMENT.y, "EPSG:9473", 0, "synthetic")
    children = (
        ("west", resolve_geometry(box(-1500, -3000750, -400, -2999250), ref.crs)),
        ("east", resolve_geometry(box(-400, -3000750, 1500, -2999250), ref.crs)),
    )
    # Equal area to the original inner square. Rotation changes west-side overlap.
    inner = TemplateEllipse("inner", box(-625, -400, 625, 400), 1)
    template = replace(TEMPLATE, ellipses=(inner, *TEMPLATE.ellipses[1:]))
    candidates = (
        replace(ref, identifier="rot", clockwise_deg=90),
        replace(ref, identifier="other", clockwise_deg=180),
        replace(ref, identifier="offset", x=100),
        replace(ref, identifier="outside", x=99999),
        replace(ref, identifier="bad CRS", crs="EPSG:0"),
        replace(ref, identifier="bad angle", clockwise_deg=-5),
    )
    result = compare_placements(parent, template, ref, candidates, estimate, dda, TABLE, children)
    first, rotated, axial, offset, *refused = result.rows
    assert all(row.refusal and row.spatial is None for row in refused)
    assert offset.spatial is not None
    assert first.spatial is not None and rotated.spatial is not None
    standalone = calculate_spatial(parent, template, PLACEMENT, estimate, dda, TABLE)
    assert first.spatial.rings == standalone.rings
    assert axial.delta_mm == pytest.approx((0, 0), abs=1e-9)
    high, medium, _ = standalone.physical_ring_depths_mm
    assert high is not None and medium is not None
    # Inner overlap drops from 225 x 800 m to zero. Middle contour is fixed.
    assert rotated.delta_mm == pytest.approx((-0.18 * (high - medium) / 1.65, 0.18 * (high - medium) / 2.85), abs=1e-9)
    for row in result.rows[:4]:
        assert row.spatial is not None
        assert sum(a.area_km2 * a.gross_depth_mm for a in row.subareas) == pytest.approx(
            row.spatial.gross_volume_mm_km2, abs=1e-9
        )
    reordered = compare_placements(parent, template, ref, tuple(reversed(candidates)), estimate, dda, TABLE, children)
    assert sorted(result.csv().splitlines()) == sorted(reordered.csv().splitlines())
    result.write(tmp_path)
    assert len(list(tmp_path.glob("*.gpkg"))) == 4
    assert "bad angle" in (tmp_path / "placements.csv").read_text()
    scaled = compare_placements(
        parent,
        template,
        ref,
        tuple(reversed(candidates)),
        estimate,
        dda,
        TABLE,
        children,
        scaling=SpatialScaling(250, "test", 1.2, "test"),
    )
    assert scaled.rows[-1].spatial is not None
    assert scaled.rows[-1].spatial.gross_depth_mm == pytest.approx(300, abs=1e-9)
    assert scaled.rows[-1].spatial.rings == rotated.spatial.rings
    with pytest.raises(ValueError, match="Unique"):
        compare_placements(parent, template, ref, (ref,), estimate, dda, TABLE, children)
    blocked = compare_placements(parent, template, candidates[-1], (ref,), estimate, dda, TABLE, children)
    assert blocked.rows[1].delta_mm == (None, None)
