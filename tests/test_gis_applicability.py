"""Synthetic source-domain cases; deliberately not BoM method limits."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import replace

import pytest
from shapely.geometry import Polygon, box

from pmp_toolkit.core.models import (
    Applicability,
    Availability,
    Method,
    PackReference,
    PointAreaCatchment,
    ResourceReference,
    Season,
    SeasonKind,
)
from pmp_toolkit.gis.applicability import ZoneRule, evaluate_applicability, evaluate_candidates
from pmp_toolkit.gis.catchments import AREA_CRS, resolve_geometry, resolve_point_area

X, Y = 1_147_000, -4_213_000
SEASON = Season(SeasonKind.ANNUAL)
RESOURCE = ResourceReference(
    PackReference("synthetic", "spatial", "0" * 64),
    "synthetic-zones",
    "1",
    "synthetic-zone-schema",
    "1" * 64,
    ("synthetic",),
    ("notices/synthetic.txt",),
)


def _rule() -> ZoneRule:
    return ZoneRule(
        Method.GSDM,
        SEASON,
        "synthetic",
        box(X, Y, X + 10_000, Y + 10_000),
        box(X - 5000, Y - 5000, X + 15_000, Y + 15_000),
        (3600,),
        0,
        100,
        10,
        RESOURCE,
    )


@pytest.mark.parametrize(
    "offset,status,reason,fraction",
    [
        (100, Applicability.APPLICABLE, "fully_inside_qualified_zone", 1.0),
        (-500, Applicability.UNCERTAIN, "partial_zone_overlap", 0.5),
        (0, Applicability.UNCERTAIN, "boundary_contact_or_uncertainty", 1.0),
        (5, Applicability.UNCERTAIN, "boundary_contact_or_uncertainty", 1.0),
        (-2000, Applicability.NOT_APPLICABLE, "outside_qualified_zone", 0.0),
        (-5500, Applicability.UNCERTAIN, "incomplete_source_coverage", 0.0),
    ],
)
def test_spatial_cases(offset: int, status: Applicability, reason: str, fraction: float) -> None:
    catchment = resolve_geometry(box(X + offset, Y + 100, X + offset + 1000, Y + 1100), AREA_CRS)
    (result,) = evaluate_applicability(catchment, Method.GSDM, SEASON, 3600, (_rule(),))
    assert result.applicability is status
    assert result.reason == reason
    assert result.overlap_fraction == pytest.approx(fraction)
    assert result.zone_availability is Availability.READY
    assert result.resource == RESOURCE


def test_screening_missing_and_multiple_methods() -> None:
    catchment = resolve_point_area(PointAreaCatchment(X + 100, Y + 100, "EPSG:9473", 5))
    gsdm = _rule()
    gtsmr = replace(gsdm, method=Method.GTSMR, zone_id="another")
    decisions = evaluate_candidates(
        catchment, (Method.GSDM, Method.GTSMR, Method.GSAM, Method.WCTAS), (SEASON,), (3600,), (gsdm, gtsmr)
    )
    assert [item.applicability for item in decisions] == [
        Applicability.UNCERTAIN,
        Applicability.UNCERTAIN,
        Applicability.NOT_ASSESSED,
        Applicability.NOT_ASSESSED,
    ]
    assert decisions[0].reason == "screening_point_inside_zone"
    assert decisions[2].zone_availability is Availability.MISSING


def test_duration_specific_rules_and_area_limits() -> None:
    catchment = resolve_geometry(box(X + 100, Y + 100, X + 1100, Y + 1100), AREA_CRS)
    first = _rule()
    second = replace(first, durations_s=(7200,), max_area_km2=0.5)
    (result,) = evaluate_applicability(catchment, Method.GSDM, SEASON, 7200, (first, second))
    assert result.applicability is Applicability.NOT_APPLICABLE
    assert result.reason == "outside_qualified_area_range"
    (result,) = evaluate_applicability(catchment, Method.GSDM, SEASON, 5400, (first, second))
    assert result.applicability is Applicability.NOT_ASSESSED
    assert result.reason == "duration_not_qualified"
    with pytest.raises(ValueError, match="overlapping duration"):
        evaluate_applicability(catchment, Method.GSDM, SEASON, 3600, (first, first))


def test_overlapping_qualified_zones_all_returned() -> None:
    catchment = resolve_geometry(box(X + 100, Y + 100, X + 1100, Y + 1100), AREA_CRS)
    first = _rule()
    second = replace(first, zone_id="overlap")
    decisions = evaluate_applicability(catchment, Method.GSDM, SEASON, 3600, (first, second))
    assert len(decisions) == 2
    assert all(item.applicability is Applicability.APPLICABLE for item in decisions)


def test_unadmitted_zone_resource_not_equated_with_missing_file() -> None:
    catchment = resolve_geometry(box(X + 100, Y + 100, X + 1100, Y + 1100), AREA_CRS)
    (result,) = evaluate_applicability(
        catchment, Method.GSDM, SEASON, 3600, (), absent_zone_availability=Availability.NOT_ADMITTED
    )
    assert result.zone_availability is Availability.NOT_ADMITTED
    assert result.applicability is Applicability.NOT_ASSESSED


def test_thin_polygon_covered_fractions_are_exact() -> None:
    polygon = Polygon(
        [
            (1149225.7425320935, -4212862.994381482),
            (1149225.742531683, -4212862.994369697),
            (1147100.6442056575, -4212937.005606725),
            (1147100.644206068, -4212937.005618511),
        ]
    )
    catchment = resolve_geometry(polygon, AREA_CRS)
    (result,) = evaluate_applicability(catchment, Method.GSDM, SEASON, 3600, (_rule(),))
    assert result.applicability is Applicability.APPLICABLE
    assert result.overlap_fraction == 1.0
    assert result.coverage_fraction == 1.0


@pytest.mark.parametrize(
    "offset,status",
    [
        (-1010.001, Applicability.NOT_APPLICABLE),
        (-1010, Applicability.UNCERTAIN),
        (-1000, Applicability.UNCERTAIN),
        (10, Applicability.UNCERTAIN),
        (10.001, Applicability.APPLICABLE),
    ],
)
def test_zone_boundary_uncertainty_on_both_sides(offset: float, status: Applicability) -> None:
    catchment = resolve_geometry(box(X + offset, Y + 100, X + offset + 1000, Y + 1100), AREA_CRS)
    (result,) = evaluate_applicability(catchment, Method.GSDM, SEASON, 3600, (_rule(),))
    assert result.applicability is status


def test_partial_coverage_is_uncertain_even_with_no_zone_overlap() -> None:
    catchment = resolve_geometry(box(X - 5500, Y + 100, X - 4500, Y + 1100), AREA_CRS)
    (result,) = evaluate_applicability(catchment, Method.GSDM, SEASON, 3600, (_rule(),))
    assert result.applicability is Applicability.UNCERTAIN
    assert result.reason == "incomplete_source_coverage"
    assert result.coverage_fraction == 0.5
    assert result.overlap_fraction == 0.0
