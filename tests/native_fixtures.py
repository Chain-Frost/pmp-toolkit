"""Invented native polygon, factor rasters and preliminary tables for workflow tests."""

# Rasterio lacks complete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
from copy import deepcopy
from pathlib import Path
from typing import Literal

import numpy as np
import rasterio
from rasterio.transform import Affine

from pmp_toolkit.data.contract import Resource, TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.methods.gtsmr import (
    ANNUAL_EPW_ID,
    DAF_ID,
    GRID_SCHEMA,
    TABLE_SCHEMA,
    TAF_ID,
    WINTER_EPW_ID,
    AreaInterpolation,
    TableKind,
    resource_id,
    standard_durations,
)
from scripts.synthetic_pack import make_pack, stage_synthetic, stage_synthetic_gsdm

# The 50 mm grid centre lies exactly on the eastern edge of this notch.
NOTCH_WKT = (
    "POLYGON ((140.0001 -30.0001,140.0099 -30.0001,140.0099 -30.0024,"
    "140.0075 -30.0024,140.0075 -30.0026,140.0099 -30.0026,"
    "140.0099 -30.0099,140.0001 -30.0099,140.0001 -30.0001))"
)


def install_gsdm(tmp_path: Path, root: Path) -> tuple[TrustedIndex, Registry]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    staged = tmp_path / "staged"
    stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
    index, archive = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    install_pack(trusted, archive, root)
    return trusted, Registry(root, trusted, allow_synthetic=True)


def install_fixture(
    tmp_path: Path,
    root: Path,
    *,
    profile: Literal["core", "gtsmr", "spatial"] = "core",
    crs: str = "EPSG:4326",
    interpolation: AreaInterpolation = AreaInterpolation.LINEAR_AREA,
    missing: bool = False,
    missing_epw: bool = False,
    grid_ids: tuple[str, ...] | None = None,
    shifted: bool = False,
    taf_values: tuple[float, float, float, float] = (1.0, 1.0, 1.5, 1.5),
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
        (TAF_ID, "dimensionless", taf_values),
    )
    for identifier, units, values in () if profile == "gtsmr" else grids:
        if grid_ids is not None and identifier not in grid_ids:
            continue
        path = f"resources/{identifier}.tif"
        item = add_resource(identifier, path, GRID_SCHEMA, units, "geotiff")
        item["crs"] = crs
        grid = np.array(values, dtype=np.float64).reshape(2, 2)
        if identifier == ANNUAL_EPW_ID and missing_epw:
            grid[0, 1] = -9999
        if identifier == DAF_ID and missing:
            grid[0, 0] = -9999
        # Shift one grid by less than the distance from a centre to the polygon boundary.
        # A slightly larger grid extent keeps the polygon covered while changing the affine.
        if identifier == DAF_ID and shifted:
            grid = np.full((3, 3), 0.8, dtype=np.float64)
            origin = Affine(0.005, 0, 139.999, 0, -0.005, -29.999)
        else:
            origin = Affine(0.005, 0, 140, 0, -0.005, -30)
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


def partition(split: float) -> tuple[str, tuple[tuple[str, str], ...]]:
    # Node the parent at the endpoints of the shared edge before area projection.
    parent = f"POLYGON ((140 -30,140.01 -30,140.01 {split},140.01 -30.01,140 -30.01,140 {split},140 -30))"
    north = f"POLYGON ((140 -30,140.01 -30,140.01 {split},140 {split},140 -30))"
    south = f"POLYGON ((140 {split},140.01 {split},140.01 -30.01,140 -30.01,140 {split}))"
    return parent, (("north", north), ("south", south))
