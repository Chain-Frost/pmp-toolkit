"""Independent comparison of the finite stencil and analytic weighted-area cases."""

from math import nan
from random import Random

import pytest

from scripts.terrain_candidate import AreaSummary, influence_stencil, relief_stencil, summarize_area
from scripts.terrain_reference import MetricGrid, influence_reference, relief_reference


def test_stencil_matches_explicit_pairs_on_seeded_grids() -> None:
    rng = Random(20261128)
    for _ in range(100):
        rows, columns = rng.randint(1, 8), rng.randint(1, 8)
        grid = MetricGrid(rows, columns, rng.choice((30, 100, 200, 400, 500)), rng.choice((30, 100, 200, 400, 500)))
        elevations = tuple(
            tuple(rng.choice((None, -80.0, -50.0, -1.0, 0.0, 49.0, 50.0, 75.0, 100.0)) for _ in range(columns))
            for _ in range(rows)
        )
        radius = rng.choice((50.0, 100.0, 400.0, 650.0, 20_000.0))
        threshold = rng.choice((1.0, 49.0, 50.0, 100.0))
        assert relief_stencil(grid, elevations, distance_m=radius, threshold_m=threshold) == relief_reference(
            grid, elevations, distance_m=radius, threshold_m=threshold
        )
        core = tuple(tuple(rng.choice((True, False, None)) for _ in range(columns)) for _ in range(rows))
        assert influence_stencil(grid, core, distance_m=radius) == influence_reference(grid, core, distance_m=radius)


def test_stencil_exact_influence_boundary() -> None:
    grid = MetricGrid(3, 11, 30_000, 10_000)
    core = tuple(tuple((i, j) == (1, 3) for j in range(11)) for i in range(3))
    result = influence_stencil(grid, core)
    assert result == influence_reference(grid, core)
    assert result[1][5] is True
    assert result[1][6] is False
    assert result[1][10] is None


def test_weighted_area_and_elevation_conservation() -> None:
    grid = MetricGrid(2, 3, 100, 100)
    elevations = ((10.0, 20.0, None), (None, 40.0, 70.0))
    influence = ((True, False, True), (True, None, False))
    areas = ((2.0, 1.0, 0.0), (1.0, 4.0, 2.0))
    result = summarize_area(grid, elevations, influence, areas)
    assert result.total_area_m2 == 10
    assert result.valid_elevation_area_m2 == 9
    assert (result.rough_area_m2, result.smooth_area_m2, result.unknown_area_m2) == (2, 3, 5)
    assert result.rough_area_m2 + result.smooth_area_m2 + result.unknown_area_m2 == result.total_area_m2
    assert (result.minimum_elevation_m, result.maximum_elevation_m) == (10, 70)
    assert result.mean_elevation_m == pytest.approx(340 / 9, rel=1e-14)


def test_missing_elevation_is_not_classified_even_with_positive_influence() -> None:
    grid = MetricGrid(1, 1, 100, 100)
    assert summarize_area(grid, ((None,),), ((True,),), ((1.0,),)) == AreaSummary(
        1, 0, 0, 0, 1, None, None, None
    )


@pytest.mark.parametrize("area", [0.0, -1.0, nan])
def test_invalid_area(area: float) -> None:
    with pytest.raises(ValueError):
        summarize_area(MetricGrid(1, 1, 100, 100), ((10.0,),), ((True,),), ((area,),))
