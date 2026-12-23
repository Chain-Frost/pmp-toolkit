"""Build synthetic, pinned national rules and native factor profiles."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
from pathlib import Path

import numpy as np
import rasterio
import shapely
from pyogrio.raw import write
from rasterio.transform import Affine
from shapely.geometry import LineString, Polygon, box

from pmp_toolkit.core.models import (
    GeometryCatchment,
)
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.data.contract import TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.gis.bom_rules import (
    DISTANCE_POLICY,
    LIMIT_ID,
    LIMIT_SCHEMA,
    RULE_ID,
    RULE_SCHEMA,
    ZONE_ID,
    ZONE_SCHEMA,
    ZoneRole,
)
from pmp_toolkit.methods.gtsmr import (
    ANNUAL_EPW_ID,
    DAF_ID,
    GRID_SCHEMA,
    TABLE_SCHEMA,
    TAF_ID,
    AreaInterpolation,
    TableKind,
    resource_id,
    standard_durations,
)
from scripts.synthetic_pack import make_pack, stage_scenario, stage_synthetic, stage_synthetic_gsdm

ROLES = (
    ZoneRole.COASTAL,
    ZoneRole.INLAND,
    ZoneRole.GSAM_COASTAL,
    ZoneRole.GSAM_INLAND,
    ZoneRole.SWWA,
    ZoneRole.COASTAL_TRANSITION,
    ZoneRole.WA_TRANSITION,
    ZoneRole.WCTAS,
)
LABELS = ("invented A", "invented B", "invented C", "invented D", "invented E", "invented F", "invented G", "")
AREAS = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, -999.0)
VERSION = "0.1.0-synthetic.1"


def install_profile(staged: Path, root: Path) -> tuple[Registry, TrustedIndex]:
    index, archive = make_pack(staged, staged.parent)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    install_pack(trusted, archive, root)
    return Registry(root, trusted, allow_synthetic=True), trusted


def stage_vectors(staged: Path, *, bundled_rules: bool = False, sloping_boundary: bool = False) -> None:
    stage_synthetic(staged, VERSION, profile="vectors")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    old = item["path"]
    (staged / old).unlink()
    del manifest["files"][old]
    item["id"] = ZONE_ID
    item["schema"] = ZONE_SCHEMA
    item["path"] = "resources/pmp_boundaries.gpkg"
    item["format"] = "gpkg"
    item["layer"] = "pmp_zones"
    item["crs"] = "EPSG:4283"
    gpkg = staged / item["path"]
    polygons = (
        box(140, -32, 141, -28),
        box(141, -32, 142, -28),
        box(142, -32, 143, -28),
        box(143, -32, 144, -28),
        box(140.1, -31.5, 140.9, -30.5),
        box(141.8, -29.8, 142.2, -29.2),
        box(142.8, -31.5, 143.2, -30.5),
        box(142.9, -29.5, 143.8, -29.0),
    )
    if sloping_boundary:
        # One exterior defines coverage; the remaining invented zones are
        # strictly inside it. The vertical limits cut its oblique south edge.
        polygons = (
            Polygon([(140, -32), (144, -31.75), (144, -28), (140, -28)]),
            box(141.1, -31, 141.9, -29),
            box(142.1, -31, 142.9, -29),
            box(143.1, -31, 143.9, -29),
            *polygons[4:],
        )
    write(
        gpkg,
        shapely.to_wkb(polygons),
        [np.array(LABELS, dtype=object), np.array(AREAS, dtype=np.float64)],
        ["PMP_ZONE", "Area"],
        layer="pmp_zones",
        driver="GPKG",
        geometry_type="Polygon",
        crs="EPSG:4283",
    )
    lines = (
        LineString([(141, -32), (141, -28)]),
        LineString([(142, -32), (142, -28)]),
        LineString([(140, -30), (144, -30)]),
    )
    write(
        gpkg,
        shapely.to_wkb(lines),
        [np.array(["3 hour Limit Line", "6 hour Limit Line", "30° South Limit Line"], dtype=object)],
        ["GSDM_Limit"],
        layer="gsdm_limits",
        driver="GPKG",
        geometry_type="LineString",
        crs="EPSG:4283",
    )
    other = item.copy()
    other["id"] = LIMIT_ID
    other["schema"] = LIMIT_SCHEMA
    other["layer"] = "gsdm_limits"
    manifest["resources"].append(other)
    manifest["files"][item["path"]] = file_digest(gpkg)
    if bundled_rules:
        qualification = qualification_document(None, file_digest(gpkg)["sha256"])
        rule_path = "resources/applicability.json"
        (staged / rule_path).write_bytes(json_bytes(qualification))
        rule = item.copy()
        del rule["crs"]
        del rule["layer"]
        rule.update(id=RULE_ID, schema=RULE_SCHEMA, path=rule_path, format="json")
        manifest["resources"].append(rule)
        manifest["files"][rule_path] = file_digest(staged / rule_path)
    manifest_path.write_bytes(json_bytes(manifest))


def qualification_document(manifest_sha256: str | None, geopackage_sha256: str) -> dict[str, object]:
    return {
        "schema_version": 1,
        "review": "invented test qualification",
        "vector_manifest_sha256": manifest_sha256,
        "geopackage_sha256": geopackage_sha256,
        "features": [
            {"fid": i + 1, "label": label, "area": area, "role": role.value}
            for i, (label, area, role) in enumerate(zip(LABELS, AREAS, ROLES, strict=True))
        ],
        "zone_uncertainty_m": 10,
        "duration_uncertainty_m": 10,
        "wa_tropical_zone": "inland",
        "inland_precedence": False,
        "gsdm_controls": [
            {"longitude": 140.5, "latitude": -31, "band": "three"},
            {"longitude": 141.5, "latitude": -31, "band": "intermediate"},
            {"longitude": 143.5, "latitude": -31, "band": "six"},
        ],
        "gsdm_distance_policy": DISTANCE_POLICY,
        "external_domains": [
            {
                "role": role.value,
                "season": "annual",
                "durations_s": [86_400, 172_800, 259_200],
                "min_area_km2": 5,
                "max_area_km2": 1000,
                "evidence": "invented domain, not a published threshold",
            }
            for role in (ZoneRole.GSAM_COASTAL, ZoneRole.GSAM_INLAND, ZoneRole.WCTAS)
        ],
    }


def prepare_rules(
    tmp_path: Path, *, bundled_rules: bool = False
) -> tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = tmp_path / "installed"
    (tmp_path / "vectors").mkdir()
    (tmp_path / "gsdm").mkdir()
    staged = tmp_path / "vectors" / "staged"
    stage_vectors(staged, bundled_rules=bundled_rules)
    vectors, vector_index = install_profile(staged, root)
    staged = tmp_path / "gsdm" / "staged"
    stage_synthetic_gsdm(staged, VERSION)
    gsdm, gsdm_index = install_profile(staged, root)
    ref = vectors.reference(ZONE_ID)
    return (
        RegistrySet((vectors, gsdm)),
        (vector_index, gsdm_index),
        qualification_document(ref.pack.manifest_sha256, ref.sha256),
    )


def site_polygon(x: float, y: float, width: float = 0.03) -> GeometryCatchment:
    return GeometryCatchment(box(x, y, x + width, y + width).wkt, "EPSG:4283")


def stage_coastal_table(staged: Path) -> None:
    stage_synthetic(staged, VERSION, profile="gtsmr")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    kind = TableKind.COASTAL_ANNUAL
    item["id"] = resource_id(kind)
    item["schema"] = TABLE_SCHEMA
    item["units"] = "mm"
    item["interpolation"] = AreaInterpolation.LINEAR_AREA.value
    payload = {
        "table_kind": kind.value,
        "interpolation": AreaInterpolation.LINEAR_AREA.value,
        "policy_evidence": "invented test policy",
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
    (staged / item["path"]).write_bytes(json_bytes(payload))
    manifest["files"][item["path"]] = file_digest(staged / item["path"])
    manifest_path.write_bytes(json_bytes(manifest))


def native_project(tmp_path: Path, *, grid_left: float = 140.49, grid_top: float = -30.97) -> tuple[Path, RegistrySet]:
    """Small invented native inputs; exercise the actual installed-rule and factor path."""
    registries, indices, _ = prepare_rules(tmp_path / "base", bundled_rules=True)
    root = registries.resolve(ZONE_ID).root
    staged = tmp_path / "spatial" / "staged"
    staged.parent.mkdir()
    stage_synthetic(staged, VERSION, profile="spatial")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = manifest["resources"].pop()
    (staged / template["path"]).unlink()
    del manifest["files"][template["path"]]
    taf = np.ones((8, 8), dtype=np.float64)
    taf[4:] = 1.5
    for identifier, units, grid in (
        (ANNUAL_EPW_ID, "mm", np.full((8, 8), 104.5)),
        (DAF_ID, "dimensionless", np.full((8, 8), 0.8)),
        (TAF_ID, "dimensionless", taf),
    ):
        path = f"resources/{identifier}.tif"
        item = template.copy()
        item.update(id=identifier, path=path, units=units, schema=GRID_SCHEMA, format="geotiff", crs="EPSG:4283")
        manifest["resources"].append(item)
        with rasterio.open(
            staged / path,
            "w",
            driver="GTiff",
            width=8,
            height=8,
            count=1,
            dtype="float64",
            crs="EPSG:4283",
            transform=Affine(0.005, 0, grid_left, 0, -0.005, grid_top),
            nodata=-9999,
        ) as dataset:
            dataset.write(grid, 1)
        manifest["files"][path] = file_digest(staged / path)
    manifest_path.write_bytes(json_bytes(manifest))
    _, spatial_index = install_profile(staged, root)

    staged = tmp_path / "gtsmr" / "staged"
    staged.parent.mkdir()
    stage_coastal_table(staged)
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0].copy()
    path = "resources/temporal.json"
    item.update(id="gtsmr.temporal.coastal", schema="pmp.temporal-v1", path=path, units="dimensionless")
    manifest["resources"].append(item)
    (staged / path).write_bytes(
        json_bytes(
            {
                "method": "gtsmr",
                "zone": "coastal",
                "groups": [
                    {
                        "season": "annual",
                        "duration_seconds": 86400,
                        "standard_areas_km2": [10],
                        "patterns": [
                            {
                                "pattern_id": "fixture",
                                "kind": "individual",
                                "standard_area_km2": 10,
                                "source_duration_seconds": 86400,
                                "source_locator": "invented",
                                "time_fractions": [0, 0.25, 0.5, 0.75, 1],
                                "cumulative_fractions": [0, 0.25, 0.25, 0.75, 1],
                            }
                        ],
                    }
                ],
            }
        )
    )
    manifest["files"][path] = file_digest(staged / path)
    manifest_path.write_bytes(json_bytes(manifest))
    _, tropical_index = install_profile(staged, root)

    staged = tmp_path / "scenario" / "staged"
    staged.parent.mkdir()
    stage_scenario(staged, VERSION)
    _, scenario_index = install_profile(staged, root)
    config = tmp_path / "project.json"
    config.write_bytes(
        json_bytes(
            {
                "schema_version": 1,
                "data_root": str(root.relative_to(tmp_path)),
                "indices": [
                    {"path": str(index.path.relative_to(tmp_path)), "sha256": index.sha256}
                    for index in (*indices, spatial_index, tropical_index, scenario_index)
                ],
            }
        )
    )
    return config, read_project_config(config).open_registries(allow_synthetic=True)
