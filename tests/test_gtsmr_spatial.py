"""Synthetic arithmetic checks; no optional GIS packages are needed."""

from fractions import Fraction
from math import inf, nan
from random import Random
from typing import cast

import pytest

from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, TAFSubarea, distribute_taf

DEPTH = SelectedGrossDepth(86400, 100, "historical/adopted/24h")
FACTORS = (TAFSubarea("a", 1, 1), TAFSubarea("b", 2, 1.5))


def test_native_ratios_and_separate_volume() -> None:
    result = distribute_taf(DEPTH, 3, 1.25, FACTORS)
    assert result.selected_depth == DEPTH
    assert [row.raw_multiplier for row in result.subareas] == pytest.approx([0.8, 1.2])
    assert [row.raw_depth_mm for row in result.subareas] == pytest.approx([80, 120])
    assert [row.raw_volume_m3 for row in result.subareas] == pytest.approx([80_000, 240_000])
    assert result.target_volume_m3 == 300_000
    assert result.raw_volume_m3 == pytest.approx(320_000)
    assert result.raw_volume_imbalance_m3 == pytest.approx(20_000)
    assert result.normalization_factor is None
    assert result.normalized_volume_m3 is None
    assert all(row.normalized_depth_mm is None for row in result.subareas)


def test_normalization_and_scenario_scale_once() -> None:
    result = distribute_taf(DEPTH, 3, 1.25, FACTORS, normalization_reference="synthetic comparison")
    assert result.normalization_factor == pytest.approx(0.9375)
    assert result.raw_volume_m3 == pytest.approx(320_000)
    assert result.normalized_volume_m3 == pytest.approx(300_000)
    assert [row.normalized_depth_mm for row in result.subareas] == pytest.approx([75, 112.5])
    assert [row.normalized_volume_m3 for row in result.subareas] == pytest.approx([75_000, 225_000])
    scenario = SelectedGrossDepth(86400, 125, DEPTH.depth_reference, "synthetic 25% scenario")
    adjusted = distribute_taf(scenario, 3, 1.25, FACTORS, normalization_reference="synthetic comparison")
    assert adjusted.selected_depth == scenario
    assert adjusted.normalization_factor == result.normalization_factor
    assert adjusted.raw_volume_m3 == pytest.approx(400_000)
    assert adjusted.normalized_volume_m3 == pytest.approx(375_000)
    assert [row.raw_depth_mm for row in adjusted.subareas] == pytest.approx([100, 150])


@pytest.mark.parametrize("depth_mm", [0, 100])
def test_uniform_taf_and_zero_depth(depth_mm: float) -> None:
    selected = SelectedGrossDepth(86400, depth_mm, "synthetic")
    result = distribute_taf(
        selected,
        3,
        1.5,
        (TAFSubarea("a", 1, 1.5), TAFSubarea("b", 2, 1.5)),
        normalization_reference="synthetic",
    )
    assert result.normalization_factor == 1
    assert result.raw_volume_imbalance_m3 == 0
    assert result.normalized_volume_m3 == result.target_volume_m3
    assert all(row.raw_multiplier == 1 and row.raw_depth_mm == depth_mm for row in result.subareas)


@pytest.mark.parametrize("value", [0, -1, 0.99, 2.01, inf, nan, True])
def test_invalid_taf(value: float) -> None:
    with pytest.raises(ValueError, match="TAF"):
        TAFSubarea("a", 1, value)
    with pytest.raises(ValueError, match="TAF"):
        distribute_taf(DEPTH, 3, value, FACTORS)


@pytest.mark.parametrize("area", [0, -1, inf, nan, True])
def test_invalid_areas(area: float) -> None:
    with pytest.raises(ValueError, match="area"):
        TAFSubarea("a", area, 1)
    with pytest.raises(ValueError, match="area"):
        distribute_taf(DEPTH, area, 1.25, FACTORS)


@pytest.mark.parametrize("depth", [-1, inf, nan, True])
def test_invalid_depth(depth: float) -> None:
    with pytest.raises(ValueError, match="gross depth"):
        SelectedGrossDepth(86400, depth, "synthetic")


def test_missing_identity_and_bad_partition() -> None:
    with pytest.raises(ValueError, match="duration"):
        SelectedGrossDepth(True, 100, "synthetic")
    with pytest.raises(ValueError, match="depth reference"):
        SelectedGrossDepth(86400, 100, "")
    with pytest.raises(ValueError, match="scenario reference"):
        SelectedGrossDepth(86400, 100, "synthetic", " ")
    with pytest.raises(ValueError, match="identifier"):
        TAFSubarea(" ", 1, 1)
    with pytest.raises(ValueError, match="identifiers"):
        distribute_taf(DEPTH, 3, 1.25, ())
    with pytest.raises(ValueError, match="identifiers"):
        distribute_taf(DEPTH, 2, 1.25, (FACTORS[0], FACTORS[0]))
    with pytest.raises(ValueError, match="areas do not close"):
        distribute_taf(DEPTH, 4, 1.25, FACTORS)
    with pytest.raises(ValueError, match="normalization reference"):
        distribute_taf(DEPTH, 3, 1.25, FACTORS, normalization_reference="")
    with pytest.raises(ValueError, match="volume"):
        distribute_taf(SelectedGrossDepth(86400, 1e308, "synthetic"), 3, 1.25, FACTORS)


def test_rational_reference_for_nonuniform_partitions() -> None:
    """Independent exact rational reference, with unrelated point and area weights."""
    random = Random(14)
    for _ in range(64):
        count = random.randint(2, 12)
        areas = [random.randint(1, 1000) for _ in range(count)]
        means = [Fraction(random.randint(16, 32), 16) for _ in range(count)]
        points = [random.randint(1, 100) for _ in range(count)]
        total_area = sum(areas)
        native_mean = sum((mean * n for mean, n in zip(means, points, strict=True)), Fraction(0)) / sum(points)
        depth = random.randint(1, 3000)
        selected = SelectedGrossDepth(86400, depth, "invented rational case")
        factors = tuple(
            TAFSubarea(str(i), area, float(mean)) for i, (area, mean) in enumerate(zip(areas, means, strict=True))
        )
        expected_depths = [depth * mean / native_mean for mean in means]
        expected_volumes = [1000 * area * value for area, value in zip(areas, expected_depths, strict=True)]
        expected_total = sum(expected_volumes, Fraction(0))
        expected_factor = Fraction(1000 * total_area * depth) / expected_total
        result = distribute_taf(
            selected, total_area, float(native_mean), factors, normalization_reference="exact rational comparison"
        )
        assert [row.raw_depth_mm for row in result.subareas] == pytest.approx(
            [float(value) for value in expected_depths], rel=1e-12
        )
        assert [row.raw_volume_m3 for row in result.subareas] == pytest.approx(
            [float(value) for value in expected_volumes], rel=1e-12
        )
        assert result.raw_volume_m3 == pytest.approx(float(expected_total), rel=1e-12)
        assert result.normalization_factor == pytest.approx(float(expected_factor), rel=1e-12)
        assert result.normalized_volume_m3 == pytest.approx(1000 * total_area * depth, rel=1e-12)


def test_untyped_inputs_are_rejected() -> None:
    with pytest.raises(ValueError, match="SelectedGrossDepth"):
        distribute_taf(cast(SelectedGrossDepth, object()), 3, 1.25, FACTORS)
    for invalid in ([*FACTORS], (object(),)):
        with pytest.raises(ValueError, match="tuple of TAFSubarea"):
            distribute_taf(DEPTH, 3, 1.25, cast(tuple[TAFSubarea, ...], invalid))
