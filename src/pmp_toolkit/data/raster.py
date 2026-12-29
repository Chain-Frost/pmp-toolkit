"""Native raster centre sampling; no resampling or area weighting."""

# Rasterio and Shapely do not provide complete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from hashlib import sha256
from math import ceil, floor, fsum, isfinite
from pathlib import Path
from typing import TYPE_CHECKING
from warnings import catch_warnings, simplefilter

from pmp_toolkit.core.models import ResourceReference

from .contract import PackError, Resource
from .registry import Registry, RegistrySet

if TYPE_CHECKING:
    from rasterio.io import DatasetReader


@dataclass(frozen=True, slots=True)
class NativePointMean:
    """Native raster sampling result with selected and valid centre counts."""

    resource: ResourceReference
    crs: str
    centre_count: int
    valid_count: int
    nodata_count: int
    invalid_count: int
    mean: float
    geometry_wkb_sha256: str
    catchment_bounds: tuple[float, float, float, float]
    raster_bounds: tuple[float, float, float, float]
    raster_shape: tuple[int, int]
    affine: tuple[float, ...]
    dtype: str
    nodata: float | None
    mask_flags: tuple[str, ...]
    coverage: str = "complete extent and selected-cell coverage"
    geometry_encoding: str = "2D little-endian WKB"
    boundary_rule: str = "covers (including polygon and hole boundaries)"
    aggregation: str = "arithmetic mean of enclosed native grid centres"


class RasterCoverageError(PackError):
    """A native-point estimate is unavailable; no partial mean is returned."""

    def __init__(self, message: str, *, centres: int = 0, nodata: int = 0, invalid: int = 0) -> None:
        super().__init__(message)
        self.centre_count = centres
        self.nodata_count = nodata
        self.invalid_count = invalid
        self.valid_count = centres - nodata - invalid


def native_point_mean(registry: Registry, resource_id: str, schema: str, *, wkt: str, crs: str) -> NativePointMean:
    """Extract native centres in a validated polygon already in the raster CRS.

    Parameters
    ----------
    registry : Registry
        Installed profile containing the raster.
    resource_id : str
        Identifier of the prepared GeoTIFF.
    schema : str
        Required resource schema.
    wkt : str
        Polygon in the native grid coordinate system.
    crs : str
        Coordinate reference system of the polygon.

    Returns
    -------
    NativePointMean
        Arithmetic mean in source units with centre counts and provenance.

    Notes
    -----
    Boundary centres are included and hole interiors are excluded. Refuse incomplete
    coverage, missing centres, selected masked or nonfinite cells. No reprojection.
    """
    return native_point_means(registry, (resource_id,), schema, wkt=wkt, crs=crs)[resource_id]


def native_point_means(
    registry: Registry, resource_ids: tuple[str, ...], schema: str, *, wkt: str, crs: str
) -> dict[str, NativePointMean]:
    """Read a related set of grids under one profile verification boundary."""
    with registry.file_resources(resource_ids, schema, "geotiff") as files:
        return {
            identifier: _sample_grid(path, item, registry.reference(identifier), wkts=(wkt,), crs=crs)[0]
            for identifier, (path, item) in files.items()
        }


def native_factor_means(
    registries: RegistrySet,
    units: Mapping[str, str],
    schema: str,
    *,
    wkt: str,
    crs: str,
    required_crs: str | None = None,
) -> dict[str, NativePointMean]:
    """Resolve factor grids by profile and preserve each grid's native sampling receipt."""
    grouped: dict[Registry, list[str]] = {}
    for identifier, expected in units.items():
        registry = registries.resolve(identifier)
        item = registry.metadata(identifier)
        if item["units"] != expected or (required_crs is not None and item.get("crs") != required_crs):
            raise ValueError(f"Unexpected units or CRS for {identifier}")
        grouped.setdefault(registry, []).append(identifier)
    receipts: dict[str, NativePointMean] = {}
    for registry, identifiers in grouped.items():
        receipts.update(native_point_means(registry, tuple(identifiers), schema, wkt=wkt, crs=crs))
    return receipts


def native_polygon_means(
    registry: Registry, resource_id: str, schema: str, *, wkts: tuple[str, ...], crs: str
) -> tuple[NativePointMean, ...]:
    """Sample polygons independently in input order, opening the verified grid once."""
    if not wkts:
        raise ValueError("Supply at least one polygon")
    with registry.file_resource(resource_id, schema, "geotiff") as (path, item):
        return _sample_grid(path, item, registry.reference(resource_id), wkts=wkts, crs=crs)


