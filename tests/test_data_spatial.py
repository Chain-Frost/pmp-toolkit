"""Prepared spatial resources, with independent centre-selection expectations."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
from pathlib import Path

import numpy as np
import pyogrio
import pytest
import rasterio
import shapely
from pyogrio.raw import write
from rasterio.features import geometry_mask
from rasterio.transform import from_origin
from shapely.geometry import mapping

from pmp_toolkit.data.contract import PackError, TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.raster import NativePointMean, RasterCoverageError, native_point_mean
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.data.vector import read_vector
from pmp_toolkit.methods.gsdm.engine import ANNUAL_EPW_ID, NATIVE_GRID_SCHEMA, MoistureRoute, annual_moisture
from scripts.synthetic_pack import DATASET, make_pack, stage_synthetic


def spatial_registry(
    tmp_path: Path, *, kind: str = "geotiff", nodata: bool = False, annual_epw: bool = False
) -> Registry:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    old = item["path"]
    (staged / old).unlink()
    del manifest["files"][old]
    item["crs"] = "EPSG:4283"
    if kind == "geotiff":
        item["path"] = "resources/grid.tif"
        item["format"] = "geotiff"
        item["schema"] = NATIVE_GRID_SCHEMA if annual_epw else "synthetic.grid-v1"
        if annual_epw:
            item["id"] = ANNUAL_EPW_ID
            item["units"] = "mm"
        grid = np.arange(1, 17, dtype=np.float64).reshape(4, 4)
        if nodata:
            grid[1, 1] = -9999
        with rasterio.open(
            staged / item["path"],
            "w",
            driver="GTiff",
            width=4,
            height=4,
            count=1,
            dtype="float64",
            crs=item["crs"],
            transform=from_origin(140, -30, 1, 1),
            nodata=-9999,
            compress="deflate",
        ) as dataset:
            dataset.write(grid, 1)
    else:
        item["path"] = "resources/limits.gpkg"
        item["format"] = "gpkg"
        item["schema"] = "synthetic.vector-v1"
        item["layer"] = "limits"
        geometries = shapely.to_wkb(
            shapely.from_wkt(["LINESTRING (140 -30, 141 -31)", "LINESTRING (142 -32, 143 -33)"])
        )
        write(
            staged / item["path"],
            geometries,
            [np.array(["first", "second"], dtype=object)],
            ["name"],
            layer="limits",
            driver="GPKG",
            geometry_type="LineString",
            crs="EPSG:4283",
        )
        # Ensure the layer is a closed snapshot before hashing.
        assert pyogrio.read_info(staged / item["path"], layer="limits")["features"] == 2
    manifest["files"][item["path"]] = file_digest(staged / item["path"])
    manifest_path.write_bytes(json_bytes(manifest))
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    return Registry(root, trusted, allow_synthetic=True)


def grid_mean(registry: Registry, wkt: str, crs: str = "EPSG:4283") -> NativePointMean:
    return native_point_mean(registry, DATASET, "synthetic.grid-v1", wkt=wkt, crs=crs)


def test_native_exact_centres_and_independent_mask(tmp_path: Path) -> None:
    registry = spatial_registry(tmp_path)
    # Four centres: 1,2,5,6. Edges lie between centres.
    polygon = "POLYGON ((140 -30,142 -30,142 -32,140 -32,140 -30))"
    result = grid_mean(registry, polygon)
    mask = geometry_mask(
        [mapping(shapely.from_wkt(polygon))],
        out_shape=(4, 4),
        transform=from_origin(140, -30, 1, 1),
        invert=True,
        all_touched=False,
    )
    expected = np.arange(1, 17).reshape(4, 4)[mask]
    assert result.centre_count == result.valid_count == len(expected) == 4
    assert result.mean == float(expected.mean()) == 3.5
    assert result.nodata_count == result.invalid_count == 0
    assert result.raster_shape == (4, 4)
    assert result.dtype == "float64"
    assert result.resource == registry.reference(DATASET)
    assert len(result.geometry_wkb_sha256) == 64
    # All four centres lie on the exact polygon boundary.
    boundary = "POLYGON ((140.5 -30.5,141.5 -30.5,141.5 -31.5,140.5 -31.5,140.5 -30.5))"
    assert grid_mean(registry, boundary).mean == 3.5


def test_hole_and_multipart(tmp_path: Path) -> None:
    registry = spatial_registry(tmp_path)
    hole = "POLYGON ((140 -30,144 -30,144 -34,140 -34,140 -30),(141 -31,142 -31,142 -32,141 -32,141 -31))"
    result = grid_mean(registry, hole)
    assert result.centre_count == 15
    assert result.mean == pytest.approx((sum(range(1, 17)) - 6) / 15)
    multi = "MULTIPOLYGON (((140 -30,141 -30,141 -31,140 -31,140 -30)),((143 -33,144 -33,144 -34,143 -34,143 -33)))"
    result = grid_mean(registry, multi)
    assert result.centre_count == 2
    assert result.mean == 8.5


def test_no_point_partial_crs_and_mask(tmp_path: Path) -> None:
    registry = spatial_registry(tmp_path, nodata=True)
    with pytest.raises(RasterCoverageError, match="No native"):
        grid_mean(registry, "POLYGON ((140 -30,140.1 -30,140.1 -30.1,140 -30.1,140 -30))")
    with pytest.raises(RasterCoverageError, match="outside"):
        grid_mean(registry, "POLYGON ((139 -30,141 -30,141 -31,139 -31,139 -30))")
    polygon = "POLYGON ((140 -30,142 -30,142 -32,140 -32,140 -30))"
    with pytest.raises(PackError, match="CRS"):
        grid_mean(registry, polygon, crs="EPSG:3857")
    with pytest.raises(RasterCoverageError) as error:
        grid_mean(registry, polygon)
    assert (error.value.centre_count, error.value.valid_count, error.value.nodata_count) == (4, 3, 1)


def test_prepared_geopackage(tmp_path: Path) -> None:
    registry = spatial_registry(tmp_path, kind="gpkg")
    layer = read_vector(registry, DATASET, "synthetic.vector-v1", fields=("name",))
    assert layer.layer == "limits"
    assert layer.fields == ("name",)
    assert [feature.attributes for feature in layer.features] == [("first",), ("second",)]
    assert shapely.from_wkb(layer.features[0].wkb).equals(shapely.from_wkt("LINESTRING (140 -30, 141 -31)"))
    with pytest.raises(PackError, match="not present"):
        read_vector(registry, DATASET, "synthetic.vector-v1", fields=("missing",))


def test_gsdm_annual_native_moisture(tmp_path: Path) -> None:
    registry = spatial_registry(tmp_path, annual_epw=True)
    polygon = "POLYGON ((140 -30,142 -30,142 -32,140 -32,140 -30))"
    result = annual_moisture(registry, wkt=polygon, crs="EPSG:4283")
    assert result.route is MoistureRoute.ANNUAL_NATIVE
    assert result.epw_mm == 3.5
    assert result.raw_factor == pytest.approx(3.5 / 104.5)
    assert result.native_mean is not None
    assert result.native_mean.centre_count == 4
    assert result.native_mean.resource == registry.reference(ANNUAL_EPW_ID)
    assert result.native_mean.crs == "EPSG:4283"
    with pytest.raises(PackError, match="CRS"):
        annual_moisture(registry, wkt=polygon, crs="EPSG:4326")
    with pytest.raises(RasterCoverageError, match="No native"):
        annual_moisture(
            registry,
            wkt="POLYGON ((140 -30,140.1 -30,140.1 -30.1,140 -30.1,140 -30))",
            crs="EPSG:4283",
        )
