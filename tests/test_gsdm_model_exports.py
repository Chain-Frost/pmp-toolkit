"""Actual GSDM spatial receipts through both released gross-rainfall exporters."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
import csv
import io
from fractions import Fraction
from math import fsum, log10
from pathlib import Path

import pytest
from runoff_routing.rorb_codec import parse_design_stm
from shapely.geometry import box

from pmp_toolkit.core.models import Method, RawDepth
from pmp_toolkit.data.contract import TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.gis.catchments import resolve_geometry
from pmp_toolkit.methods.gsdm.dda import LoadedDda, load_dda
from pmp_toolkit.methods.gsdm.engine import Elevation, GsdmInput, Moisture, calculate_gsdm
from pmp_toolkit.methods.gsdm.spatial import (
    Placement,
    SpatialScaling,
    SpatialTemplate,
    Table2Depths,
    Table2Row,
    TemplateEllipse,
    aggregate_subareas,
    calculate_spatial,
)
from pmp_toolkit.rainfall.model_exports import render_rorb_stm, render_tuflow_csv, storm_from_spatial_depths
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern
from scripts.synthetic_pack import make_pack, stage_synthetic_gsdm


@pytest.fixture
def dda(tmp_path: Path) -> LoadedDda:
    staged = tmp_path / "staged"
    stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    return load_dda(Registry(root, trusted, allow_synthetic=True))


@pytest.mark.parametrize("wet_end", [False, True])
@pytest.mark.parametrize(
    "scaling",
    (
        SpatialScaling(),
        SpatialScaling(250, "synthetic adopted target"),
        SpatialScaling(250, "synthetic adopted target", 1.2, "synthetic duration scenario"),
    ),
    ids=("raw", "normalised", "climate"),
)
def test_gsdm_partition_to_rorb_and_tuflow_without_rescaling(
    dda: LoadedDda, scaling: SpatialScaling, wet_end: bool
) -> None:
    crs = "EPSG:28355"
    x, y = 500_000, 5_800_000
    parent_polygon = box(x - 1500, y - 750, x + 1500, y + 750)
    inner_polygon = box(x - 500, y - 500, x + 500, y + 500)
    parent = resolve_geometry(parent_polygon, crs)
    children = (
        ("centre", resolve_geometry(inner_polygon, crs)),
        ("remainder", resolve_geometry(parent_polygon.difference(inner_polygon), crs)),
    )
    template = SpatialTemplate(
        (
            TemplateEllipse("inner", box(-500, -500, 500, 500), 1),
            TemplateEllipse("outer", box(-2000, -2000, 2000, 2000), 16),
        ),
        "invented square contours; not the GSDM template",
    )
    table = Table2Depths(3600, (Table2Row("inner", (RawDepth("combined", 300),)),), "synthetic Table 2")
    inputs = GsdmInput(
        parent.area_km2, 3600, 21600, "synthetic area", "synthetic duration", Moisture(0.8, "MAF"), Elevation(1, "EAF")
    )
    result = calculate_spatial(
        parent,
        template,
        Placement(x, y, 0, "synthetic native grid placement"),
        calculate_gsdm(inputs, dda),
        dda,
        table,
        scaling=scaling,
        output_crs="EPSG:4283",
    )
    subareas = aggregate_subareas(result, children)

    # Independent analytical expectations from the invented affine-log DDA,
    # the prescribed 1 km² inner area and the 300 mm Table 2 entry.
    raw_total = 4.5 * (240 - 40 * log10(4.5)) * 0.8
    raw_volumes = (240.0, raw_total - 240.0)
    factor = 1.0 if scaling.adopted_depth_mm is None else 250 * 4.5 / raw_total
    assert result.area_km2 == 4.5
    assert tuple(area.area_km2 for area in subareas) == (1.0, 3.5)
    assert tuple(area.geometry_sha256 for area in subareas) == tuple(child.geometry_sha256 for _, child in children)
    for area, raw_volume in zip(subareas, raw_volumes, strict=True):
        assert area.raw_volume_mm_km2 == pytest.approx(raw_volume, rel=1e-12)
        assert area.normalisation_factor == pytest.approx(factor, rel=1e-12)
        assert area.climate_factor == scaling.climate_factor
        assert area.normalised_volume_mm_km2 == pytest.approx(raw_volume * factor, rel=1e-12)
        assert area.gross_volume_mm_km2 == pytest.approx(raw_volume * factor * scaling.climate_factor, rel=1e-12)

    fractions = (0.0, 0.25, 0.0, 0.25, 0.0, 0.0, 0.0, 0.5) if wet_end else (0.0, 0.25, 0.0, 0.25, 0.0, 0.5, 0.0, 0.0)
    pattern = TemporalPattern(
        "synthetic",
        "gsdm",
        None,
        None,
        "invented dry-bin control",
        tuple(i / 8 for i in range(9)),
        tuple(fsum(fractions[:i]) for i in range(9)),
    )
    depth_kind = "scenario" if scaling.climate_factor != 1 else "historical"
    reference = "retained GSDM spatial receipt and explicit scaling"
    storm = storm_from_spatial_depths(
        event_id="gsdm-spatial",
        depth_kind=depth_kind,
        depth_reference=reference,
        subareas=subareas,
        duration_seconds=3600,
        selection=SelectedPattern(Method.GSDM, None, None, 3600, result.area_km2, pattern),
        timestep_seconds=450,
    )
    assert storm.depth_kind == depth_kind
    assert storm.depth_reference == reference
    assert storm.rainfall_kind == "gross"
    assert storm.time_edges_seconds == tuple(range(0, 3601, 450))
    assert tuple(area.subarea_id for area in storm.subareas) == ("centre", "remainder")
    for area, spatial in zip(storm.subareas, subareas, strict=True):
        assert area.area_km2 == spatial.area_km2
        assert area.gross_depth_mm == spatial.gross_depth_mm
        assert area.depths_mm == pytest.approx(tuple(f * spatial.gross_depth_mm for f in fractions), rel=1e-12)
        assert tuple(depth == 0 for depth in area.depths_mm) == tuple(f == 0 for f in fractions)
    expected_volume = raw_total * factor * scaling.climate_factor * 1000
    assert storm.total_volume_m3 == pytest.approx(expected_volume, rel=1e-12)
    assert storm.total_volume_m3 == pytest.approx(result.gross_volume_mm_km2 * 1000, rel=1e-12)

    order = ("remainder", "centre")
    ordered = tuple(reversed(storm.subareas))
    rorb = render_rorb_stm(storm, order, 200, title="Synthetic GSDM spatial rainfall")
    assert rorb.inputs.model_subarea_order == order
    assert rorb.inputs.storm is storm
    parsed = parse_design_stm(rorb.payload).model
    assert parsed.pattern_basis == "relative_weights"
    assert parsed.subarea_ids == ("area_1", "area_2")
    # Read the actual native records independently of the adapter receipt.
    lines = rorb.payload.decode().splitlines()
    header = lines[2].split(",")
    assert Fraction(header[0]) * 3600 == 450
    assert header[1] == "200"
    assert lines[3] == "0,8"
    weights = tuple(Fraction(value.strip()) for value in lines[5].split(",")[:-1])
    totals = tuple(Fraction(value.strip()) for value in lines[7].split(",")[:-1])
    for total, area in zip(totals, ordered, strict=True):
        values = tuple(float(weight * total / sum(weights)) for weight in weights)
        assert float(total) == pytest.approx(area.gross_depth_mm, rel=1e-12)
        assert values == pytest.approx(area.depths_mm, rel=1e-12)
        assert tuple(value == 0 for value in values) == tuple(f == 0 for f in fractions)
    assert fsum(
        float(total) * area.area_km2 * 1000 for total, area in zip(totals, ordered, strict=True)
    ) == pytest.approx(expected_volume, rel=1e-12)

    mapping = (("remainder", "Rain_remainder_mm"), ("centre", "Rain_centre_mm"))
    tuflow = render_tuflow_csv(storm, mapping)
    assert tuflow.storm is storm
    assert tuflow.column_mapping == mapping
    assert tuflow.boundary.time_edges_seconds == storm.time_edges_seconds
    assert tuflow.boundary.trailing_zero_added is wet_end
    rows = list(csv.DictReader(io.StringIO(tuflow.to_csv())))
    expected_times = (*storm.time_edges_seconds, 4050) if wet_end else storm.time_edges_seconds
    assert tuple(Fraction(row["Time_hours"]) * 3600 for row in rows) == expected_times
    for (_, column), area in zip(mapping, ordered, strict=True):
        assert Fraction(rows[0][column]) == 0
        values = tuple(float(row[column]) for row in rows[1:9])
        assert values == area.depths_mm
        assert fsum(values) == pytest.approx(area.gross_depth_mm, rel=1e-12)
        if wet_end:
            assert Fraction(rows[-1][column]) == 0
    # Interval-end STEPPED values integrate to the physical event; an added
    # dry boundary-only tail contributes no extra rainfall or duration.
    volumes = tuple(
        fsum(float(row[column]) * area.area_km2 * 1000 for (_, column), area in zip(mapping, ordered, strict=True))
        for row in rows[1:9]
    )
    assert volumes == pytest.approx(storm.interval_volumes_m3, rel=1e-12)
    assert fsum(volumes) == pytest.approx(expected_volume, rel=1e-12)
