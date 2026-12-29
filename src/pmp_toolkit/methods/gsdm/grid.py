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
from .spatial import SPATIAL_ABS_TOL, SPATIAL_REL_TOL, GsdmSpatialResult, require_closure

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

    @property
    def bands(self) -> dict[str, NDArray[np.float64]]:
        """Return the original arrays in the published seven-band order."""
        return {
            "full_area_km2": self.full_area_km2,
            "covered_area_km2": self.covered_area_km2,
            "raw_volume_mm_km2": self.raw_volume_mm_km2,
            "gross_volume_mm_km2": self.gross_volume_mm_km2,
            "raw_depth_mm": self.raw_depth_mm,
            "gross_depth_mm": self.gross_depth_mm,
            "full_cell_gross_depth_mm": self.full_cell_gross_depth_mm,
        }

    def validate(self, spatial: GsdmSpatialResult) -> None:
        """Check every cell and the parent totals without repeating the geometric overlay."""
        if self.duration_s != spatial.estimate.inputs.duration_s:
            raise GsdmError("Grid duration differs from the spatial result")
        if (
            self.normalisation_factor != spatial.normalisation_factor
            or self.climate_factor != spatial.scaling.climate_factor
        ):
            raise GsdmError("Grid scaling differs from the spatial result")
        expected_crs = spatial.output.crs_wkt if self.spec.crs is None else self.spec.crs
        if validated_crs(self.crs_wkt) != validated_crs(expected_crs):
            raise GsdmError("Grid specification and receipt CRS differ")

        shape = (self.spec.height, self.spec.width)
        if any(
            np.ma.isMaskedArray(band) or band.dtype != np.float64 or band.shape != shape for band in self.bands.values()
        ):
            raise GsdmError("Grid arrays require the canonical float64 shape")
        full, covered = self.full_area_km2, self.covered_area_km2
        raw, gross = self.raw_volume_mm_km2, self.gross_volume_mm_km2
        if any(not np.isfinite(band).all() or (band < 0).any() for band in (full, covered, raw, gross)):
            raise GsdmError("Grid areas and volumes must be finite and nonnegative")
        if (full <= 0).any():
            raise GsdmError("Full grid cell area must be positive")
        _require_cell_closure(np.maximum(covered, full), full, "covered area limit")
        outside = covered == 0
        if (raw[outside] != 0).any() or (gross[outside] != 0).any():
            raise GsdmError("Outside-catchment volume must be zero")

        with np.errstate(over="ignore", invalid="ignore"):
            for name, depths, areas, volumes in (
                ("raw volume", self.raw_depth_mm, covered, raw),
                ("gross volume", self.gross_depth_mm, covered, gross),
                ("full-cell gross volume", self.full_cell_gross_depth_mm, full, gross),
            ):
                if not np.isnan(depths[outside]).all():
                    raise GsdmError("Outside-catchment depths must retain the canonical NoData mask")
                if not np.isfinite(depths[~outside]).all() or (depths[~outside] < 0).any():
                    raise GsdmError("Covered grid depths must be finite and nonnegative")
                _require_cell_closure(np.where(outside, 0.0, depths) * areas, volumes, name)
            _require_cell_closure(raw * self.normalisation_factor * self.climate_factor, gross, "gross scaling")
        require_closure(float(np.sum(covered)), spatial.area_km2, "Grid covered area")
        require_closure(float(np.sum(raw)), spatial.raw_volume_mm_km2, "Grid raw volume")
        require_closure(float(np.sum(gross)), spatial.gross_volume_mm_km2, "Grid gross volume")


def _require_cell_closure(actual: NDArray[np.float64], expected: NDArray[np.float64], name: str) -> None:
    """Apply the spatial math.isclose criterion elementwise and identify the first error."""
    tolerance = np.maximum(SPATIAL_ABS_TOL, SPATIAL_REL_TOL * np.maximum(actual, expected))
    failed = ~np.isfinite(actual) | (np.abs(actual - expected) > tolerance)
    if failed.any():
        row, col = np.argwhere(failed)[0]
        raise GsdmError(
            f"Grid cell ({row}, {col}) fails {name} check ({actual[row, col]!s} versus {expected[row, col]!s})"
        )


def grid_rainfall(result: GsdmSpatialResult, spec: GridSpec) -> GriddedRainfall:
    """Integrate GSDM ring rainfall over a north-up grid.

    Parameters
    ----------
    result : GsdmSpatialResult
        Canonical parent spatial depth and ring geometries.
    spec : GridSpec
        Explicit alignment, extent and resolution in grid CRS axis units.

    Returns
    -------
    GriddedRainfall
        Float64 area, volume and depth arrays with the northernmost row first.

    Notes
    -----
    Calculate cell intersections with the canonical ring polygons and
    verify area and volume closure. Outside-catchment cells have NaN
    depths and zero covered area and volume.
    """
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
    if fsum(coverage_errors) > max(SPATIAL_ABS_TOL, SPATIAL_REL_TOL * result.area_km2):
        raise GsdmError("grid cell ring coverage does not close")
    union = shapely.union_all(clipped)
    require_closure(union.area * area_factor, result.area_km2, "grid coverage")
    require_closure(float(np.sum(covered)), union.area * area_factor, "grid nonoverlap")
    for totals, ring, area in zip(per_ring, result.rings, result.physical_ring_areas_km2, strict=True):
        require_closure(fsum(totals), area, f"grid coverage of {ring.ellipse_id}")
    for values in (full, covered, raw, gross, raw_depth, gross_depth, equivalent):
        values.setflags(write=False)
    grid = GriddedRainfall(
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
    grid.validate(result)
    return grid
