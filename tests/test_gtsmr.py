"""Invented numerical controls; no BoM table values are redistributed."""

from dataclasses import replace
from math import nan, sqrt

import pytest

from pmp_toolkit.core.models import SeasonKind
from pmp_toolkit.methods.gtsmr import (
    AreaInterpolation,
    AreaSample,
    CatchmentFactors,
    DepthAreaCurve,
    DepthAreaTable,
    TableKind,
    calculate_preliminary,
    decode_depth_area,
    lookup_raw,
    round_preliminary,
    standard_durations,
    table_for_case,
)


def table(
    kind: TableKind = TableKind.COASTAL_ANNUAL,
    interpolation: AreaInterpolation = AreaInterpolation.LINEAR_AREA,
    samples: tuple[AreaSample, ...] = (AreaSample(1, 200), AreaSample(100, 100)),
) -> DepthAreaTable:
    curves = tuple(DepthAreaCurve(duration, samples) for duration in standard_durations(kind))
    return DepthAreaTable(kind, interpolation, "invented-test-policy", curves)


def factors(season: SeasonKind = SeasonKind.ANNUAL) -> CatchmentFactors:
    return CatchmentFactors(60, season, 0.8, 1.25, "invented-epw", "invented-daf", "invented-taf", "test")


def test_annual_preliminary_separates_stages() -> None:
    result = calculate_preliminary(table(), 50.5, factors(), durations_s=(86400,))
    assert result.factors.maf == 0.5
    assert result.lookups[0].lower.area_km2 == 1
    assert result.lookups[0].upper.area_km2 == 100
    depth = result.depths[0]
    assert depth.raw_depths[0].depth_mm == 150
    assert depth.adjusted_mm == pytest.approx(75)
    assert depth.preliminary_rounded_mm == 80
    assert depth.candidate_mm is None
    assert depth.adopted_mm is None


def test_winter_divisor_and_duration_scope() -> None:
    winter = table(TableKind.SWWA_WINTER)
    result = calculate_preliminary(winter, 1, replace(factors(SeasonKind.WINTER), epw_mm=41.15))
    assert result.factors.maf == 0.5
    assert len(result.depths) == 5
    assert result.depths[-1].duration_s == 345600
    with pytest.raises(ValueError, match="season"):
        calculate_preliminary(winter, 1, factors())
    with pytest.raises(ValueError, match="duration"):
        calculate_preliminary(winter, 1, factors(SeasonKind.WINTER), durations_s=(432000,))


def test_case_mapping() -> None:
    assert table_for_case("coastal", SeasonKind.ANNUAL) is TableKind.COASTAL_ANNUAL
    assert table_for_case("coastal", SeasonKind.SUMMER) is TableKind.COASTAL_ANNUAL
    assert table_for_case("inland", SeasonKind.ANNUAL) is TableKind.INLAND_ANNUAL
    assert table_for_case("swwa", SeasonKind.WINTER) is TableKind.SWWA_WINTER
    for zone, season in (
        ("coastal", SeasonKind.WINTER),
        ("inland", SeasonKind.WINTER),
        ("swwa", SeasonKind.ANNUAL),
        ("inland", SeasonKind.SUMMER),
        ("coastal", SeasonKind.MONTHLY),
    ):
        with pytest.raises(ValueError, match="Unsupported"):
            table_for_case(zone, season)


def test_log_area_and_exact_samples() -> None:
    log = table(interpolation=AreaInterpolation.LOG_AREA)
    assert lookup_raw(log, sqrt(100), 86400).depth_mm == pytest.approx(150)
    for interpolation in AreaInterpolation:
        data = table(interpolation=interpolation)
        assert lookup_raw(data, 1, 86400).depth_mm == 200
        assert lookup_raw(data, 100, 86400).depth_mm == 100
    with pytest.raises(ValueError, match="No admitted"):
        lookup_raw(table(interpolation=AreaInterpolation.EXACT_ONLY), 5, 86400)


def test_interpolation_axes_differ_at_same_area() -> None:
    # The area ratio is 100:1. The area 10 is a full decade above the first
    # node, so log-area is halfway. Linear-area travels only 9/99 of the span.
    log_lookup = lookup_raw(table(interpolation=AreaInterpolation.LOG_AREA), 10, 86_400)
    linear_lookup = lookup_raw(table(interpolation=AreaInterpolation.LINEAR_AREA), 10, 86_400)
    assert log_lookup.depth_mm == pytest.approx(150, abs=1e-12, rel=0)
    assert linear_lookup.depth_mm == pytest.approx(200 - 100 / 11, abs=1e-12, rel=0)
    assert log_lookup.lower == linear_lookup.lower == AreaSample(1, 200)
    assert log_lookup.upper == linear_lookup.upper == AreaSample(100, 100)


