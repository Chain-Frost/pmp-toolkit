"""Invented complete prepared payloads and registry binding for WP11."""

from copy import deepcopy
from pathlib import Path
from typing import cast

import pytest
from shapely.geometry import box

from pmp_toolkit.data.contract import PackError, TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.gis.catchments import resolve_geometry
from pmp_toolkit.methods.gsdm.dda import DURATIONS_MIN, GsdmError, load_dda
from pmp_toolkit.methods.gsdm.engine import Elevation, GsdmInput, Moisture, calculate_gsdm
from pmp_toolkit.methods.gsdm.spatial import (
    PARAMETRIC_SCHEMA_ID,
    TABLE2_RESOURCE_ID,
    TABLE2_SCHEMA_ID,
    TEMPLATE_RESOURCE_ID,
    TEMPLATE_SCHEMA_ID,
    Placement,
    calculate_spatial,
)
from pmp_toolkit.methods.gsdm.spatial_resources import (
    decode_parametric_template,
    decode_table2,
    decode_template,
    load_spatial_resources,
)
from scripts.synthetic_pack import make_pack, stage_synthetic_gsdm


def template_payload() -> dict[str, object]:
    contours: list[dict[str, object]] = []
    for i in range(1, 11):
        edge = i * 100
        contours.append(
            {
                "ellipse_id": f"synthetic-{i}",
                "nominal_area_km2": (2 * edge / 1000) ** 2,
                "coordinates": [[-edge, -edge], [edge, -edge], [edge, edge], [-edge, edge], [-edge, -edge]],
            }
        )
    return {
        "schema": TEMPLATE_SCHEMA_ID,
        "coordinate_units": "m",
        "anchor_evidence": "invented local anchor and scale",
        "contours": contours,
    }


def parametric_payload() -> dict[str, object]:
    contours: list[dict[str, object]] = []
    for i in range(1, 11):
        contours.append(
            {
                "ellipse_id": f"synthetic-{i}",
                "nominal_area_km2": (0.2 * i) ** 2 if i <= 8 else None,
                "center_x_m": 0,
                "center_y_m": 0,
                "fitted_semi_major_m": 130 * i,
                "fitted_semi_minor_m": 125 * i,
                "major_axis_deg": 15,
            }
        )
    return {
        "schema": PARAMETRIC_SCHEMA_ID,
        "coordinate_units": "m",
        "anchor_evidence": "invented fitted axes and offsets",
        "contours": contours,
    }


def table_payload() -> dict[str, object]:
    durations: list[dict[str, object]] = []
    for minutes in DURATIONS_MIN:
        rows: list[dict[str, object]] = [
            {
                "ellipse_id": f"synthetic-{i}",
                "smooth_mm": float(minutes + 100 - i),
                "rough_mm": float(minutes + 100 - i + (10 if minutes > 60 else 0)),
            }
            for i in range(1, 9)
        ]
        durations.append({"duration_minutes": minutes, "rows": rows})
    return {"schema": TABLE2_SCHEMA_ID, "durations": durations}


def test_full_source_shape_and_exact_duration() -> None:
    template = decode_template(template_payload())
    catalog = decode_table2(table_payload())
    assert len(template.ellipses) == 10
    assert sum(2 * len(group.rows) for group in catalog.durations) == 176
    short = catalog.select(3600)
    assert short.rows[0].components[0].component == "combined"
    assert short.rows[0].components[0].depth_mm == 159
    long = catalog.select(5400)
    assert [item.depth_mm for item in long.rows[0].components] == [189, 199]
    with pytest.raises(GsdmError, match="native duration"):
        catalog.select(4500)
    with pytest.raises(GsdmError, match="missing Table 2"):
        short.components_for("synthetic-9")


@pytest.mark.parametrize("defect", ["schema", "units", "open", "bool", "duplicate", "nominal", "geometry"])
def test_bad_template(defect: str) -> None:
    payload = template_payload()
    rows = cast(list[dict[str, object]], payload["contours"])
    coords = cast(list[list[object]], rows[0]["coordinates"])
    if defect == "schema":
        payload["schema"] = "unknown"
    elif defect == "units":
        payload["coordinate_units"] = "degrees"
    elif defect == "open":
        coords.pop()
    elif defect == "bool":
        coords[1][0] = True
    elif defect == "duplicate":
        rows[1]["ellipse_id"] = rows[0]["ellipse_id"]
    elif defect == "nominal":
        rows[1]["nominal_area_km2"] = rows[0]["nominal_area_km2"]
    else:
        coords[1], coords[2] = coords[2], coords[1]
    with pytest.raises(PackError):
        decode_template(payload)


@pytest.mark.parametrize("defect", ["schema", "missing", "duration", "bool", "duplicate", "negative", "mismatched"])
def test_bad_table(defect: str) -> None:
    payload = table_payload()
    groups = cast(list[dict[str, object]], payload["durations"])
    rows = cast(list[dict[str, object]], groups[0]["rows"])
    if defect == "schema":
        payload["schema"] = "unknown"
    elif defect == "missing":
        rows.pop()
    elif defect == "duration":
        groups[0]["duration_minutes"] = 16
    elif defect == "bool":
        rows[0]["smooth_mm"] = True
    elif defect == "duplicate":
        rows[1]["ellipse_id"] = rows[0]["ellipse_id"]
    elif defect == "negative":
        rows[0]["rough_mm"] = -1
    else:
        rows[0]["ellipse_id"] = "wrong-order"
    with pytest.raises(PackError):
        decode_table2(payload)