def _sample_grid(
    path: Path, item: Resource, reference: ResourceReference, *, wkts: tuple[str, ...], crs: str
) -> tuple[NativePointMean, ...]:
    try:
        import numpy as np
        import rasterio
        from rasterio.crs import CRS
    except ImportError as exc:
        raise PackError("Install pmp-toolkit[gis] to access prepared rasters") from exc

    with (
        rasterio.Env(GDAL_PAM_ENABLED="NO", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", PROJ_NETWORK="OFF"),
        catch_warnings(),
    ):
        simplefilter("error")
        with rasterio.open(path, "r") as dataset:
            if dataset.driver != "GTiff" or dataset.count != 1 or dataset.crs is None:
                raise PackError("Expected a single-band georeferenced GeoTIFF")
            native_crs = item.get("crs")
            if native_crs is None or dataset.crs != CRS.from_user_input(crs):
                raise PackError("Geometry, manifest and raster CRS must agree")
            if dataset.crs != CRS.from_user_input(native_crs):
                raise PackError("Geometry, manifest and raster CRS must agree")
            transform = dataset.transform
            if transform.b != 0 or transform.d != 0 or transform.a <= 0 or transform.e >= 0:
                raise PackError("Only north-up, unrotated native grids are supported")
            if not all(isfinite(value) for value in tuple(transform)):
                raise PackError("Invalid raster affine transform")
            if dataset.scales != (1.0,) or dataset.offsets != (0.0,):
                raise PackError("Scaled or offset raster bands require separate qualification")
            dtype = np.dtype(dataset.dtypes[0])
            if not (dtype.kind == "f" and dtype.itemsize <= 8 or dtype.kind in "iu" and dtype.itemsize <= 4):
                raise PackError("Raster data type cannot be safely converted to float64")
            return tuple(_sample_polygon(dataset, reference, wkt) for wkt in wkts)


def _sample_polygon(dataset: DatasetReader, reference: ResourceReference, wkt: str) -> NativePointMean:
    try:
        import numpy as np
        import shapely
        from shapely.geometry import box
    except ImportError as exc:
        raise PackError("Install pmp-toolkit[gis] to access prepared rasters") from exc

    geometry = shapely.from_wkt(wkt)
    if (
        geometry.geom_type not in {"Polygon", "MultiPolygon"}
        or geometry.is_empty
        or not geometry.is_valid
        or geometry.has_z
        or geometry.has_m
        or not np.isfinite(shapely.get_coordinates(geometry)).all()
    ):
        raise PackError("Expected a valid finite nonempty two-dimensional polygon or multipolygon")
    minx, miny, maxx, maxy = (float(value) for value in geometry.bounds)
    bounds = (minx, miny, maxx, maxy)
    geometry_hash = sha256(shapely.to_wkb(geometry, byte_order=1, output_dimension=2)).hexdigest()
    shapely.prepare(geometry)
    transform = dataset.transform
    if not box(*dataset.bounds).covers(geometry):
        raise RasterCoverageError("Catchment extends outside native raster coverage")
    # The validated north-up transform has an explicit diagonal inverse.
    c0, r0 = (minx - transform.c) / transform.a, (maxy - transform.f) / transform.e
    c1, r1 = (maxx - transform.c) / transform.a, (miny - transform.f) / transform.e
    # Expand conservatively to accommodate floating-point edge rounding.
    left = max(0, floor(c0) - 1)
    right = min(dataset.width, ceil(c1) + 1)
    top = max(0, floor(r0) - 1)
    bottom = min(dataset.height, ceil(r1) + 1)
    count = 0
    nodata = 0
    invalid = 0

    def selected_values() -> Iterator[float]:
        nonlocal count, nodata, invalid
        # Bounded native windows; do not allocate the whole catchment raster.
        for row in range(top, bottom, 128):
            height = min(128, bottom - row)
            y = transform.f + (np.arange(row, row + height, dtype=np.float64) + 0.5) * transform.e
            for start in range(left, right, 2048):
                width = min(2048, right - start)
                x = transform.c + (np.arange(start, start + width, dtype=np.float64) + 0.5) * transform.a
                enclosed = shapely.intersects_xy(geometry, x[None, :], y[:, None])
                count += int(np.count_nonzero(enclosed))
                if not enclosed.any():
                    continue
                window = ((row, row + height), (start, start + width))
                values = dataset.read(1, window=window, masked=True)
                mask = np.ma.getmaskarray(values)
                nodata += int(np.count_nonzero(enclosed & mask))
                selected = np.asarray(values.data)[enclosed & ~mask]
                finite = np.isfinite(selected)
                invalid += int(np.count_nonzero(~finite))
                yield from (float(value) for value in selected[finite])

    try:
        total = fsum(selected_values())
    except OverflowError as exc:
        raise PackError("Native raster sum exceeds finite floating-point range") from exc
    if count == 0:
        raise RasterCoverageError("No native grid centres enclosed by catchment")
    if nodata or invalid:
        raise RasterCoverageError(
            f"Selected {nodata} masked and {invalid} nonfinite cells out of {count}",
            centres=count,
            nodata=nodata,
            invalid=invalid,
        )
    return NativePointMean(
        resource=reference,
        crs=dataset.crs.to_string(),
        centre_count=count,
        valid_count=count,
        nodata_count=0,
        invalid_count=0,
        mean=total / count,
        geometry_wkb_sha256=geometry_hash,
        catchment_bounds=bounds,
        raster_bounds=(
            dataset.bounds.left,
            dataset.bounds.bottom,
            dataset.bounds.right,
            dataset.bounds.top,
        ),
        raster_shape=(dataset.height, dataset.width),
        affine=tuple(float(value) for value in tuple(transform)[:6]),
        dtype=str(np.dtype(dataset.dtypes[0])),
        nodata=None if dataset.nodata is None else float(dataset.nodata),
        mask_flags=tuple(flag.name for flag in dataset.mask_flag_enums[0]),
    )