@pytest.mark.parametrize("area", [0, 0.99, 150001, nan, True, 101])
def test_area_refusals(area: float) -> None:
    with pytest.raises(ValueError):
        lookup_raw(table(), area, 86400)


@pytest.mark.parametrize("duration", [43200, 108000, 432000.0, True])
def test_duration_refusals(duration: int) -> None:
    with pytest.raises(ValueError):
        lookup_raw(table(), 1, duration)


def test_missing_samples_and_increase() -> None:
    missing = table(samples=(AreaSample(1, 200), AreaSample(10, None, "unqualified"), AreaSample(100, 100)))
    for area in (5, 10, 50):
        with pytest.raises(ValueError, match="unavailable"):
            lookup_raw(missing, area, 86400)
    rising = table(samples=(AreaSample(1, 100), AreaSample(100, 200)))
    result = calculate_preliminary(rising, 50.5, factors(), durations_s=(86400,))
    assert result.lookups[0].increasing_bracket
    assert result.increasing_source_durations_s == (86400,)
    assert result.depths[0].raw_depths[0].depth_mm == 150


@pytest.mark.parametrize(
    "epw,daf,taf",
    [
        (0, 1, 1),
        (nan, 1, 1),
        (True, 1, 1),
        (47.99, 1, 1),
        (132.01, 1, 1),
        (60, 0, 1),
        (60, 0.69, 1),
        (60, 1.01, 1),
        (60, 1, 0.99),
        (60, 1, 2.01),
    ],
)
def test_invalid_factors(epw: float, daf: float, taf: float) -> None:
    with pytest.raises(ValueError):
        replace(factors(), epw_mm=epw, daf=daf, taf=taf)


@pytest.mark.parametrize("depth,expected", [(0, 0), (4.99, 0), (5, 10), (14.99, 10), (15, 20), (25, 30)])
def test_rounding(depth: float, expected: float) -> None:
    assert round_preliminary(depth) == expected


def test_worksheet_factor_limits() -> None:
    assert replace(factors(), epw_mm=48, daf=0.7, taf=1).maf == 0.4
    assert replace(factors(), epw_mm=132, daf=1, taf=2).maf == 1.1


def test_decode_and_invalid_payloads() -> None:
    payload: dict[str, object] = {
        "table_kind": "inland-annual",
        "interpolation": "exact-only",
        "policy_evidence": "invented",
        "curves": [
            {
                "duration_s": duration,
                "samples": [
                    {"area_km2": 1, "depth_mm": 200, "missing_reason": None},
                    {"area_km2": 100, "depth_mm": 100, "missing_reason": None},
                ],
            }
            for duration in standard_durations(TableKind.INLAND_ANNUAL)
        ],
    }
    data = decode_depth_area(payload)
    assert data.kind is TableKind.INLAND_ANNUAL
    assert lookup_raw(data, 100, 86400).depth_mm == 100
    empty_curves: list[object] = []
    bad_payloads: tuple[dict[str, object], ...] = (
        {**payload, "extra": True},
        {**payload, "interpolation": "spline"},
        {**payload, "curves": empty_curves},
        {**payload, "table_kind": "coastal-annual"},
        {**payload, "policy_evidence": ""},
    )
    for bad in bad_payloads:
        with pytest.raises(ValueError):
            decode_depth_area(bad)


def test_invalid_curve_and_duration_requests() -> None:
    with pytest.raises(ValueError, match="increasing"):
        table(samples=(AreaSample(100, 200), AreaSample(1, 100)))
    for durations in ((), (86400, 86400), (43200,)):
        with pytest.raises(ValueError):
            calculate_preliminary(table(), 1, factors(), durations_s=durations)


@pytest.mark.parametrize("interpolation", list(AreaInterpolation))
def test_neighbouring_area_limits(interpolation: AreaInterpolation) -> None:
    from math import inf, nextafter

    data = table(interpolation=interpolation)
    for edge, inside, outside, depth in ((1.0, inf, -inf, 200), (100.0, -inf, inf, 100)):
        with pytest.raises(ValueError):
            lookup_raw(data, nextafter(edge, outside), 86400)
        if interpolation is AreaInterpolation.EXACT_ONLY:
            with pytest.raises(ValueError, match="No admitted area interpolation"):
                lookup_raw(data, nextafter(edge, inside), 86400)
            continue
        assert lookup_raw(data, nextafter(edge, inside), 86400).depth_mm == pytest.approx(depth, abs=1e-10)
