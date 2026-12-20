"""GSAM October 2006 policy controls with invented rainfall values."""

from dataclasses import replace
from math import fsum

import pytest

from pmp_toolkit.core.models import DepthEstimate, Method, SeasonKind
from pmp_toolkit.methods.gsam import DepthAreaTable, DepthNode
from pmp_toolkit.rainfall.envelope import EnvelopeInfeasible, adopt_envelope, review_gsam_envelope
from pmp_toolkit.rainfall.temporal import PatternCatalog, PatternGroup, TemporalPattern, rainfall_series, select_pattern


def test_log_area_depth_uses_adjacent_nodes_without_extrapolation() -> None:
    first = DepthNode("summer", 86400, 100, 600, "first", None)
    last = DepthNode("summer", 86400, 400, 400, "last", None)
    table = DepthAreaTable("coastal", "synthetic", (last, first))
    assert table.log_area_depth("summer", 86400, 200) == (500, "log-area interpolation between first and last")
    assert table.log_area_depth("summer", 86400, 100) == (600, "first")
    with pytest.raises(ValueError, match="extrapolation"):
        table.log_area_depth("summer", 86400, 500)
    missing = DepthNode("summer", 86400, 150, None, "missing", "unavailable")
    with pytest.raises(ValueError, match="adjacent source nodes"):
        replace(table, nodes=(first, missing, last)).log_area_depth("summer", 86400, 200)


def test_reviewed_curve_keeps_short_anchors_and_requires_eligible_twelve_hour_read_off() -> None:
    short = (DepthEstimate(10800, preliminary_rounded_mm=200),)
    long = (DepthEstimate(86400, preliminary_rounded_mm=400), DepthEstimate(129600, preliminary_rounded_mm=450))
    points = {10800: 200.0, 43200: 310.0, 86400: 416.0, 129600: 453.0}

    def review(area: float) -> tuple[float, ...]:
        return review_gsam_envelope(
            short,
            long,
            points,
            area_km2=area,
            case_reference="case",
            eligibility_reference="eligibility",
            curve_reference="checked curve",
        ).rounded_candidate_mm

    assert review(999) == (200, 310, 420, 450)
    with pytest.raises(ValueError, match="below 1000"):
        review(1000)
    points[10800] = 210
    with pytest.raises(EnvelopeInfeasible, match="preserve GSDM anchors"):
        review(999)


def test_gsam_adoption_enforces_strict_increase_even_when_display_values_tie() -> None:
    bounds = (DepthEstimate(86400, preliminary_rounded_mm=590), DepthEstimate(129600, preliminary_rounded_mm=600))
    values = {86400: 601.0, 129600: 604.0}
    curve = review_gsam_envelope(
        (),
        bounds,
        values,
        area_km2=100,
        case_reference="case",
        eligibility_reference="eligibility",
        curve_reference="curve",
    )
    assert curve.rounded_candidate_mm == (600, 600)
    assert adopt_envelope(curve, values, adoption_reference="test").depths[1].adopted_mm == 604
    for first in (600, 601):
        with pytest.raises(EnvelopeInfeasible):
            adopt_envelope(curve, {86400: first, 129600: 600}, adoption_reference="test")


def test_gsam_pattern_midpoint_and_mass_closure() -> None:
    areas = (100.0, 500.0, 1000.0, 2500.0, 5000.0, 10000.0, 20000.0, 40000.0)
    fractions = tuple(i / 8 for i in range(9))
    patterns = tuple(TemporalPattern("avm", "avm", area, 86400, "synthetic", fractions, fractions) for area in areas)
    catalog = PatternCatalog(Method.GSAM, "inland", (PatternGroup(SeasonKind.ANNUAL, 86400, areas, patterns),))
    selected = select_pattern(
        catalog, duration_seconds=86400, catchment_area_km2=750, pattern_id="avm", season=SeasonKind.ANNUAL
    )
    assert selected.pattern.standard_area_km2 == 1000
    series = rainfall_series(selected, 840, 3700)
    assert fsum(interval.depth_mm for interval in series.intervals) == pytest.approx(840)
    with pytest.raises(ValueError, match="duration/season"):
        select_pattern(
            catalog, duration_seconds=43200, catchment_area_km2=750, pattern_id="avm", season=SeasonKind.ANNUAL
        )
