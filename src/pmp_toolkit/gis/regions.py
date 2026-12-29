"""Bind native BoM geometries and derive qualified regional applicability rules."""

# GIS library type information is incomplete, as in the shared GIS foundation.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass
from math import hypot

import shapely
from pyproj import CRS
from shapely.geometry import GeometryCollection, LineString, MultiLineString, MultiPolygon, Point, Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize_full

from pmp_toolkit.core.models import (
    Applicability,
    Method,
    ResourceReference,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import IncompatibleResource, NotAdmitted
from pmp_toolkit.data.vector import VectorLayer
from pmp_toolkit.gis.applicability import ZoneRule, region_within_coverage
from pmp_toolkit.gis.catchments import (
    AREA_CRS,
    Polygonal,
    apply_transform,
    offline_transformer,
    to_area_polygon,
    validate_polygon,
)
from pmp_toolkit.gis.qualification import DurationBand, FaceControl, Qualification, ZoneRole
from pmp_toolkit.methods import gtsmr
from pmp_toolkit.methods.gsdm import dda

SOURCE_CRS = "EPSG:4283"
THREE_HOURS = 10_800
SIX_HOURS = 21_600
ANNUAL = Season(SeasonKind.ANNUAL)
SUMMER = Season(SeasonKind.SUMMER)
WINTER = Season(SeasonKind.WINTER)


def _polygons(geometry: BaseGeometry) -> tuple[Polygonal, ...]:
    """Extract the area-bearing components of an explicit overlay, never repair geometry."""
    if geometry.is_empty:
        return ()
    if isinstance(geometry, (Polygon, MultiPolygon)):
        return (validate_polygon(geometry),)
    if isinstance(geometry, GeometryCollection):
        return tuple(part for child in geometry.geoms for part in _polygons(child))
    return ()


def _union(polygons: tuple[Polygonal, ...]) -> Polygonal:
    if not polygons:
        raise IncompatibleResource("No qualified polygon coverage")
    return validate_polygon(shapely.union_all(polygons))


def _line(geometry: BaseGeometry) -> LineString | MultiLineString:
    if not isinstance(geometry, (LineString, MultiLineString)) or geometry.is_empty or not geometry.is_valid:
        raise IncompatibleResource("Expected valid native duration-limit linework")
    return geometry


def _project_line(geometry: BaseGeometry) -> LineString | MultiLineString:
    # Same source-edge resolution and PROJ operation policy as the shared polygon path.
    transformer = offline_transformer(CRS.from_epsg(4283), AREA_CRS)
    return _line(apply_transform(shapely.segmentize(_line(geometry), 0.01), transformer))


def _bound_layers(
    zones: VectorLayer,
    limits: VectorLayer,
    qualification: Qualification,
    qualification_resource: ResourceReference | None,
) -> tuple[dict[ZoneRole, Polygonal], dict[str, LineString | MultiLineString]]:
    if (zones.layer, limits.layer) != ("pmp_zones", "gsdm_limits"):
        raise IncompatibleResource("Unexpected canonical BoM vector layer names")
    if any(CRS.from_user_input(layer.crs) != CRS.from_epsg(4283) for layer in (zones, limits)):
        raise IncompatibleResource("BoM applicability requires the adopted GDA94 source assignment")
    for layer in (zones, limits):
        if layer.resource.sha256 != qualification.geopackage_sha256:
            raise NotAdmitted("The qualified vector snapshot differs from the selected installed resource")
        if qualification.manifest_sha256 is None:
            if qualification_resource is None or qualification_resource.pack != layer.resource.pack:
                raise NotAdmitted(
                    "A qualification without a vector manifest pin must share the installed vector profile"
                )
        elif layer.resource.pack.manifest_sha256 != qualification.manifest_sha256:
            raise NotAdmitted("The qualified vector manifest differs from the selected installed resource")
    if zones.resource.pack != limits.resource.pack:
        raise IncompatibleResource("Both canonical layers must belong to the same qualified profile")
    if zones.fields != ("PMP_ZONE", "Area") or limits.fields != ("GSDM_Limit",):
        raise IncompatibleResource("Unexpected BoM vector attribute contract")
    by_fid = {feature.fid: feature for feature in zones.features}
    if set(by_fid) != {binding.fid for binding in qualification.features}:
        raise IncompatibleResource("Method-zone feature IDs differ from the reviewed inventory")
    polygons: dict[ZoneRole, Polygonal] = {}
    for binding in qualification.features:
        feature = by_fid[binding.fid]
        expected = (binding.label, binding.area)
        if feature.attributes != expected or any(
            type(a) is not type(b) for a, b in zip(feature.attributes, expected, strict=True)
        ):
            raise IncompatibleResource(f"Raw attributes differ from qualified method-zone feature {binding.fid}")
        polygons[binding.role] = validate_polygon(shapely.from_wkb(feature.wkb))
    linework: dict[str, LineString | MultiLineString] = {}
    for feature in limits.features:
        (label,) = feature.attributes
        if not isinstance(label, str) or label in linework:
            raise IncompatibleResource("Invalid or duplicate GSDM limit label")
        linework[label] = _line(shapely.from_wkb(feature.wkb))
    if set(linework) != {"3 hour Limit Line", "6 hour Limit Line", "30° South Limit Line"}:
        raise IncompatibleResource("Unexpected native GSDM duration-limit labels")
    return polygons, linework


@dataclass(frozen=True, slots=True)
class IntermediateFace:
    """Region bounded by the three-hour and six-hour GSDM lines."""

    region: Polygonal
    three: LineString | MultiLineString
    six: LineString | MultiLineString


@dataclass(frozen=True, slots=True)
class GsdmDurationConstraint:
    """Reviewed distance interpretation; bounds apply to the whole resolved catchment."""

    six_hour_region: Polygonal
    intermediate: tuple[IntermediateFace, ...]
    interpolate: bool

    def evaluate(self, polygon: Polygonal, duration_s: int, uncertainty_m: float) -> tuple[Applicability, str]:
        """Classify the polygon at a duration in seconds with boundary uncertainty in metres."""
        if self.six_hour_region.covers(polygon):
            if polygon.distance(self.six_hour_region.boundary) <= uncertainty_m:
                return Applicability.UNCERTAIN, "gsdm_six_hour_boundary"
            return Applicability.APPLICABLE, "qualified_six_hour_region"
        matches = [face for face in self.intermediate if face.region.covers(polygon)]
        if len(matches) != 1 or polygon.distance(matches[0].region.boundary) <= uncertainty_m:
            return Applicability.UNCERTAIN, "gsdm_duration_band_overlap_or_boundary"
        if not self.interpolate:
            return Applicability.UNCERTAIN, "gsdm_intermediate_distance_policy_unqualified"
        face = matches[0]
        west, south, east, north = polygon.bounds
        diameter_bound = hypot(east - west, north - south)
        d3, d6 = polygon.distance(face.three), polygon.distance(face.six)
        low3, low6 = max(0.0, d3 - uncertainty_m), max(0.0, d6 - uncertainty_m)
        high3, high6 = d3 + diameter_bound + uncertainty_m, d6 + diameter_bound + uncertainty_m
        lower = THREE_HOURS + THREE_HOURS * low3 / (low3 + high6)
        upper = THREE_HOURS + THREE_HOURS * high3 / (high3 + low6)
        detail = f"gsdm_intermediate_limit_bounds_s=[{lower:.6f},{upper:.6f}]"
        if duration_s <= lower:
            return Applicability.APPLICABLE, detail
        if duration_s > upper:
            return Applicability.NOT_APPLICABLE, detail
        return Applicability.UNCERTAIN, detail


def _duration_faces(
    coverage: Polygonal,
    three: LineString | MultiLineString,
    six: LineString | MultiLineString,
    controls: tuple[FaceControl, ...],
) -> tuple[tuple[Polygonal, DurationBand], ...]:
    if three.intersects(six):
        raise IncompatibleResource("Three- and six-hour limit lines intersect")
    # Use the actual native lines. No snapping, invented closures or buffering.
    noded = shapely.union_all((coverage.boundary, three.intersection(coverage), six.intersection(coverage)))
    polygons, cuts, dangles, invalid = polygonize_full(shapely.get_parts(noded))
    if not cuts.is_empty or not dangles.is_empty or not invalid.is_empty:
        raise IncompatibleResource("Native duration lines do not partition the qualified coverage exactly")
    faces = tuple(validate_polygon(face) for face in polygons.geoms if coverage.covers(face.representative_point()))
    if not _union(faces).equals(coverage):
        raise IncompatibleResource("Duration faces do not reproduce the qualified source coverage")
    classified: list[tuple[Polygonal, DurationBand]] = []
    used: set[int] = set()
    for face in faces:
        inside = tuple(i for i, c in enumerate(controls) if face.contains(Point(c.longitude, c.latitude)))
        bands = {controls[i].band for i in inside}
        if len(bands) != 1:
            raise IncompatibleResource("Each duration face needs unambiguous reviewed interior controls")
        band = bands.pop()
        touches_three = face.boundary.intersection(three).length > 0
        touches_six = face.boundary.intersection(six).length > 0
        if (
            (band is DurationBand.THREE and touches_six)
            or (band is DurationBand.SIX and touches_three)
            or (band is DurationBand.INTERMEDIATE and not (touches_three and touches_six))
        ):
            raise IncompatibleResource("Duration face controls contradict the native boundary topology")
        classified.append((face, band))
        used.update(inside)
    if len(used) != len(controls) or {band for _, band in classified} != set(DurationBand):
        raise IncompatibleResource("Incomplete or unused GSDM face controls")
    return tuple(classified)


def _gsdm_rules(
    native_regions: tuple[Polygonal, ...],
    projected_coverage: Polygonal,
    lines: dict[str, LineString | MultiLineString],
    qualification: Qualification,
    resource: ResourceReference,
    durations_s: tuple[int, ...] | None,
) -> tuple[ZoneRule, ...]:
    three, six, latitude = (lines[key] for key in ("3 hour Limit Line", "6 hour Limit Line", "30° South Limit Line"))
    winter_qualified = all(float(y) == -30.0 for _, y in shapely.get_coordinates(latitude))
    faces = (
        _duration_faces(_union(native_regions), three, six, qualification.controls) if qualification.controls else ()
    )
    # Clip in the rule CRS. Projecting an already noded union can invalidate
    # almost-coincident source edges that were originally projected separately.
    bounds = AREA_CRS.area_of_use
    if bounds is None:
        raise IncompatibleResource("Australian Albers has no geographic bounds")
    southern_mask = (
        to_area_polygon(box(bounds.west, bounds.south, bounds.east, -30), SOURCE_CRS) if winter_qualified else None
    )
    long_parts: list[Polygonal] = []
    southern_long_parts: list[Polygonal] = []
    six_parts: list[Polygonal] = []
    intermediate: list[IntermediateFace] = []
    southern_parts = _polygons(projected_coverage.intersection(southern_mask)) if southern_mask is not None else ()
    for face, band in faces:
        if band is DurationBand.THREE:
            continue
        # Independent segmentization of a partition face can produce
        # different projected chords along the original source boundary.
        # Intersect with the independently projected coverage; never expand it.
        projected = _union(_polygons(to_area_polygon(face, SOURCE_CRS).intersection(projected_coverage)))
        long_parts.append(projected)
        if southern_mask is not None:
            southern_long_parts.extend(_polygons(projected.intersection(southern_mask)))
        if band is DurationBand.SIX:
            six_parts.append(projected)
        elif band is DurationBand.INTERMEDIATE:
            intermediate.append(
                IntermediateFace(
                    projected,
                    _project_line(face.boundary.intersection(three)),
                    _project_line(face.boundary.intersection(six)),
                )
            )
    coverage = projected_coverage
    requested = {d for d in durations_s or () if dda.DURATIONS_S[0] <= d <= SIX_HOURS}
    axis = tuple(sorted(set(dda.DURATIONS_S) | requested))
    short_axis = tuple(d for d in axis if d <= THREE_HOURS)
    long_axis = tuple(d for d in axis if d > THREE_HOURS)
    constraint = (
        GsdmDurationConstraint(_union(tuple(six_parts)), tuple(intermediate), qualification.distance_policy is not None)
        if six_parts
        else None
    )
    rules: list[ZoneRule] = []

    def add(season: Season, region: Polygonal | None, longer: Polygonal | None, max_area: float) -> None:
        if region is None:
            return
        rules.append(
            ZoneRule(
                Method.GSDM,
                season,
                "short-duration",
                region,
                coverage,
                short_axis,
                0,
                max_area,
                qualification.duration_uncertainty_m,
                resource,
            )
        )
        if longer is not None and constraint is not None:
            rules.append(
                ZoneRule(
                    Method.GSDM,
                    season,
                    "short-duration",
                    longer,
                    coverage,
                    long_axis,
                    0,
                    max_area,
                    qualification.duration_uncertainty_m,
                    resource,
                    constraint,
                )
            )

    southern_region = _union(southern_parts) if southern_parts else None
    southern_long = _union(tuple(southern_long_parts)) if southern_long_parts else None
    add(ANNUAL, coverage, _union(tuple(long_parts)) if long_parts else None, 1000)
    add(WINTER, southern_region, southern_long, 500)
    # The monthly path remains a separate explicit seasonal adjustment, not an annual replay.
    for month in range(4, 12):
        add(Season(SeasonKind.MONTHLY, month), southern_region, southern_long, 500)
    return tuple(rules)


def method_rules(
    regions: dict[ZoneRole, Polygonal],
    coverage: Polygonal,
    qualification: Qualification,
    resource: ResourceReference,
) -> tuple[ZoneRule, ...]:
    """Construct long-duration method rules for qualified projected regions."""
    inland = regions[ZoneRole.INLAND]
    coastal = regions[ZoneRole.COASTAL]
    if qualification.inland_precedence:
        coastal = validate_polygon(coastal.difference(inland))
    wa = regions[ZoneRole.WA_TRANSITION]
    east = regions[ZoneRole.COASTAL_TRANSITION]
    swwa = regions[ZoneRole.SWWA]
    coastal = _union((coastal, swwa, east, *((wa,) if qualification.wa_tropical_zone == "coastal" else ())))
    inland = _union((inland, *((wa,) if qualification.wa_tropical_zone == "inland" else ())))
    tropical_coverage = coverage
    if qualification.wa_tropical_zone is None:
        # The 2003 report and guidebook worksheet disagree. Do not decide by geometry order.
        tropical_coverage = validate_polygon(coverage.difference(wa))
        coastal = validate_polygon(coastal.difference(wa))
        inland = validate_polygon(inland.difference(wa))
    # Other coastal winter estimates need special BoM material. SW WA's
    # qualified coverage must not scientifically exclude them.
    winter_coverage = validate_polygon(coverage.difference(coastal.difference(swwa)))
    # Intersecting already contained unions can re-node shared edges and
    # introduce slivers. Clip only material overhangs. ZoneRule validates
    # the result against the original coverage in either case.
    if not region_within_coverage(coastal, tropical_coverage):
        coastal = _union(_polygons(coastal.intersection(tropical_coverage)))
    if not region_within_coverage(inland, tropical_coverage):
        inland = _union(_polygons(inland.intersection(tropical_coverage)))
    rules: list[ZoneRule] = []
    for zone, region, season, kind in (
        ("coastal", coastal, ANNUAL, gtsmr.TableKind.COASTAL_ANNUAL),
        ("coastal", coastal, SUMMER, gtsmr.TableKind.COASTAL_ANNUAL),
        ("inland", inland, ANNUAL, gtsmr.TableKind.INLAND_ANNUAL),
        ("inland", inland, SUMMER, gtsmr.TableKind.INLAND_ANNUAL),
        ("swwa", swwa, WINTER, gtsmr.TableKind.SWWA_WINTER),
    ):
        rules.append(
            ZoneRule(
                Method.GTSMR,
                season,
                zone,
                region,
                winter_coverage if zone == "swwa" else tropical_coverage,
                gtsmr.standard_durations(kind),
                1,
                150_000,
                qualification.zone_uncertainty_m,
                resource,
            )
        )
    # Coastal winter outside SW WA requires special source data. Retain unresolved
    # method/season cases rather than borrowing the SW WA table's duration domain.
    gsam_regions = {
        ZoneRole.GSAM_COASTAL: _union((regions[ZoneRole.GSAM_COASTAL], east)),
        ZoneRole.GSAM_INLAND: regions[ZoneRole.GSAM_INLAND],
    }
    if ZoneRole.TASMANIA_ENVELOPE in regions:
        # HRS7 defines the west-coast domain as the part of Tasmania outside
        # the GSAM Coastal Zone. The envelope itself overlaps eastern Tasmania.
        regions = {
            **regions,
            ZoneRole.WCTAS: validate_polygon(
                regions[ZoneRole.TASMANIA_ENVELOPE].difference(regions[ZoneRole.GSAM_COASTAL])
            ),
        }
    for domain in qualification.external_domains:
        if domain.role not in regions:
            raise IncompatibleResource("External domain refers to an unclassified source feature")
        if domain.role in gsam_regions:
            zone = "coastal" if domain.role is ZoneRole.GSAM_COASTAL else "inland"
            method, region = Method.GSAM, gsam_regions[domain.role]
        else:
            method, zone, region = Method.WCTAS, "wctas", regions[domain.role]
        for duration in domain.durations_s:
            # An unqualified peer GSAM region cannot establish exclusion. Preserve
            # fully qualified overlaps while excluding only its unknown-only area.
            domain_coverage = coverage
            rule_region = region
            if method is Method.GSAM:
                for peer, peer_region in gsam_regions.items():
                    if peer is not domain.role and not any(
                        candidate.role is peer
                        and candidate.season == domain.season
                        and duration in candidate.durations_s
                        for candidate in qualification.external_domains
                    ):
                        domain_coverage = validate_polygon(domain_coverage.difference(peer_region.difference(region)))
                # Ordinary GSAM domains establish neither eligibility nor exclusion
                # within the WA transition, even where native features overlap.
                coverage_parts = _polygons(domain_coverage.difference(wa))
                if not coverage_parts:
                    continue
                domain_coverage = _union(coverage_parts)
                region_parts = _polygons(region.intersection(domain_coverage))
                if not region_parts:
                    continue
                rule_region = _union(region_parts)
            rules.append(
                ZoneRule(
                    method,
                    domain.season,
                    zone,
                    rule_region,
                    domain_coverage,
                    (duration,),
                    domain.min_area_km2,
                    domain.max_area_km2,
                    qualification.zone_uncertainty_m,
                    resource,
                    area_bounds_require_coverage=True,
                )
            )
    return tuple(rules)


def wa_transition_rules(
    regions: dict[ZoneRole, Polygonal],
    coverage: Polygonal,
    qualification: Qualification,
    resource: ResourceReference,
) -> tuple[ZoneRule, ...]:
    """Apply the separately qualified WA transition to projected regions."""
    if qualification.wa_tropical_zone != "coastal":
        raise NotAdmitted("WA transition requires the corrected Coastal GTSMR interpretation")
    region = regions[ZoneRole.WA_TRANSITION]
    if not region_within_coverage(region, coverage):
        # The projected union can have small gaps along the source edge.
        # Subtract only the overhang. Re-intersecting the entire boundary
        # can introduce slivers outside the original WA polygon.
        clipped = _union(_polygons(region.difference(region.difference(coverage))))
        if not region_within_coverage(clipped, region):
            raise IncompatibleResource("Clipped transition exceeds the WA source region")
        region = clipped  # ZoneRule independently checks the unchanged coverage.
    rules = [
        ZoneRule(
            Method.GTSMR,
            season,
            "coastal",
            region,
            coverage,
            gtsmr.standard_durations(gtsmr.TableKind.COASTAL_ANNUAL),
            1,
            150_000,
            qualification.zone_uncertainty_m,
            resource,
        )
        for season in (ANNUAL, SUMMER)
    ]
    # Ordinary role-wide GSAM domains are not WA transition evidence.
    rules.extend(
        ZoneRule(
            Method.GSAM,
            domain.season,
            "inland",
            region,
            coverage,
            domain.durations_s,
            domain.min_area_km2,
            domain.max_area_km2,
            qualification.zone_uncertainty_m,
            resource,
            area_bounds_require_coverage=True,
        )
        for domain in qualification.external_domains
        if domain.role is ZoneRole.WA_TRANSITION
    )
    return tuple(rules)


def regional_rules(
    zones: VectorLayer,
    limits: VectorLayer,
    qualification: Qualification,
    qualification_resource: ResourceReference | None,
    *,
    durations_s: tuple[int, ...] | None,
    wa_transition_only: bool,
) -> tuple[tuple[ZoneRule, ...], str]:
    """Bind both layers to their reviewed edition and report the GSDM duration status."""
    native, lines = _bound_layers(zones, limits, qualification, qualification_resource)
    classified = {role: polygon for role, polygon in native.items() if role is not ZoneRole.UNCLASSIFIED}
    regions = {role: to_area_polygon(polygon, SOURCE_CRS) for role, polygon in classified.items()}
    projected_coverage = _union(tuple(regions.values()))
    if wa_transition_only:
        rules = wa_transition_rules(regions, projected_coverage, qualification, zones.resource)
        duration_status = "not assessed in WA transition route"
    else:
        rules = method_rules(regions, projected_coverage, qualification, zones.resource)
        duration_status = "qualified controls" if qualification.controls else "three-hour floor only"
        try:
            short_rules = _gsdm_rules(
                tuple(classified.values()), projected_coverage, lines, qualification, limits.resource, durations_s
            )
        except IncompatibleResource as error:
            # Invalid line topology must not suppress independently qualified long-duration cases.
            short_rules = ()
            duration_status = f"blocked: {error}"
        rules = (*rules, *short_rules)
    return rules, duration_status
