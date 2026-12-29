"""Prepared spatial resources, with independent centre-selection expectations."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
from fractions import Fraction
from pathlib import Path

import numpy as np
import pyogrio
import pytest
import rasterio
import shapely
from pyogrio.raw import write
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from shapely.geometry import MultiPolygon, Polygon, box, mapping

from pmp_toolkit.data.contract import PackError, TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.raster import NativePointMean, RasterCoverageError, native_point_mean
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.data.vector import read_vector
from pmp_toolkit.methods.gsdm.engine import ANNUAL_EPW_ID, NATIVE_GRID_SCHEMA, MoistureRoute, annual_moisture
from scripts.synthetic_pack import DATASET, make_pack, stage_synthetic


def spatial_registry(
    tmp_path: Path,
    *,
    kind: str = "geotiff",
    nodata: bool = False,
    annual_epw: bool = False,
    grid: np.ndarray[tuple[int, int], np.dtype[np.float64]] | None = None,
    transform: Affine = Affine(1, 0, 140, 0, -1, -30),
    mask: np.ndarray[tuple[int, int], np.dtype[np.uint8]] | None = None,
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
        if grid is None:
            grid = np.arange(1, 17, dtype=np.float64).reshape(4, 4)
        if nodata:
            grid[1, 1] = -9999
        with (
            rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True),
            rasterio.open(
                staged / item["path"],
                "w",
                driver="GTiff",
                width=grid.shape[1],
                height=grid.shape[0],
                count=1,
                dtype="float64",
                crs="EPSG:4283",
                transform=transform,
                nodata=-9999,
                compress="deflate",
            ) as dataset,
        ):
            dataset.write(grid, 1)
            if mask is not None:
                dataset.write_mask(mask)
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
            [np.array(["first", "second"], dtype=object), np.array([2**53 + 1, 2**53 + 3], dtype=np.int64)],
            ["name", "code"],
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
        transform=Affine(1, 0, 140, 0, -1, -30),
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


@pytest.mark.parametrize("selected_defect", [None, "masked", "nonfinite"])
def test_native_multiple_windows_and_float64(tmp_path: Path, selected_defect: str | None) -> None:
    step = 1 / 64
    grid = np.zeros((132, 2056), dtype=np.float64)
    mask = np.full(grid.shape, 255, dtype=np.uint8)

    def centre(row: int, col: int) -> tuple[float, float]:
        return 140 + (col + 0.5) * step, -30 - (row + 0.5) * step

    def rectangle(top: int, left: int, bottom: int, right: int) -> Polygon:
        west, north = centre(top, left)
        east, south = centre(bottom, right)
        return box(west, south, east, north)

    # This polygon crosses both read-window axes. The centre-only hole interior
    # is excluded, while all eight centres on its edges and corners are covered.
    shell = rectangle(126, 2046, 130, 2050)
    hole = rectangle(127, 2047, 129, 2049)
    geometry = MultiPolygon(
        [rectangle(0, 0, 1, 1), rectangle(129, 0, 130, 1), Polygon(shell.exterior, [hole.exterior])]
    )
    rows_cols = [(row, col) for row in (0, 1, 129, 130) for col in (0, 1)]
    rows_cols.extend((row, col) for row in range(126, 131) for col in range(2046, 2051) if (row, col) != (128, 2048))
    expected = [1 + i * 2.0**-40 for i in range(len(rows_cols))]
    expected[0], expected[-1] = 2.0**54, -(2.0**54)
    for (row, col), value in zip(rows_cols, expected, strict=True):
        grid[row, col] = value
    grid[128, 2048] = np.inf  # Masked hole interior has no bearing on coverage or mean.
    mask[128, 2048] = 0
    if selected_defect == "masked":
        mask[130, 2050] = 0
    elif selected_defect == "nonfinite":
        grid[130, 2050] = np.nan
    registry = spatial_registry(tmp_path, grid=grid, transform=Affine(step, 0, 140, 0, -step, -30), mask=mask)
    if selected_defect is not None:
        with pytest.raises(RasterCoverageError) as error:
            grid_mean(registry, geometry.wkt)
        assert error.value.centre_count == 32
        assert error.value.valid_count == 31
        assert error.value.nodata_count == (selected_defect == "masked")
        assert error.value.invalid_count == (selected_defect == "nonfinite")
        return

    result = grid_mean(registry, geometry.wkt)
    exact = float(sum(Fraction(value) for value in expected) / len(expected))
    assert result.centre_count == result.valid_count == 32
    assert result.mean == exact
    assert result.mean != float(sum(Fraction(float(np.float32(value))) for value in expected) / len(expected))
    assert result.mask_flags == ("per_dataset",)
    assert result.dtype == "float64"


def test_prepared_geopackage(tmp_path: Path) -> None:
    registry = spatial_registry(tmp_path, kind="gpkg")
    layer = read_vector(registry, DATASET, "synthetic.vector-v1", fields=("code", "name"))
    assert layer.layer == "limits"
    assert layer.fields == ("code", "name")
    assert [feature.fid for feature in layer.features] == [1, 2]
    assert [feature.attributes for feature in layer.features] == [(2**53 + 1, "first"), (2**53 + 3, "second")]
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


def test_native_grid_preserves_gdal_order_and_pixel_origin(tmp_path: Path) -> None:
    transform = Affine(0.25, 0, 140, 0, -0.5, -30)
    registry = spatial_registry(tmp_path, transform=transform)
    result = grid_mean(registry, box(140, -30.5, 140.25, -30).wkt)
    assert result.centre_count == 1 and result.mean == 1
    assert Affine(*result.affine).to_gdal() == (140, 0.25, 0, -30, 0, -0.5)
    assert result.raster_bounds == (140, -32, 141, -30)
    assert result.crs == "EPSG:4283"
    assert result.nodata == -9999


@pytest.mark.parametrize("transform", [Affine(1, 0.1, 140, 0, -1, -30), Affine(1, 0, 140, 0, 1, -34)])
def test_native_grid_rejects_shear_and_south_up(tmp_path: Path, transform: Affine) -> None:
    registry = spatial_registry(tmp_path, transform=transform)
    with pytest.raises(PackError, match="north-up"):
        grid_mean(registry, box(140, -31, 141, -30).wkt)