def test_unequal_short_columns_preserved_but_refused() -> None:
    payload = table_payload()
    groups = cast(list[dict[str, object]], payload["durations"])
    rows = cast(list[dict[str, object]], groups[0]["rows"])
    rows[0]["rough_mm"] = 999
    catalog = decode_table2(payload)
    assert catalog.durations[0].rows[0].rough_mm == 999
    with pytest.raises(GsdmError, match="Unequal short-duration"):
        catalog.select(900)


def stage_spatial(
    staged: Path,
    *,
    bad_units: bool = False,
    bad_membership: bool = False,
    missing_table_area: bool = False,
    parametric: bool = False,
) -> None:
    stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = parametric_payload() if parametric else template_payload()
    rows = cast(list[dict[str, object]], template["contours"])
    for row in rows[8:]:
        row["nominal_area_km2"] = None
    if bad_membership:
        rows[0]["ellipse_id"] = "wrong-identifier"
    if missing_table_area:
        rows[0]["nominal_area_km2"] = None
    for identifier, schema, units, payload in (
        (
            TEMPLATE_RESOURCE_ID,
            PARAMETRIC_SCHEMA_ID if parametric else TEMPLATE_SCHEMA_ID,
            "km" if bad_units else "m",
            template,
        ),
        (TABLE2_RESOURCE_ID, TABLE2_SCHEMA_ID, "mm", table_payload()),
    ):
        entry = deepcopy(manifest["resources"][0])
        entry["id"] = identifier
        entry["schema"] = schema
        entry["path"] = f"resources/{identifier}.json"
        entry["units"] = units
        entry["locator"] = "invented spatial fixture"
        entry["interpolation"] = "none"
        (staged / entry["path"]).write_bytes(json_bytes(payload))
        manifest["files"][entry["path"]] = file_digest(staged / entry["path"])
        manifest["resources"].append(entry)
    manifest_path.write_bytes(json_bytes(manifest))


@pytest.mark.parametrize("parametric", [False, True])
@pytest.mark.parametrize("defect", [None, "units", "membership", "missing-table-area"])
def test_offline_bound_spatial_resources(tmp_path: Path, defect: str | None, parametric: bool) -> None:
    staged = tmp_path / "staged"
    stage_spatial(
        staged,
        bad_units=defect == "units",
        bad_membership=defect == "membership",
        missing_table_area=defect == "missing-table-area",
        parametric=parametric,
    )
    if defect == "units":
        with pytest.raises(PackError, match="expected units m,"):
            make_pack(staged, tmp_path)
        return
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    registry = Registry(root, trusted, allow_synthetic=True)
    if defect is not None:
        with pytest.raises(PackError):
            load_spatial_resources(registry)
        return
    loaded = load_spatial_resources(registry)
    assert loaded.template.resource is not None
    assert loaded.template.resource == registry.reference(TEMPLATE_RESOURCE_ID)
    assert all(item.nominal_area_km2 is None for item in loaded.template.ellipses[8:])
    assert loaded.table2.select(3600).resource == registry.reference(TABLE2_RESOURCE_ID)
    assert loaded.distribution == "synthetic"
    dda = load_dda(registry)
    assert dda.reference.pack == loaded.template.resource.pack
    parent = resolve_geometry(box(-150, -3_000_150, 150, -2_999_850), "EPSG:9473")
    inputs = GsdmInput(
        parent.area_km2,
        3600,
        21600,
        "synthetic area",
        "synthetic limit",
        Moisture(1, "fixture"),
        Elevation(1, "fixture"),
    )
    estimate = calculate_gsdm(inputs, dda)
    result = calculate_spatial(
        parent, loaded.template, Placement(0, -3_000_000, 0, "fixture"), estimate, dda, loaded.table2.select(3600)
    )
    assert [ring.source for ring in result.rings] == ["table2", "dda"]
    assert result.resources == (
        dda.reference,
        registry.reference(TEMPLATE_RESOURCE_ID),
        registry.reference(TABLE2_RESOURCE_ID),
    )
    assert result.raw_depth_mm == pytest.approx(estimate.depth.adjusted_mm)


def test_parametric_payload_preserves_outer_fit_and_nominal_areas() -> None:
    template = decode_parametric_template(parametric_payload())
    assert len(template.ellipses) == 10
    for ellipse in template.ellipses:
        assert ellipse.parameters is not None
        assert ellipse.polygon.area / 1e6 == pytest.approx(ellipse.target_area_km2, rel=1e-12)
    assert template.ellipses[-1].nominal_area_km2 is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("center_x_m", True),
        ("fitted_semi_major_m", -1),
        ("fitted_semi_minor_m", 100000),
        ("major_axis_deg", 180),
        ("nominal_area_km2", 0),
    ],
)
def test_parametric_payload_refusals(field: str, value: object) -> None:
    payload = parametric_payload()
    rows = cast(list[dict[str, object]], payload["contours"])
    rows[0][field] = value
    with pytest.raises(PackError):
        decode_parametric_template(payload)
