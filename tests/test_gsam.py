"""Independent synthetic controls for GSAM worksheet arithmetic."""

import math
from decimal import Decimal

import pytest

from pmp_toolkit.methods.gsam import (
    CatchmentFactors,
    calculate_preliminary,
    decode_depth_area,
    modified_topographic_factor,
)


def factors() -> CatchmentFactors:
    return CatchmentFactors(60.6, 35.5, 1.5, "synthetic summer", "synthetic autumn", "synthetic TAF")


def test_seasonal_maximum_and_raw_depths() -> None:
    f = factors()
    assert f.summer_maf == pytest.approx(0.75)
    assert f.autumn_maf == pytest.approx(0.5)
    short = calculate_preliminary(86400, 400, 500, f, raw_depth_evidence="synthetic")
    long = calculate_preliminary(259200, 600, 1000, f, raw_depth_evidence="synthetic")
    assert short.summer_adjusted_mm == pytest.approx(450)
    assert short.autumn_adjusted_mm == pytest.approx(375)
    assert short.depth.adjusted_mm == pytest.approx(450)
    assert long.summer_adjusted_mm == pytest.approx(675)
    assert long.autumn_adjusted_mm == pytest.approx(750)
    assert long.depth.adjusted_mm == pytest.approx(750)
    assert tuple(d.depth_mm for d in long.depth.raw_depths) == (600, 1000)
    assert long.depth.preliminary_rounded_mm is None
    assert long.depth.candidate_mm is None
    assert long.depth.adopted_mm is None
    assert long.raw_depth_evidence == "synthetic"


def test_independent_decimal_arithmetic() -> None:
    f = CatchmentFactors(53.17, 47.32, 1.4321, "A", "B", "C")
    result = calculate_preliminary(129600, 741.23, 813.27, f, raw_depth_evidence="synthetic")
    expected_summer = Decimal("741.23") * Decimal("53.17") / Decimal("80.8") * Decimal("1.4321")
    expected_autumn = Decimal("813.27") * Decimal("47.32") / Decimal("71") * Decimal("1.4321")
    assert result.summer_adjusted_mm == pytest.approx(float(expected_summer), rel=1e-14)
    assert result.autumn_adjusted_mm == pytest.approx(float(expected_autumn), rel=1e-14)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(0.5, 1), (1, 1), (1.2, 1.2), (1.5, 1.5), (2, 1.75), (2.5, 2), (3, 2)],
)
def test_topographic_modification(raw: float, expected: float) -> None:
    assert modified_topographic_factor(raw) == pytest.approx(expected)


def test_modify_before_spatial_averaging() -> None:
    assert (modified_topographic_factor(1) + modified_topographic_factor(3)) / 2 == 1.5
    assert modified_topographic_factor(2) == 1.75


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf, True])
def test_invalid_numbers(bad: float) -> None:
    with pytest.raises(ValueError):
        modified_topographic_factor(bad)
    with pytest.raises(ValueError):
        CatchmentFactors(bad, 35.5, 1.5, "A", "B", "C")
    with pytest.raises(ValueError):
        CatchmentFactors(60.6, bad, 1.5, "A", "B", "C")
    with pytest.raises(ValueError):
        calculate_preliminary(86400, bad, 500, factors(), raw_depth_evidence="synthetic")
    with pytest.raises(ValueError):
        calculate_preliminary(86400, 400, bad, factors(), raw_depth_evidence="synthetic")


@pytest.mark.parametrize("taf", [0.99, 2.01, math.nan, math.inf, True])
def test_already_modified_taf_domain(taf: float) -> None:
    with pytest.raises(ValueError):
        CatchmentFactors(60.6, 35.5, taf, "A", "B", "C")


@pytest.mark.parametrize("duration", [0, 21600, 43200, 90000, 432000, True])
def test_no_duration_extrapolation(duration: int) -> None:
    with pytest.raises(ValueError, match="duration"):
        calculate_preliminary(duration, 400, 500, factors(), raw_depth_evidence="synthetic")


def test_evidence_required() -> None:
    with pytest.raises(ValueError, match="evidence"):
        CatchmentFactors(60.6, 35.5, 1.5, " ", "B", "C")
    with pytest.raises(ValueError, match="evidence"):
        calculate_preliminary(86400, 400, 500, factors(), raw_depth_evidence="")


def test_exact_node_lookup_no_interpolation() -> None:
    table = decode_depth_area(
        {
            "zone": "coastal",
            "policy_evidence": "synthetic",
            "nodes": [
                {
                    "season": "summer",
                    "duration_s": 86400,
                    "area_km2": 10,
                    "depth_mm": 400,
                    "source_locator": "synthetic A1",
                    "missing_reason": None,
                },
                {
                    "season": "summer",
                    "duration_s": 86400,
                    "area_km2": 20,
                    "depth_mm": None,
                    "source_locator": "synthetic A2",
                    "missing_reason": "not available",
                },
            ],
        }
    )
    assert table.exact_node("summer", 86400, 10).depth_mm == 400
    with pytest.raises(ValueError, match="no exact"):
        table.exact_node("summer", 86400, 15)
    with pytest.raises(ValueError, match="unavailable"):
        table.exact_node("summer", 86400, 20)
    with pytest.raises(ValueError, match="no exact"):
        table.exact_node("autumn", 86400, 10)


def test_duplicate_nodes_refused() -> None:
    node = {
        "season": "summer",
        "duration_s": 86400,
        "area_km2": 10,
        "depth_mm": 400,
        "source_locator": "synthetic",
        "missing_reason": None,
    }
    with pytest.raises(ValueError, match="duplicate"):
        decode_depth_area({"zone": "coastal", "policy_evidence": "synthetic", "nodes": [node, node]})
