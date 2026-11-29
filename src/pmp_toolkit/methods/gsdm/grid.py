"""Mass-conserving north-up grid receipts using the canonical GSDM annuli."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass
from math import fsum

import numpy as np
import shapely
from numpy.typing import NDArray
from shapely.geometry import box
from shapely.geometry.base import BaseGeometry

from pmp_toolkit.gis.catchments import reproject_polygon, validated_crs

from .dda import GsdmError, finite_number, positive_number
from .spatial import GsdmSpatialResult, require_closure

_MAX_CELLS = 100_000


@dataclass(frozen=True, slots=True)
class GridSpec:
    """Explicit north-up extent/alignment; resolution uses the selected CRS axis units."""

    west: float
    north: float
    x_resolution: float
    y_resolution: float
    width: int
    height: int
    crs: str | None = None

    def __post_init__(self) -> None:
        finite_number(self.west, "grid west")
        finite_number(self.north, "grid north")
        positive_number(self.x_resolution, "grid x resolution")
        positive_number(self.y_resolution, "grid y resolution")
        if type(self.width) is not int or type(self.height) is not int or self.width <= 0 or self.height <= 0:
            raise GsdmError("grid dimensions must be positive integers")
        if self.width * self.height > _MAX_CELLS:
            raise GsdmError("grid exceeds the provisional cell budget")
        finite_number(self.west + self.width * self.x_resolution, "grid east")
        finite_number(self.north - self.height * self.y_resolution, "grid south")
        if self.crs is not None:
            validated_crs(self.crs)


@dataclass(frozen=True, slots=True, eq=False)
class GriddedRainfall:
    """Depths in mm and physical volumes in mm km²; row 0 is northernmost.

    Outside-catchment depths are NaN, with zero covered area and volume.
    The clipped depth is the average on the wetted cell portion. The
    full-cell equivalent is the conservative depth if applied to the whole
    cell. Consumers must choose the appropriate interpretation explicitly.
    """

    spec: GridSpec
    crs_wkt: str
    duration_s: int
    full_area_km2: NDArray[np.float64]
    covered_area_km2: NDArray[np.float64]
    raw_volume_mm_km2: NDArray[np.float64]
    gross_volume_mm_km2: NDArray[np.float64]
    raw_depth_mm: NDArray[np.float64]
    gross_depth_mm: NDArray[np.float64]
    full_cell_gross_depth_mm: NDArray[np.float64]
    normalisation_factor: float
    climate_factor: float


def grid_rainfall(result: GsdmSpatialResult, spec: GridSpec) -> GriddedRainfall:
    """Integrate the canonical ring geometries over the requested grid, not pixel centres."""
    crs = validated_crs(result.output.crs_wkt if spec.crs is None else spec.crs)
    frame = validated_crs(result.fit.frame_crs_wkt)
    parent = result.fit.catchment_polygon
    area_factor = result.fit.km2_per_square_unit
    shape = (spec.height, spec.width)
    full: NDArray[np.float64] = np.zeros(shape, dtype=np.float64)
    covered: NDArray[np.float64] = np.zeros(shape, dtype=np.float64)
    raw: NDArray[np.float64] = np.zeros(shape, dtype=np.float64)
    gross: NDArray[np.float64] = np.zeros(shape, dtype=np.float64)
    raw_depth: NDArray[np.float64] = np.full(shape, np.nan, dtype=np.float64)
    gross_depth: NDArray[np.float64] = np.full(shape, np.nan, dtype=np.float64)
    equivalent: NDArray[np.float64] = np.full(shape, np.nan, dtype=np.float64)
    clipped: list[BaseGeometry] = []
    coverage_errors: list[float] = []
    per_ring: list[list[float]] = [[] for _ in result.rings]
    physical_depths = result.physical_ring_depths_mm
    for row in range(spec.height):
        top = spec.north - row * spec.y_resolution
        bottom = spec.north - (row + 1) * spec.y_resolution
        for col in range(spec.width):
            left = spec.west + col * spec.x_resolution
            right = spec.west + (col + 1) * spec.x_resolution
            if left >= right or bottom >= top:
                raise GsdmError("grid cell coordinates collapse in binary64")
            cell = reproject_polygon(box(left, bottom, right, top), crs, frame, densify=True)
            full_area = positive_number(cell.area * area_factor, "full cell area")
            full[row, col] = full_area
            portion = parent.intersection(cell)
            parent_area = portion.area * area_factor
            if parent_area > 0:
                clipped.append(portion)
            # Rings are already clipped to the catchment. Avoid intersecting
            # the same parent boundary twice, which can lose tiny slivers.
            parts = tuple(cell.intersection(ring).area * area_factor for ring in result.ring_geometries)
            area = fsum(parts)
            coverage_errors.append(abs(area - parent_area))
            if area == 0:
                continue
            for totals, part in zip(per_ring, parts, strict=True):
                totals.append(part)
            volume = fsum(part * (depth or 0.0) for part, depth in zip(parts, physical_depths, strict=True))
            normalised = finite_number(volume * result.normalisation_factor, "normalised grid volume")
            scaled = finite_number(normalised * result.scaling.climate_factor, "gross grid volume")
            finite_number(normalised / area, "normalised grid depth")
            covered[row, col] = area
            raw[row, col] = volume
            gross[row, col] = scaled
            raw_depth[row, col] = finite_number(volume / area, "raw grid depth")
            gross_depth[row, col] = finite_number(scaled / area, "gross grid depth")
            equivalent[row, col] = finite_number(scaled / full_area, "full-cell gross depth")

    # Check both gaps and double counting, rather than relying on cancellation
    # of signed area or volume residuals across the projected cells.
    if fsum(coverage_errors) > max(1e-12, 1e-9 * result.area_km2):
        raise GsdmError("grid cell ring coverage does not close")
    union = shapely.union_all(clipped)
    require_closure(union.area * area_factor, result.area_km2, "grid coverage")
    require_closure(float(np.sum(covered)), union.area * area_factor, "grid nonoverlap")
    for totals, ring, area in zip(per_ring, result.rings, result.physical_ring_areas_km2, strict=True):
        require_closure(fsum(totals), area, f"grid coverage of {ring.ellipse_id}")
    require_closure(float(np.sum(raw)), result.raw_volume_mm_km2, "raw grid volume")
    require_closure(float(np.sum(gross)), result.gross_volume_mm_km2, "gross grid volume")
    for values in (full, covered, raw, gross, raw_depth, gross_depth, equivalent):
        values.setflags(write=False)
    return GriddedRainfall(
        spec,
        crs.to_wkt(),
        result.estimate.inputs.duration_s,
        full,
        covered,
        raw,
        gross,
        raw_depth,
        gross_depth,
        equivalent,
        result.normalisation_factor,
        result.scaling.climate_factor,
    )
