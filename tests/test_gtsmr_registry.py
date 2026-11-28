"""Exercise the pinned provider with invented depth tables and native grids."""

# Rasterio lacks complete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from pmp_toolkit.core.models import SeasonKind
from pmp_toolkit.data.contract import Resource, TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.raster import RasterCoverageError
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.methods.gtsmr import (
    ANNUAL_EPW_ID,
    DAF_ID,
    GRID_SCHEMA,
    TABLE_SCHEMA,
    TAF_ID,
    WINTER_EPW_ID,
    CatchmentFactors,
    TableKind,
    calculate_from_registry,
    calculate_with_manual_factors,
    resource_id,
    standard_durations,
)
from scripts.synthetic_pack import make_pack, stage_synthetic

POLYGON = "POLYGON ((140 -30,140.01 -30,140.01 -30.01,140 -30.01,140 -30))"


def make_registry(tmp_path: Path, *, missing: bool = False, shifted: bool = False) -> RegistrySet:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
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

    for kind in TableKind:
        identifier = resource_id(kind)
        path = f"resources/{kind.value}.json"
        payload = {
            "table_kind": kind.value,
            "interpolation": "linear-area",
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
        add_resource(identifier, path, TABLE_SCHEMA, "mm", "json")
        manifest["files"][path] = file_digest(staged / path)

    for identifier, units, values in (
        (ANNUAL_EPW_ID, "mm", (30, 50, 70, 90)),
        (WINTER_EPW_ID, "mm", (41.15, 41.15, 41.15, 41.15)),
        (DAF_ID, "dimensionless", (0.8, 0.8, 0.8, 0.8)),
        (TAF_ID, "dimensionless", (1.0, 1.0, 1.5, 1.5)),
    ):
        path = f"resources/{identifier}.tif"
        item = add_resource(identifier, path, GRID_SCHEMA, units, "geotiff")
        item["crs"] = "EPSG:4326"
        grid = np.array(values, dtype=np.float64).reshape(2, 2)
        if identifier == DAF_ID and missing:
            grid[0, 0] = -9999
        # Shift one grid by less than the distance from a centre to the polygon boundary.
        # A slightly larger grid extent keeps the polygon covered while changing the affine.
        if identifier == DAF_ID and shifted:
            grid = np.full((3, 3), 0.8, dtype=np.float64)
            origin = from_origin(139.999, -29.999, 0.005, 0.005)
        else:
            origin = from_origin(140, -30, 0.005, 0.005)
        with rasterio.open(
            staged / path,
            "w",
            driver="GTiff",
            width=grid.shape[1],
            height=grid.shape[0],
            count=1,
            dtype="float64",
            crs="EPSG:4326",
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
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    return RegistrySet((Registry(root, trusted, allow_synthetic=True),))


def test_native_and_manual_results(tmp_path: Path) -> None:
    registries = make_registry(tmp_path)
    annual = calculate_from_registry(registries, TableKind.COASTAL_ANNUAL, 1, wkt=POLYGON, crs="EPSG:4326")
    assert annual.preliminary.factors.maf == pytest.approx(0.5)
    assert annual.preliminary.depths[0].adjusted_mm == pytest.approx(100)
    assert annual.preliminary.depths[0].preliminary_rounded_mm == 100
    assert len(annual.preliminary.depths) == 6
    assert tuple(grid.centre_count for grid in annual.grid_means) == (4, 4, 4)
    assert tuple(grid.resource.resource_id for grid in annual.grid_means) == (ANNUAL_EPW_ID, DAF_ID, TAF_ID)
    assert annual.table_reference.resource_id == resource_id(TableKind.COASTAL_ANNUAL)
    winter = calculate_from_registry(registries, TableKind.SWWA_WINTER, 1, wkt=POLYGON, crs="EPSG:4326")
    assert winter.preliminary.factors.maf == pytest.approx(0.5)
    assert winter.grid_means[0].resource.resource_id == WINTER_EPW_ID
    assert len(winter.preliminary.depths) == 5
    manual = CatchmentFactors(60, SeasonKind.ANNUAL, 0.8, 1.25, "test", "test", "test", "manual comparison")
    explicit = calculate_with_manual_factors(registries, TableKind.COASTAL_ANNUAL, 1, manual)
    assert explicit.preliminary.depths == annual.preliminary.depths
    assert explicit.grid_means == ()


def test_no_point_refusal(tmp_path: Path) -> None:
    registries = make_registry(tmp_path)
    polygon = "POLYGON ((140 -30,140.001 -30,140.001 -30.001,140 -30.001,140 -30))"
    with pytest.raises(RasterCoverageError, match="No native"):
        calculate_from_registry(registries, TableKind.INLAND_ANNUAL, 1, wkt=polygon, crs="EPSG:4326")


def test_nodata_refusal(tmp_path: Path) -> None:
    registries = make_registry(tmp_path, missing=True)
    with pytest.raises(RasterCoverageError):
        calculate_from_registry(registries, TableKind.INLAND_ANNUAL, 1, wkt=POLYGON, crs="EPSG:4326")


def test_grid_alignment_refusal(tmp_path: Path) -> None:
    registries = make_registry(tmp_path, shifted=True)
    with pytest.raises(ValueError, match="identical native geometry"):
        calculate_from_registry(registries, TableKind.INLAND_ANNUAL, 1, wkt=POLYGON, crs="EPSG:4326")
