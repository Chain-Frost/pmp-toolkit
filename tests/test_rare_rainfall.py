"""Annual rainfall interpolation invariants and refusal controls."""

from dataclasses import replace
from math import inf, log, nan, nextafter

import pytest

from pmp_toolkit.rainfall.rare import AnnualRainfall, DurationAnchors, PointRainfall, estimate_rainfall

BASIS = AnnualRainfall("control", 1000, "historical")
ROW = DurationAnchors(24, 100, 110, 400, "synthetic areal", "synthetic PMP")


@pytest.mark.parametrize(("area", "aep"), [(1, 1e-7), (100, 1e-7), (439, 4.39e-7), (10000, 1e-5), (100000, 1e-4)])
def test_figure(area: float, aep: float) -> None:
    basis = replace(BASIS, area_km2=area)
    assert basis.pmp_aep == aep
    assert "75%" in basis.diagnostics[1]


@pytest.mark.parametrize("area", [True, 0, 0.99, 100001, nan, inf])
def test_area(area: float) -> None:
    with pytest.raises(ValueError):
        replace(BASIS, area_km2=area)


def test_evidence() -> None:
    with pytest.raises(ValueError):
        replace(BASIS, site_pmp_aep=1e-5)
    with pytest.raises(ValueError):
        replace(BASIS, site_pmp_aep=1e-8, site_reference="test")
    with pytest.raises(ValueError):
        replace(ROW, pmp_reference=" ")
    with pytest.raises(ValueError):
        replace(ROW, duration_hours=17)
    with pytest.raises(ValueError):
        estimate_rainfall(BASIS, (ROW, ROW), (1e-5,))
    basis = replace(BASIS, site_pmp_aep=1e-5, site_reference="test")
    assert estimate_rainfall(basis, (ROW,), (1e-5,))[0].depth_mm == ROW.pmp_mm


def test_endpoints_monotonicity_and_initial_log_slope() -> None:
    targets = (1 / 2000, 1 / 2000.002, 1e-4, 1e-5, 1e-6)
    values = estimate_rainfall(BASIS, (ROW,), targets)
    depths = [v.depth_mm for v in values if v.depth_mm is not None]
    assert len(depths) == 5 and depths == sorted(set(depths))
    assert (depths[0], depths[-1]) == (110, 400)
    # Forward secant truncation at a relative Y step of 1e-6.
    assert abs(log(depths[1] / depths[0]) / log(1.000001) - log(1.1) / log(2)) < 1e-7


@pytest.mark.parametrize("aep", [0, -1, 0.001, 1, inf, nan, nextafter(1e-6, 0), nextafter(0.0005, 1)])
def test_no_extrapolation(aep: float) -> None:
    refused, accepted = estimate_rainfall(BASIS, (ROW,), (aep, 1e-5))
    assert refused.depth_mm is None and refused.blocked_reason
    assert accepted.depth_mm is not None


@pytest.mark.parametrize("depth", [0, True, -2, 110, 111, inf, nan, 109.99, 30])
def test_order_and_shape(depth: float) -> None:
    (item,) = estimate_rainfall(BASIS, (replace(ROW, mm_1000=depth),), (1e-5,))
    assert item.depth_mm is None and item.blocked_reason


def test_inclusive_shape_limits() -> None:
    basis = replace(BASIS, area_km2=488.28125)
    for first, second, pmp, limit in [(64, 96, 729, 2), (1, 2, 2**41, 0.25)]:
        row = replace(ROW, mm_1000=first, mm_2000=second, pmp_mm=pmp)
        (result,) = estimate_rainfall(basis, (row,), (1e-5,))
        assert result.depth_mm is not None and result.shape_ratio is not None
        assert abs(result.shape_ratio - limit) < 1e-14


def test_crossing_between_unrequested_probabilities() -> None:
    # Longer duration starts just above the short one but grows more slowly.
    longer = replace(ROW, duration_hours=48, mm_1000=106, mm_2000=111, pmp_mm=410)
    results = estimate_rainfall(BASIS, (longer, ROW), (1 / 2000, 1e-6))
    assert all(x.depth_mm is None and x.blocked_reason and "crossing" in x.blocked_reason for x in results)


def test_reduce_point_once() -> None:
    point = PointRainfall(125, 150, 0.8, 0.75, "ARF record")
    anchors = DurationAnchors.from_point(24, point, 400, "IFD", "PMP")
    assert (anchors.mm_1000, anchors.mm_2000, anchors.pmp_mm) == (100, 112.5, 400)
    assert anchors.point == point
    with pytest.raises(ValueError):
        replace(anchors, mm_1000=80)
    with pytest.raises(ValueError):
        replace(point, arf_2000=1.01)


@pytest.mark.parametrize(("area", "hours"), [(1, 24), (1001, 12), (30001, 24)])
def test_point_domain(area: float, hours: float) -> None:
    row = DurationAnchors.from_point(hours, PointRainfall(125, 150, 0.8, 0.75, "ARF record"), 400, "IFD", "PMP")
    (result,) = estimate_rainfall(replace(BASIS, area_km2=area), (row,), (1e-4,))
    assert result.depth_mm is None and result.blocked_reason and "Book 2" in result.blocked_reason


def test_adjacent_representable_probabilities() -> None:
    basis = replace(BASIS, area_km2=488.28125)
    row = replace(ROW, mm_1000=64, mm_2000=96, pmp_mm=729)
    for value in estimate_rainfall(basis, (row,), (nextafter(0.0005, 0), nextafter(basis.pmp_aep, 1))):
        assert value.depth_mm is not None and 96 <= value.depth_mm <= 729


@pytest.mark.parametrize("denominator", [100, 2000, 10000, 100000, 1000000])
def test_ryan_hydrology_annual_probability_boundary(denominator: int) -> None:
    from ryan_hydrology.functions.hydrology.event_frequency import (
        aep_fraction_to_percent,
        aep_from_one_in_x,
        aep_percent_to_fraction,
    )

    percent = aep_from_one_in_x(denominator)
    fraction = aep_percent_to_fraction(percent)
    assert fraction == pytest.approx(1 / denominator, abs=0, rel=2e-15)
    assert aep_fraction_to_percent(fraction) == pytest.approx(percent, abs=0, rel=2e-15)
    result = estimate_rainfall(BASIS, (ROW,), (fraction,))[0]
    assert result.aep == fraction
    if denominator == 100:
        assert result.depth_mm is None
    else:
        assert result.depth_mm is not None
