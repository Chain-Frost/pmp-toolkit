"""Native raster centre sampling; no resampling or area weighting."""

# Rasterio's public API is not fully typed.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from collections.abc import Iterator
from dataclasses import dataclass
from math import ceil, floor, fsum, isfinite

from pmp_toolkit.core.models import ResourceReference

from .contract import PackError
from .registry import Registry


@dataclass(frozen=True, slots=True)
class NativePointMean:
    resource: ResourceReference
    crs: str
    centre_count: int
    valid_count: int
    nodata_count: int
    mean: float
    boundary_rule: str = "covers (including polygon boundaries)"
    aggregation: str = "arithmetic mean of enclosed native grid centres"


def native_point_mean(
    registry: Registry, resource_id: str, schema: str, *, wkt: str, crs: str
) -> NativePointMean:
    """Reject incomplete coverage, missing centres and selected invalid cells.

    Geometry must already be expressed in the native raster CRS.
    Polygon holes exclude their interiors; their boundaries are included.
    """
    try:
        import rasterio
        from rasterio.crs import CRS
        from rasterio.windows import Window
        from shapely import from_wkt
        from shapely.geometry import Point, box
        from shapely.prepared import prep
    except ImportError as exc:
        raise PackError("Install pmp-toolkit[spatial] to access prepared rasters") from exc

    geometry = from_wkt(wkt)
    if geometry.geom_type not in {"Polygon", "MultiPolygon"} or geometry.is_empty or not geometry.is_valid:
        raise PackError("Expected a valid nonempty polygon or multipolygon")
    if not all(isfinite(value) for value in geometry.bounds):
        raise PackError("Geometry bounds must be finite")
    prepared = prep(geometry)
    with registry.spatial_resource(resource_id, schema, "geotiff") as (path, item):
        with rasterio.Env(GDAL_PAM_ENABLED="NO", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
            with rasterio.open(path, "r") as dataset:
                if dataset.driver != "GTiff" or dataset.count != 1 or dataset.crs is None:
                    raise PackError("Expected a single-band georeferenced GeoTIFF")
                if dataset.crs != CRS.from_user_input(crs) or dataset.crs != CRS.from_user_input(item["crs"]):
                    raise PackError("Geometry, manifest and raster CRS must agree")
                transform = dataset.transform
                if transform.b != 0 or transform.d != 0 or transform.a <= 0 or transform.e >= 0:
                    raise PackError("Only north-up, unrotated native grids are supported")
                if not all(isfinite(value) for value in tuple(transform)):
                    raise PackError("Invalid raster affine transform")
                if dataset.scales != (1.0,) or dataset.offsets != (0.0,):
                    raise PackError("Scaled or offset raster bands require separate qualification")
                if not box(*dataset.bounds).covers(geometry):
                    raise PackError("Catchment extends outside native raster coverage")
                minx, miny, maxx, maxy = geometry.bounds
                c0, r0 = (~transform) * (minx, maxy)
                c1, r1 = (~transform) * (maxx, miny)
                # Expand conservatively to accommodate floating-point edge rounding.
                left = max(0, floor(c0) - 1)
                right = min(dataset.width, ceil(c1) + 1)
                top = max(0, floor(r0) - 1)
                bottom = min(dataset.height, ceil(r1) + 1)
                count = 0
                invalid = 0

                def selected_values() -> Iterator[float]:
                    nonlocal count, invalid
                    for row in range(top, bottom):
                        for start in range(left, right, 4096):
                            width = min(4096, right - start)
                            values = dataset.read(1, window=Window(start, row, width, 1), masked=True)
                            for offset in range(width):
                                x, y = transform * (start + offset + 0.5, row + 0.5)
                                if not prepared.covers(Point(x, y)):
                                    continue
                                count += 1
                                mask = values.mask
                                if bool(mask[0, offset]) if mask.ndim else bool(mask):
                                    invalid += 1
                                    continue
                                value = float(values[0, offset])
                                if not isfinite(value):
                                    invalid += 1
                                    continue
                                yield value

                total = fsum(selected_values())
                if count == 0:
                    raise PackError("No native grid centres enclosed by catchment")
                if invalid:
                    raise PackError(f"Selected {invalid} invalid or NoData cells out of {count}")
                return NativePointMean(
                    registry.reference(resource_id), dataset.crs.to_string(), count, count, 0, total / count
                )
