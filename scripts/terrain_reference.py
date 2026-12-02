"""Small-grid, development-only terrain reference; not a qualified PMP classifier."""

from dataclasses import dataclass
from math import hypot, isfinite

ElevationGrid = tuple[tuple[float | None, ...], ...]
FlagGrid = tuple[tuple[bool | None, ...], ...]
Index = tuple[int, int]


def _positive(value: float) -> None:
    if not isfinite(value) or value <= 0:
        raise ValueError("Expected a positive finite distance or threshold")


@dataclass(frozen=True)
class MetricGrid:
    """Regular orthogonal cell centres, with both spacings in metres.

    The caller must establish metric CRS, vertical datum and units upstream.
    This reference does not accept geographic coordinates or perform reprojection.
    """

    rows: int
    columns: int
    dy_m: float
    dx_m: float

    def __post_init__(self) -> None:
        if self.rows <= 0 or self.columns <= 0:
            raise ValueError("Grid dimensions must be positive")
        _positive(self.dy_m)
        _positive(self.dx_m)

    def validate_shape(self, values: tuple[tuple[object, ...], ...]) -> None:
        if len(values) != self.rows or any(len(row) != self.columns for row in values):
            raise ValueError("Grid shape does not match its geometry")

    def indices(self) -> list[Index]:
        return [(i, j) for i in range(self.rows) for j in range(self.columns)]

    def window(self, i: int, j: int, radius_m: float) -> tuple[list[Index], bool]:
        """Explicit centre-to-centre search and exterior-lattice coverage test."""
        points: list[Index] = []
        for row, col in self.indices():
            if hypot((row - i) * self.dy_m, (col - j) * self.dx_m) <= radius_m:
                points.append((row, col))
        outside = min(
            (i + 1) * self.dy_m,
            (self.rows - i) * self.dy_m,
            (j + 1) * self.dx_m,
            (self.columns - j) * self.dx_m,
        )
        return points, outside > radius_m


@dataclass(frozen=True)
class Relief:
    observed_max_m: float | None
    complete: bool
    occurrence: bool | None


ReliefGrid = tuple[tuple[Relief, ...], ...]


def relief_reference(
    grid: MetricGrid,
    elevations: ElevationGrid,
    *,
    distance_m: float = 400.0,
    threshold_m: float = 50.0,
) -> ReliefGrid:
    """Find a relief witness relative to each centre, never a disk range."""
    grid.validate_shape(elevations)
    _positive(distance_m)
    _positive(threshold_m)
    if any(z is not None and not isfinite(z) for row in elevations for z in row):
        raise ValueError("Use None for missing elevations; valid elevations must be finite")

    def at(i: int, j: int) -> Relief:
        centre = elevations[i][j]
        if centre is None:
            return Relief(None, False, None)
        points, complete = grid.window(i, j, distance_m)
        differences: list[float] = []
        for row, col in points:
            if (row, col) == (i, j):
                continue
            value = elevations[row][col]
            if value is None:
                complete = False
            else:
                differences.append(abs(value - centre))
        if not differences:
            return Relief(None, complete, None)
        observed = max(differences)
        if not isfinite(observed):
            raise ValueError("Nonfinite elevation difference")
        occurrence = True if observed >= threshold_m else False if complete else None
        return Relief(observed, complete, occurrence)

    return tuple(tuple(at(i, j) for j in range(grid.columns)) for i in range(grid.rows))


def prevalence_candidate(
    grid: MetricGrid,
    occurrences: FlagGrid,
    *,
    radius_m: float,
    minimum_fraction: float,
) -> FlagGrid:
    """Illustrative centre-count prevalence only; no authoritative default.

    Unknown samples bound the possible fraction; exterior windows and unknown
    centres remain unresolved. Connectivity and minimum patch area are separate.
    """
    grid.validate_shape(occurrences)
    _positive(radius_m)
    if not isfinite(minimum_fraction) or not 0 < minimum_fraction <= 1:
        raise ValueError("Prevalence fraction must be in (0, 1]")

    def at(i: int, j: int) -> bool | None:
        points, complete = grid.window(i, j, radius_m)
        if not complete or occurrences[i][j] is None:
            return None
        values = [occurrences[row][col] for row, col in points]
        positive = sum(value is True for value in values)
        unknown = sum(value is None for value in values)
        if positive / len(values) >= minimum_fraction:
            return True
        if (positive + unknown) / len(values) < minimum_fraction:
            return False
        return None

    return tuple(tuple(at(i, j) for j in range(grid.columns)) for i in range(grid.rows))


def influence_reference(
    grid: MetricGrid,
    core: FlagGrid,
    *,
    distance_m: float = 20_000.0,
) -> FlagGrid:
    """One expansion from the supplied core only, never from expanded cells.

    A known core witness establishes influence even with incomplete context.
    Absence of a witness is smooth only with complete, known core coverage.
    Keep the original core and DEM validity masks alongside this diagnostic.
    """
    grid.validate_shape(core)
    _positive(distance_m)

    def at(i: int, j: int) -> bool | None:
        points, complete = grid.window(i, j, distance_m)
        values = [core[row][col] for row, col in points]
        if any(value is True for value in values):
            return True
        if complete and all(value is False for value in values):
            return False
        return None

    return tuple(tuple(at(i, j) for j in range(grid.columns)) for i in range(grid.rows))
