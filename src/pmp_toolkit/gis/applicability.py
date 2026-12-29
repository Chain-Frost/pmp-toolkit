"""Conservative spatial applicability interface; no authoritative zones are bundled."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass
from math import isfinite, ulp
from typing import Protocol

from shapely.geometry.base import BaseGeometry

from pmp_toolkit.core.models import Applicability, Availability, Method, ResourceReference, Season
from pmp_toolkit.core.validation import require_instance as _require_type
from pmp_toolkit.gis.catchments import AREA_CRS, Polygonal, ResolvedCatchment, to_area_polygon


def region_within_coverage(region: Polygonal, coverage: Polygonal) -> bool:
    """Check projected zone construction only. Catchment containment remains exact."""
    if region is coverage:
        return True
    # Independent overlays may round nodes on a shared segment differently.
    coordinate_ulp = max(ulp(coordinate) for coordinate in region.bounds)
    return region.difference(coverage).area <= 8 * coordinate_ulp * region.length


class DurationConstraint(Protocol):
    """Additional source-qualified duration condition for an otherwise applicable polygon."""

    def evaluate(self, polygon: Polygonal, duration_s: int, uncertainty_m: float) -> tuple[Applicability, str]:
        """Classify a duration in seconds with boundary uncertainty in metres."""
        ...


@dataclass(frozen=True, slots=True)
class ZoneRule:
    """Provider-supplied, qualified rule in EPSG:9473; no implicit source admission."""

    method: Method
    season: Season
    zone_id: str
    region: Polygonal
    coverage: Polygonal
    durations_s: tuple[int, ...]
    min_area_km2: float
    max_area_km2: float
    boundary_uncertainty_m: float
    resource: ResourceReference
    duration_constraint: DurationConstraint | None = None
    area_bounds_require_coverage: bool = False

    def __post_init__(self) -> None:
        _require_type(self.method, Method, "zone method")
        _require_type(self.season, Season, "zone season")
        _require_type(self.resource, ResourceReference, "zone resource")
        _require_type(self.durations_s, tuple, "zone durations")
        _require_type(self.area_bounds_require_coverage, bool, "coverage-dependent area bounds")
        if not self.zone_id.strip():
            raise ValueError("zone ID must be nonblank")
        to_area_polygon(self.region, AREA_CRS)
        to_area_polygon(self.coverage, AREA_CRS)
        if not region_within_coverage(self.region, self.coverage):
            raise ValueError("zone region must be contained in its declared source coverage")
        if (
            not self.durations_s
            or len(set(self.durations_s)) != len(self.durations_s)
            or any(type(value) is not int or value <= 0 for value in self.durations_s)
        ):
            raise ValueError("zone rule requires unique positive integer durations")
        limits = (self.min_area_km2, self.max_area_km2, self.boundary_uncertainty_m)
        if any(isinstance(value, bool) or not isfinite(value) or value < 0 for value in limits):
            raise ValueError("zone rule requires finite nonnegative area and uncertainty")
        if self.min_area_km2 > self.max_area_km2:
            raise ValueError("zone rule area bounds are inverted")


@dataclass(frozen=True, slots=True)
class ApplicabilityDecision:
    """Rule outcome and supporting evidence for a catchment and duration."""

    method: Method
    season: Season
    duration_s: int
    zone_id: str | None
    applicability: Applicability
    zone_availability: Availability
    reason: str
    resource: ResourceReference | None = None
    overlap_fraction: float | None = None
    coverage_fraction: float | None = None


def _fraction(polygon: Polygonal, region: Polygonal) -> float | None:
    """Return an area fraction, or None for numerically unresolved partial overlap."""
    if region.covers(polygon):
        return 1.0
    if not polygon.relate_pattern(region, "T********"):
        # Disjoint interiors have zero area in common, including boundary contact.
        return 0.0
    fraction = float(polygon.intersection(region).area / polygon.area)
    return fraction if 0.0 < fraction < 1.0 else None


def _near_boundary(geometry: BaseGeometry, rule: ZoneRule) -> bool:
    return (
        geometry.distance(rule.region.boundary) <= rule.boundary_uncertainty_m
        or geometry.distance(rule.coverage.boundary) <= rule.boundary_uncertainty_m
    )


def _evaluate(catchment: ResolvedCatchment, rule: ZoneRule, duration_s: int) -> ApplicabilityDecision:
    def decision(
        status: Applicability,
        reason: str,
        overlap: float | None = None,
        coverage: float | None = None,
    ) -> ApplicabilityDecision:
        return ApplicabilityDecision(
            rule.method,
            rule.season,
            duration_s,
            rule.zone_id,
            status,
            Availability.READY,
            reason,
            rule.resource,
            overlap,
            coverage,
        )

    outside_area = not rule.min_area_km2 <= catchment.area_km2 <= rule.max_area_km2
    if outside_area and not rule.area_bounds_require_coverage:
        return decision(Applicability.NOT_APPLICABLE, "outside_qualified_area_range")
    polygon = catchment.geometry
    if polygon is None:
        if catchment.sample_point is None:
            return decision(Applicability.UNCERTAIN, "no_spatial_geometry")
        point = catchment.sample_point
        if not rule.coverage.covers(point):
            return decision(Applicability.UNCERTAIN, "screening_point_outside_source_coverage")
        if _near_boundary(point, rule):
            return decision(Applicability.UNCERTAIN, "screening_point_near_boundary")
        reason = "screening_point_inside_zone" if rule.region.covers(point) else "screening_point_outside_zone"
        return decision(Applicability.UNCERTAIN, reason)
    overlap = _fraction(polygon, rule.region)
    coverage = _fraction(polygon, rule.coverage)
    if catchment.screening:
        return decision(Applicability.UNCERTAIN, "approximate_footprint", overlap, coverage)
    if coverage != 1.0:
        return decision(Applicability.UNCERTAIN, "incomplete_source_coverage", overlap, coverage)
    if outside_area:
        return decision(Applicability.NOT_APPLICABLE, "outside_qualified_area_range", overlap, coverage)
    if overlap not in (0.0, 1.0):
        return decision(Applicability.UNCERTAIN, "partial_zone_overlap", overlap, coverage)
    if _near_boundary(polygon, rule):
        return decision(Applicability.UNCERTAIN, "boundary_contact_or_uncertainty", overlap, coverage)
    if overlap == 1.0:
        if rule.duration_constraint is not None:
            status, reason = rule.duration_constraint.evaluate(polygon, duration_s, rule.boundary_uncertainty_m)
            return decision(status, reason, overlap, coverage)
        return decision(Applicability.APPLICABLE, "fully_inside_qualified_zone", overlap, coverage)
    if polygon.disjoint(rule.region):
        return decision(Applicability.NOT_APPLICABLE, "outside_qualified_zone", overlap, coverage)
    return decision(Applicability.UNCERTAIN, "partial_zone_overlap", overlap, coverage)


def evaluate_applicability(
    catchment: ResolvedCatchment,
    method: Method,
    season: Season,
    duration_s: int,
    rules: tuple[ZoneRule, ...],
    *,
    absent_zone_availability: Availability = Availability.MISSING,
) -> tuple[ApplicabilityDecision, ...]:
    """Return every supplied zone candidate, with duration/coverage uncertainty preserved.

    Parameters
    ----------
    catchment : ResolvedCatchment
        Geometry and evidence for the assessed footprint.
    method : Method
        Rainfall method whose zones are to be checked.
    season : Season
        Seasonal selection for matching rules.
    duration_s : int
        Positive storm duration in seconds.
    rules : tuple of ZoneRule
        Admitted spatial rules for the requested resource version.
    absent_zone_availability : Availability, optional
        Resource classification when no rule matches.

    Returns
    -------
    tuple of ApplicabilityDecision
        Matching decisions or an explicit record of missing rules.

    Notes
    -----
    The caller must supply only admitted rules for the requested resource version.
    Absence is not a scientific determination of inapplicability. READY applies
    only to the zone evidence, never to the rainfall calculation.
    """
    if type(duration_s) is not int or duration_s <= 0:
        raise ValueError("duration_s must be a positive integer")
    matching = tuple(rule for rule in rules if rule.method == method and rule.season == season)
    if absent_zone_availability not in (
        Availability.MISSING,
        Availability.INCOMPATIBLE,
        Availability.NOT_ADMITTED,
        Availability.NOT_ASSESSED,
    ):
        raise ValueError("absence must use an unavailable or unassessed resource state")
    if not matching:
        return (
            ApplicabilityDecision(
                method,
                season,
                duration_s,
                None,
                Applicability.NOT_ASSESSED,
                absent_zone_availability,
                "no_qualified_zone_rule",
            ),
        )
    by_zone: dict[str, list[ZoneRule]] = {}
    for rule in matching:
        by_zone.setdefault(rule.zone_id, []).append(rule)
    decisions: list[ApplicabilityDecision] = []
    for zone_id, group in by_zone.items():
        durations = [duration for rule in group for duration in rule.durations_s]
        if len(set(durations)) != len(durations):
            raise ValueError("overlapping duration rules for the same method, zone and season")
        qualified = [rule for rule in group if duration_s in rule.durations_s]
        if qualified:
            decisions.append(_evaluate(catchment, qualified[0], duration_s))
        else:
            decisions.append(
                ApplicabilityDecision(
                    method,
                    season,
                    duration_s,
                    zone_id,
                    Applicability.NOT_ASSESSED,
                    Availability.NOT_ASSESSED,
                    "duration_not_qualified",
                )
            )
    return tuple(decisions)


def evaluate_candidates(
    catchment: ResolvedCatchment,
    methods: tuple[Method, ...],
    seasons: tuple[Season, ...],
    durations_s: tuple[int, ...],
    rules: tuple[ZoneRule, ...],
) -> tuple[ApplicabilityDecision, ...]:
    """Evaluate explicit combinations; automatic domain discovery is a later provider responsibility."""
    if not methods or not seasons or not durations_s:
        raise ValueError("candidate evaluation requires explicit methods, seasons and durations")
    if any(len(set(values)) != len(values) for values in (methods, seasons, durations_s)):
        raise ValueError("candidate dimensions must not contain duplicates")
    return tuple(
        decision
        for method in methods
        for season in seasons
        for duration in durations_s
        for decision in evaluate_applicability(catchment, method, season, duration, rules)
    )
