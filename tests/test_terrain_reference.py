"""Independent analytical cases for the development-only terrain reference."""

from math import nan

import pytest

from scripts.terrain_reference import MetricGrid, Relief, influence_reference, prevalence_candidate, relief_reference


def test_flat_and_missing_context() -> None:
    grid = MetricGrid(5, 5, 200, 200)
    flat = tuple((0.0,) * 5 for _ in range(5))
    result = relief_reference(grid, flat)
    assert result[2][2] == Relief(0, True, False)
    assert result[0][0] == Relief(0, False, None)

    hole = tuple(tuple(None if (i, j) == (2, 3) else 0.0 for j in range(5)) for i in range(5))
    result = relief_reference(grid, hole)
    assert result[2][2] == Relief(0, False, None)
    assert result[2][3] == Relief(None, False, None)


def test_disk_range_is_not_centre_relief() -> None:
    grid = MetricGrid(3, 3, 500, 400)
    elevations = ((0.0, 0.0, 0.0), (-30.0, 0.0, 30.0), (0.0, 0.0, 0.0))
    # The opposite endpoints differ by 60 m but are 800 m apart.
    assert relief_reference(grid, elevations)[1][1] == Relief(30, True, False)


@pytest.mark.parametrize(("spacing", "expected"), [(399.0, True), (400.0, True), (401.0, None)])
def test_distance_boundary(spacing: float, expected: bool | None) -> None:
    grid = MetricGrid(3, 3, 500, spacing)
    elevations = ((0.0, 0.0, 0.0), (0.0, 0.0, 50.0), (0.0, 0.0, 0.0))
    assert relief_reference(grid, elevations)[1][1].occurrence is expected


def test_anisotropic_diagonal_and_elevation_boundary() -> None:
    grid = MetricGrid(5, 5, 240, 320)
    elevations = tuple(tuple(50.0 if (i, j) == (3, 3) else 0.0 for j in range(5)) for i in range(5))
    # A 240-320-400 right triangle is inside the closed metric footprint.
    assert relief_reference(grid, elevations)[2][2] == Relief(50, True, True)
    assert relief_reference(grid, elevations, threshold_m=50.01)[2][2] == Relief(50, True, False)
    assert relief_reference(grid, elevations, distance_m=399.99)[2][2] == Relief(0, True, False)


def test_spike_and_ridge_have_different_candidate_prevalence() -> None:
    grid = MetricGrid(9, 9, 200, 200)
    spike = tuple(tuple(60.0 if (i, j) == (4, 4) else 0.0 for j in range(9)) for i in range(9))
    ridge = tuple(tuple(60.0 if j == 4 else 0.0 for j in range(9)) for _ in range(9))
    spike_flags = tuple(tuple(cell.occurrence for cell in row) for row in relief_reference(grid, spike))
    ridge_flags = tuple(tuple(cell.occurrence for cell in row) for row in relief_reference(grid, ridge))
    # At (4,4), radius 400 includes 13 centres. A 600 m prevalence disk
    # includes 29 centres, with 13 spike witnesses versus 27 ridge witnesses.
    assert prevalence_candidate(grid, spike_flags, radius_m=600, minimum_fraction=0.75)[4][4] is False
    assert prevalence_candidate(grid, ridge_flags, radius_m=600, minimum_fraction=0.75)[4][4] is True


def test_unknown_prevalence_bounds() -> None:
    grid = MetricGrid(3, 3, 100, 100)
    flags = ((False, None, False), (True, True, False), (False, False, False))
    # Centre plus four axial neighbours: two true, one unknown, two false.
    assert prevalence_candidate(grid, flags, radius_m=100, minimum_fraction=0.4)[1][1] is True
    assert prevalence_candidate(grid, flags, radius_m=100, minimum_fraction=0.6)[1][1] is None
    assert prevalence_candidate(grid, flags, radius_m=100, minimum_fraction=0.7)[1][1] is False


def test_influence_exact_boundary_and_no_recursive_growth() -> None:
    grid = MetricGrid(3, 11, 30_000, 10_000)
    core = tuple(tuple((i, j) == (1, 3) for j in range(11)) for i in range(3))
    result = influence_reference(grid, core)
    assert result[1][5] is True  # 20 km
    assert result[1][6] is False  # 30 km; not re-expanded from column 5
    assert result[1][0] is None  # external core coverage is unknown
    assert result[1][10] is None


def test_influence_missing_core_and_empty_core() -> None:
    grid = MetricGrid(3, 5, 30_000, 10_000)
    empty = tuple((False,) * 5 for _ in range(3))
    assert influence_reference(grid, empty)[1][2] is False
    unknown = tuple(tuple(None if (i, j) == (1, 4) else False for j in range(5)) for i in range(3))
    assert influence_reference(grid, unknown)[1][2] is None


def test_tile_halo_restores_full_grid_result() -> None:
    grid = MetricGrid(5, 7, 200, 200)
    elevation = tuple(tuple(50.0 if j == 4 else 0.0 for j in range(7)) for _ in range(5))
    full = relief_reference(grid, elevation)
    # A target at full-grid column 2 needs two columns on either side.
    clipped = tuple(row[:4] for row in elevation)
    padded = tuple(row[:5] for row in elevation)
    assert relief_reference(MetricGrid(5, 4, 200, 200), clipped)[2][2].occurrence is None
    assert relief_reference(MetricGrid(5, 5, 200, 200), padded)[2][2] == full[2][2]
    assert full[2][2].occurrence is True


def test_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        MetricGrid(1, 1, 0, 1)
    with pytest.raises(ValueError):
        relief_reference(MetricGrid(1, 1, 100, 100), ((nan,),))
    with pytest.raises(ValueError):
        relief_reference(MetricGrid(1, 1, 100, 100), ((0.0, 0.0),))
    with pytest.raises(ValueError):
        prevalence_candidate(MetricGrid(1, 1, 100, 100), ((True,),), radius_m=100, minimum_fraction=0)
