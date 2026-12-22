"""Development-only stencil and weighted-area diagnostics, compared to the pair reference."""

from dataclasses import dataclass
from math import ceil, fsum, hypot, isfinite

from scripts.terrain_reference import ElevationGrid, FlagGrid, Index, MetricGrid, Relief, ReliefGrid

AreaGrid = tuple[tuple[float, ...], ...]


def _offsets(grid: MetricGrid, radius_m: float) -> list[Index]:
    if not isfinite(radius_m) or radius_m <= 0:
        raise ValueError("Distance must be positive and finite")

    # At most one beyond the longest possible in-grid offset is needed:
    # that also detects any missing exterior lattice point.
    row_ratio = radius_m / grid.dy_m
    col_ratio = radius_m / grid.dx_m
    rows = grid.rows if row_ratio >= grid.rows else ceil(row_ratio)
    columns = grid.columns if col_ratio >= grid.columns else ceil(col_ratio)
    offsets: list[Index] = []
    for di in range(-rows, rows + 1):
        for dj in range(-columns, columns + 1):
            if hypot(di * grid.dy_m, dj * grid.dx_m) <= radius_m:
                offsets.append((di, dj))
    return offsets


def relief_stencil(
    grid: MetricGrid,
    elevations: ElevationGrid,
    *,
    distance_m: float = 400.0,
    threshold_m: float = 50.0,
) -> ReliefGrid:
    """Apply a precomputed offset footprint rather than searching all grid pairs."""
    grid.validate_shape(elevations)
    if not isfinite(threshold_m) or threshold_m <= 0:
        raise ValueError("Relief threshold must be positive and finite")
    if any(z is not None and not isfinite(z) for row in elevations for z in row):
        raise ValueError("Elevations must be finite or None")
    offsets = [offset for offset in _offsets(grid, distance_m) if offset != (0, 0)]

    def at(i: int, j: int) -> Relief:
        centre = elevations[i][j]
        if centre is None:
            return Relief(None, False, None)
        observed: float | None = None
        complete = True
        for di, dj in offsets:
            row, col = i + di, j + dj
            if not (0 <= row < grid.rows and 0 <= col < grid.columns):
                complete = False
                continue
            neighbour = elevations[row][col]
            if neighbour is None:
                complete = False
                continue
            difference = abs(neighbour - centre)
            if not isfinite(difference):
                raise ValueError("Nonfinite elevation difference")
            observed = difference if observed is None else max(observed, difference)
        if observed is None:
            return Relief(None, complete, None)
        return Relief(observed, complete, True if observed >= threshold_m else False if complete else None)

    return tuple(tuple(at(i, j) for j in range(grid.columns)) for i in range(grid.rows))


def influence_stencil(grid: MetricGrid, core: FlagGrid, *, distance_m: float = 20_000.0) -> FlagGrid:
    """Finite stencil from the original core; not an efficient national EDT."""
    grid.validate_shape(core)
    offsets = _offsets(grid, distance_m)

    def at(i: int, j: int) -> bool | None:
        complete = True
        for di, dj in offsets:
            row, col = i + di, j + dj
            if not (0 <= row < grid.rows and 0 <= col < grid.columns):
                complete = False
                continue
            value = core[row][col]
            if value is True:
                return True
            if value is None:
                complete = False
        return False if complete else None

    return tuple(tuple(at(i, j) for j in range(grid.columns)) for i in range(grid.rows))


@dataclass(frozen=True)
class AreaSummary:
    total_area_m2: float
    valid_elevation_area_m2: float
    rough_area_m2: float
    smooth_area_m2: float
    unknown_area_m2: float
    minimum_elevation_m: float | None
    maximum_elevation_m: float | None
    mean_elevation_m: float | None


def summarize_area(
    grid: MetricGrid,
    elevations: ElevationGrid,
    influence: FlagGrid,
    areas_m2: AreaGrid,
) -> AreaSummary:
    """Use externally calculated physical cell-intersection areas, not centre counts.

    Unknown DEM or influence is not smooth. Elevation statistics refer only to
    valid intersected area; zero valid coverage has no elevation statistics.
    """
    grid.validate_shape(elevations)
    grid.validate_shape(influence)
    grid.validate_shape(areas_m2)
    if any(not isfinite(area) or area < 0 for row in areas_m2 for area in row):
        raise ValueError("Intersection areas must be finite and nonnegative")
    if any(z is not None and not isfinite(z) for row in elevations for z in row):
        raise ValueError("Elevations must be finite or None")
    total = fsum(area for row in areas_m2 for area in row)
    if not isfinite(total) or total <= 0:
        raise ValueError("Catchment area must be finite and positive")

    valid: list[tuple[float, float]] = []
    rough: list[float] = []
    smooth: list[float] = []
    unknown: list[float] = []
    for i in range(grid.rows):
        for j in range(grid.columns):
            area = areas_m2[i][j]
            if area == 0:
                continue
            elevation = elevations[i][j]
            flag = influence[i][j]
            if elevation is not None:
                valid.append((area, elevation))
            if elevation is None or flag is None:
                unknown.append(area)
            elif flag:
                rough.append(area)
            else:
                smooth.append(area)

    valid_area = fsum(area for area, _ in valid)
    minimum = min((z for _, z in valid), default=None)
    maximum = max((z for _, z in valid), default=None)
    mean = fsum((area / valid_area) * z for area, z in valid) if valid_area else None
    return AreaSummary(total, valid_area, fsum(rough), fsum(smooth), fsum(unknown), minimum, maximum, mean)
