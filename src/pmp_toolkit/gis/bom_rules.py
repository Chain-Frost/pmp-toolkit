"""Load explicitly qualified BoM applicability from the two native prepared layers."""

# GIS library type information is incomplete, as in the shared GIS foundation.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from hashlib import sha256
from math import hypot, isfinite
from pathlib import Path
from typing import cast

import shapely
from pyproj import CRS
from shapely.geometry import GeometryCollection, LineString, MultiLineString, MultiPolygon, Point, Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize_full

from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    Availability,
    Diagnostic,
    Method,
    ResourceReference,
    Season,
    SeasonKind,
    Severity,
)
from pmp_toolkit.data.contract import (
    AmbiguousResource,
    IncompatibleResource,
    MissingResource,
    NotAdmitted,
    PackError,
    read_json,
)
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.data.vector import VectorLayer, read_vector
from pmp_toolkit.gis.applicability import ZoneRule, region_within_coverage
from pmp_toolkit.gis.catchments import (
    AREA_CRS,
    Polygonal,
    apply_transform,
    offline_transformer,
    require_offline,
    to_area_polygon,
    validate_polygon,
)
from pmp_toolkit.gis.vector import VectorBatch
from pmp_toolkit.methods import gsam, gtsmr
from pmp_toolkit.methods.gsdm import dda
from pmp_toolkit.workflow import CandidateOptions, FactorRoute, RuleAssessmentRun, assess_with_rules

ZONE_ID = "bom.pmp.method-zones"
ZONE_SCHEMA = "bom.pmp.method-zones-v1"
LIMIT_ID = "bom.gsdm.duration-limits"
LIMIT_SCHEMA = "bom.gsdm.duration-limits-v1"
RULE_ID = "bom.pmp.applicability-rules"
RULE_SCHEMA = "bom.pmp.applicability-rules-v1"
SOURCE_CRS = "EPSG:4283"
THREE_HOURS = 10_800
SIX_HOURS = 21_600
DISTANCE_POLICY = "albers-nearest-adjacent-lines-whole-catchment-bounds-v1"
ANNUAL = Season(SeasonKind.ANNUAL)
SUMMER = Season(SeasonKind.SUMMER)
WINTER = Season(SeasonKind.WINTER)


class ZoneRole(StrEnum):
    COASTAL = "gtsmr-coastal"
    INLAND = "gtsmr-inland"
    SWWA = "swwa-winter"
    GSAM_COASTAL = "gsam-coastal"
    GSAM_INLAND = "gsam-inland"
    COASTAL_TRANSITION = "coastal-transition"
    WA_TRANSITION = "wa-transition"
    WCTAS = "wctas"
    TASMANIA_ENVELOPE = "tasmania-envelope"
    UNCLASSIFIED = "unclassified"


class DurationBand(StrEnum):
    THREE = "three"
    INTERMEDIATE = "intermediate"
    SIX = "six"


@dataclass(frozen=True, slots=True)
class FeatureBinding:
    fid: int
    label: str
    area: int | float
    role: ZoneRole


@dataclass(frozen=True, slots=True)
class FaceControl:
    longitude: float
    latitude: float
    band: DurationBand


@dataclass(frozen=True, slots=True)
class ExternalDomain:
    role: ZoneRole
    season: Season
    durations_s: tuple[int, ...]
    min_area_km2: float
    max_area_km2: float
    evidence: str


@dataclass(frozen=True, slots=True)
class Qualification:
    reference: str
    manifest_sha256: str | None
    geopackage_sha256: str
    features: tuple[FeatureBinding, ...]
    zone_uncertainty_m: float
    duration_uncertainty_m: float
    wa_tropical_zone: str | None
    inland_precedence: bool
    controls: tuple[FaceControl, ...]
    distance_policy: str | None
    external_domains: tuple[ExternalDomain, ...]


@dataclass(frozen=True, slots=True)
class AustralianRules:
    rules: tuple[ZoneRule, ...]
    resources: tuple[ResourceReference, ...]
    qualification_reference: str


def _object(value: object, fields: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Expected an applicability qualification object")
    result = cast(dict[str, object], value)
    if set(result) != fields:
        raise ValueError(f"Unexpected or missing qualification fields: {set(result) ^ fields}")
    return result


def _array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("Expected a qualification array")
    return cast(list[object], value)


def _text(value: object, *, blank: bool = False) -> str:
    if not isinstance(value, str) or (not blank and not value.strip()):
        raise ValueError("Expected qualification text")
    return value


def _integer(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("Expected an integer qualification value")
    return value


def _number(value: object) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError("Expected a finite numeric qualification value")
    try:
        finite = isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError("Expected a finite numeric qualification value")
    return value


def _feature(value: object) -> FeatureBinding:
    item = _object(value, {"fid", "label", "area", "role"})
    return FeatureBinding(
        _integer(item["fid"]), _text(item["label"], blank=True), _number(item["area"]), ZoneRole(_text(item["role"]))
    )


def _control(value: object) -> FaceControl:
    item = _object(value, {"longitude", "latitude", "band"})
    x, y = _number(item["longitude"]), _number(item["latitude"])
    if not -180 <= x <= 180 or not -90 <= y <= 90:
        raise ValueError("Duration control outside geographic coordinate bounds")
    return FaceControl(x, y, DurationBand(_text(item["band"])))


def _external(value: object, *, allow_wa_transition: bool = False) -> ExternalDomain:
    item = _object(value, {"role", "season", "durations_s", "min_area_km2", "max_area_km2", "evidence"})
    role = ZoneRole(_text(item["role"]))
    if role not in (ZoneRole.GSAM_COASTAL, ZoneRole.GSAM_INLAND, ZoneRole.WCTAS) and not (
        allow_wa_transition and role is ZoneRole.WA_TRANSITION
    ):
        raise ValueError("External domain must identify GSAM or WCTas, or explicitly scoped WA transition")
    durations = tuple(_integer(d) for d in _array(item["durations_s"]))
    low, high = _number(item["min_area_km2"]), _number(item["max_area_km2"])
    if not durations or len(set(durations)) != len(durations) or not 0 <= low <= high:
        raise ValueError("Invalid external applicability domain")
    if role is ZoneRole.WA_TRANSITION:
        # These are engine bounds, NOT a source qualification for WA.
        if (
            item["season"] != "annual"
            or not 1 <= low <= high <= 40_000
            or any(d not in gsam.WORKSHEET_DURATIONS_S for d in durations)
        ):
            raise ValueError("WA GSAM requires annual, source-standard preliminary durations within engine bounds")
    elif role is ZoneRole.WCTAS:
        if any(not 86_400 <= d <= 259_200 for d in durations):
            raise ValueError("WCTas duration outside the documented 24–72 h range")
    elif not 1 <= low <= high <= 40_000 or any(not 43_200 <= d <= 345_600 for d in durations):
        raise ValueError("GSAM domain outside the ordinary 2005 guidebook area/duration envelope")
    return ExternalDomain(
        role, Season(SeasonKind(_text(item["season"]))), durations, low, high, _text(item["evidence"])
    )


def _qualification(value: object, *, allow_wa_transition: bool = False) -> Qualification:
    item = _object(
        value,
        {
            "schema_version",
            "review",
            "vector_manifest_sha256",
            "geopackage_sha256",
            "features",
            "zone_uncertainty_m",
            "duration_uncertainty_m",
            "wa_tropical_zone",
            "inland_precedence",
            "gsdm_controls",
            "gsdm_distance_policy",
            "external_domains",
        },
    )
    if _integer(item["schema_version"]) != 1:
        raise IncompatibleResource("Unsupported applicability qualification version")
    features = tuple(_feature(value) for value in _array(item["features"]))
    if len(features) != 8 or len({feature.fid for feature in features}) != 8:
        raise ValueError("The reviewed native edition requires eight distinct feature IDs")
    if len({feature.role for feature in features}) != 8:
        raise ValueError("Each native feature requires a distinct reviewed role")
    required = set(ZoneRole) - {ZoneRole.WCTAS, ZoneRole.TASMANIA_ENVELOPE, ZoneRole.UNCLASSIFIED}
    if not required <= {feature.role for feature in features}:
        raise ValueError("Missing primary method or transition role")
    uncertainty = _number(item["zone_uncertainty_m"]), _number(item["duration_uncertainty_m"])
    if min(uncertainty) < 0:
        raise ValueError("Boundary uncertainties must be nonnegative")
    wa = None if item["wa_tropical_zone"] is None else _text(item["wa_tropical_zone"])
    if wa not in (None, "coastal", "inland"):
        raise ValueError("WA transition requires an explicit reviewed tropical zone or null")
    precedence = item["inland_precedence"]
    if not isinstance(precedence, bool):
        raise ValueError("Inland precedence must be an explicit reviewed boolean")
    controls = tuple(_control(value) for value in _array(item["gsdm_controls"]))
    policy = None if item["gsdm_distance_policy"] is None else _text(item["gsdm_distance_policy"])
    if policy not in (None, DISTANCE_POLICY) or (policy is not None and not controls):
        raise ValueError("Unrecognised or unsupported GSDM distance policy")
    external = tuple(
        _external(value, allow_wa_transition=allow_wa_transition) for value in _array(item["external_domains"])
    )
    keys = [(domain.role, domain.season, d) for domain in external for d in domain.durations_s]
    if len(set(keys)) != len(keys):
        raise ValueError("Overlapping external applicability duration domains")
    return Qualification(
        _text(item["review"]),
        None if item["vector_manifest_sha256"] is None else _text(item["vector_manifest_sha256"]),
        _text(item["geopackage_sha256"]),
        features,
        *uncertainty,
        wa,
        precedence,
        controls,
        policy,
        external,
    )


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


def _method_rules(
    regions: dict[ZoneRole, Polygonal],
    coverage: Polygonal,
    qualification: Qualification,
    resource: ResourceReference,
) -> tuple[ZoneRule, ...]:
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


def _wa_transition_rules(
    regions: dict[ZoneRole, Polygonal],
    coverage: Polygonal,
    qualification: Qualification,
    resource: ResourceReference,
) -> tuple[ZoneRule, ...]:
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


def load_australian_rules(
    registries: RegistrySet,
    qualification_bytes: bytes | None = None,
    *,
    expected_sha256: str | None = None,
    durations_s: tuple[int, ...] | None = None,
    wa_transition_only: bool = False,
) -> AustralianRules:
    """Read only explicitly admitted, exact-edition native resources; no implicit scientific admission."""
    require_offline()
    qualification_resource: ResourceReference | None = None
    if qualification_bytes is None and expected_sha256 is None:
        try:
            registry = registries.resolve(RULE_ID)
        except MissingResource as error:
            raise NotAdmitted("No installed or explicitly pinned applicability qualification") from error
        qualification = registry.json_lookup(RULE_ID, RULE_SCHEMA, _qualification)
        qualification_resource = registry.reference(RULE_ID)
        digest = qualification_resource.sha256
    elif qualification_bytes is not None and expected_sha256 is not None:
        digest = sha256(qualification_bytes).hexdigest()
        if digest != expected_sha256:
            raise NotAdmitted("Applicability qualification does not match its independently supplied SHA-256")
        qualification = _qualification(read_json(qualification_bytes), allow_wa_transition=wa_transition_only)
        if qualification.manifest_sha256 is None:
            raise NotAdmitted("A sidecar qualification must bind the exact vector manifest")
    else:
        raise ValueError("Supply both qualification bytes and their independently reviewed digest")
    zones = read_vector(registries.resolve(ZONE_ID), ZONE_ID, ZONE_SCHEMA, fields=("PMP_ZONE", "Area"))
    limits = read_vector(registries.resolve(LIMIT_ID), LIMIT_ID, LIMIT_SCHEMA, fields=("GSDM_Limit",))
    native, lines = _bound_layers(zones, limits, qualification, qualification_resource)
    classified = {role: polygon for role, polygon in native.items() if role is not ZoneRole.UNCLASSIFIED}
    regions = {role: to_area_polygon(polygon, SOURCE_CRS) for role, polygon in classified.items()}
    projected_coverage = _union(tuple(regions.values()))
    if wa_transition_only:
        rules = _wa_transition_rules(regions, projected_coverage, qualification, zones.resource)
        duration_status = "not assessed in WA transition route"
    else:
        rules = _method_rules(regions, projected_coverage, qualification, zones.resource)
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
    reference = (
        f"{qualification.reference}; qualification sha256={digest}; "
        f"vectors manifest={zones.resource.pack.manifest_sha256}; GeoPackage={qualification.geopackage_sha256}; "
        "coastal winter outside SW WA requires separate source qualification; "
        f"WA tropical zone={qualification.wa_tropical_zone or 'unqualified'}; "
        f"GSDM intermediate policy={qualification.distance_policy or 'unqualified'}; "
        f"GSDM duration controls={duration_status}; "
        f"zone uncertainty={qualification.zone_uncertainty_m} m; "
        f"duration uncertainty={qualification.duration_uncertainty_m} m"
        + "".join(
            f"; external domain: {domain.role}/{domain.season.kind}: {domain.evidence}"
            for domain in qualification.external_domains
        )
    )
    resources = (zones.resource, limits.resource)
    if qualification_resource is not None:
        return AustralianRules(rules, (*resources, qualification_resource), reference)
    return AustralianRules(rules, resources, reference)


def assess_australian(
    request: AssessmentRequest,
    registries: RegistrySet,
    qualification_bytes: bytes | None = None,
    *,
    expected_sha256: str | None = None,
    case_options: Mapping[tuple[Method, Season, str], CandidateOptions] | None = None,
    default_options: CandidateOptions | None = None,
    base: Path = Path("."),
) -> RuleAssessmentRun:
    """Discover all national cases and delegate arithmetic to the existing workflow.

    With no qualified resource, preserve blocked method/season pairs rather than
    treating data absence as scientific inapplicability. Default annual/winter
    discovery avoids duplicating the coastal annual/summer source table.
    """
    assess = prepare_australian_assessment(
        registries,
        qualification_bytes,
        expected_sha256=expected_sha256,
        durations_s=request.durations_s,
        case_options=case_options,
        default_options=default_options,
        base=base,
    )
    return assess(request)


def prepare_australian_assessment(
    registries: RegistrySet,
    qualification_bytes: bytes | None = None,
    *,
    expected_sha256: str | None = None,
    durations_s: tuple[int, ...] | None = None,
    case_options: Mapping[tuple[Method, Season, str], CandidateOptions] | None = None,
    default_options: CandidateOptions | None = None,
    base: Path = Path("."),
    vector_batch: VectorBatch | None = None,
) -> Callable[[AssessmentRequest], RuleAssessmentRun]:
    """Bind one verified rule set to a fixed duration selection for independent requests.

    When sharing a vector batch, call its verify() after the last row and before publishing results.
    """
    if case_options is not None and default_options is not None:
        raise ValueError("Choose explicit case options or one default factor route")
    if default_options is not None and default_options.zone is not None:
        raise ValueError("Automatic assessment determines zones from qualified rules")
    try:
        loaded = load_australian_rules(
            registries, qualification_bytes, expected_sha256=expected_sha256, durations_s=durations_s
        )
    except (MissingResource, NotAdmitted, IncompatibleResource, AmbiguousResource) as error:
        state = (
            Availability.MISSING
            if isinstance(error, MissingResource)
            else Availability.NOT_ADMITTED
            if isinstance(error, NotAdmitted)
            else Availability.INCOMPATIBLE
        )
        loaded = (state, f"Australian applicability unavailable: {error}")

    def assess(request: AssessmentRequest) -> RuleAssessmentRun:
        if request.durations_s != durations_s:
            raise ValueError("Request durations differ from prepared Australian rules")
        methods = request.methods or tuple(Method)
        seasons = request.seasons or (ANNUAL, WINTER)
        request = replace(request, methods=methods, seasons=seasons)
        if isinstance(loaded, tuple):
            availability, reference = loaded
            return assess_with_rules(
                request,
                registries,
                (),
                qualification_reference=reference,
                absent_zone_availability={(method, season): availability for method in methods for season in seasons},
                base=base,
                vector_batch=vector_batch,
            )
        return _assess_loaded(request, registries, loaded, case_options, default_options, base, vector_batch)

    return assess


def _assess_loaded(
    request: AssessmentRequest,
    registries: RegistrySet,
    loaded: AustralianRules,
    case_options: Mapping[tuple[Method, Season, str], CandidateOptions] | None,
    default_options: CandidateOptions | None,
    base: Path,
    vector_batch: VectorBatch | None,
) -> RuleAssessmentRun:
    methods, seasons = request.methods, request.seasons
    assert methods is not None and seasons is not None
    # Role-wide external domains cannot yet express the regional GSAM area/duration
    # bands. Preserve their eligibility decisions, but do not dispatch GSAM from
    # these rules. Explicit independently qualified spatial rules can instead use
    # assess_with_rules directly.
    options = None
    if case_options is not None:
        options = {key: value for key, value in case_options.items() if key[0] != Method.GSAM}
    if default_options is not None:
        if default_options.route is FactorRoute.MANUAL and len(seasons) != 1:
            raise ValueError("Separate explicitly selected seasons are required for manual factor replay")
        options = {
            (rule.method, rule.season, rule.zone_id): default_options
            for rule in loaded.rules
            if rule.method in methods and rule.season in seasons and rule.method in (Method.GSDM, Method.GTSMR)
        }
    run = assess_with_rules(
        request,
        registries,
        loaded.rules,
        qualification_reference=loaded.qualification_reference,
        case_options=options,
        base=base,
        automatic_gsdm_limit=True,
        vector_batch=vector_batch,
    )
    # GSDM also uses method-zone coverage; all assessed cases retain the
    # installed qualification resource if that route was selected.
    cases = tuple(
        replace(
            case,
            resources=tuple(dict.fromkeys((*case.resources, *loaded.resources))),
        )
        if any(resource in case.resources for resource in loaded.resources[:2])
        else case
        for case in run.result.cases
    )
    return replace(run, result=replace(run.result, cases=cases))


def _wa_rule_unavailability(error: Exception) -> Availability:
    if isinstance(error, (MissingResource, FileNotFoundError)):
        return Availability.MISSING
    if isinstance(error, NotAdmitted):
        return Availability.NOT_ADMITTED
    return Availability.INCOMPATIBLE


def assess_wa_transition(
    request: AssessmentRequest,
    tropical_registries: RegistrySet,
    gsam_registries: RegistrySet | None = None,
    *,
    qualification_bytes: bytes | None = None,
    expected_sha256: str | None = None,
    gsam_qualification_bytes: bytes | None = None,
    gsam_expected_sha256: str | None = None,
    default_options: CandidateOptions | None = None,
    base: Path = Path("."),
) -> RuleAssessmentRun:
    """Assess WA alternatives separately, preserving exact profile and rule identities.

    The optional GSAM sidecar must be independently reviewed for the native WA
    transition feature and explicitly supply duration/area domains. Its digest
    pins that review; a replay evidence string alone does not qualify GSAM.
    Without it, the GSAM alternative remains blocked. Each engine receives
    only its own single-version registry set. No governing depth is chosen.
    """
    methods = request.methods or (Method.GTSMR, Method.GSAM)
    seasons = request.seasons or (ANNUAL,)
    if any(method not in (Method.GTSMR, Method.GSAM) for method in methods):
        raise ValueError("WA transition assessment supports only GTSMR and GSAM")
    if request.durations_s is None:
        raise ValueError("WA transition assessment requires explicit requested durations")
    if any(override.method not in methods for override in request.overrides):
        raise ValueError("WA transition overrides must be explicitly scoped to a selected method")
    if default_options is not None and (
        default_options.zone is not None or default_options.route is FactorRoute.POINT_EPW
    ):
        raise ValueError("WA transition requires a qualified zone and manual or native factors")
    packs = tuple(dict.fromkeys((*tropical_registries.packs, *(gsam_registries.packs if gsam_registries else ()))))
    if request.packs and set(request.packs) != set(packs):
        raise IncompatibleResource("Selected transition profiles must match the request's exact pins")
    request = replace(request, methods=methods, seasons=seasons, packs=packs)

    tropical_rules: AustralianRules | None = None
    tropical_reason = ""
    tropical_state = Availability.NOT_ASSESSED
    try:
        tropical_rules = load_australian_rules(
            tropical_registries, qualification_bytes, expected_sha256=expected_sha256, wa_transition_only=True
        )
    except (ValueError, OSError) as error:
        tropical_reason = f"WA Coastal GTSMR applicability unavailable: {error}"
        tropical_state = _wa_rule_unavailability(error)

    southeast_rules: AustralianRules | None = None
    southeast_reason = "WA GSAM requires an independently reviewed WA-specific area/duration qualification"
    southeast_state = Availability.NOT_ADMITTED
    if gsam_registries is None:
        southeast_reason += " and explicitly pinned GSAM profiles"
        southeast_state = Availability.MISSING
    elif gsam_qualification_bytes is not None and gsam_expected_sha256 is not None:
        try:
            loaded = load_australian_rules(
                gsam_registries,
                gsam_qualification_bytes,
                expected_sha256=gsam_expected_sha256,
                wa_transition_only=True,
            )
            if not any(rule.method is Method.GSAM for rule in loaded.rules):
                raise NotAdmitted("No explicit WA Inland GSAM area/duration domain")
            if tropical_rules is not None:
                if loaded.resources[0].sha256 != tropical_rules.resources[0].sha256:
                    raise IncompatibleResource("WA transition vector payloads differ between contexts")
                if not loaded.rules[0].region.equals(tropical_rules.rules[0].region):
                    raise IncompatibleResource("WA transition feature mappings differ between contexts")
                if loaded.rules[0].boundary_uncertainty_m < tropical_rules.rules[0].boundary_uncertainty_m:
                    raise NotAdmitted("GSAM WA rule cannot reduce the reviewed tropical boundary uncertainty")
            southeast_rules = loaded
        except (ValueError, OSError) as error:
            southeast_reason = f"WA Inland GSAM applicability unavailable: {error}"
            southeast_state = _wa_rule_unavailability(error)
    elif gsam_qualification_bytes is not None or gsam_expected_sha256 is not None:
        southeast_reason += " (both qualification bytes and independently reviewed digest required)"

    runs: list[RuleAssessmentRun] = []
    for method in methods:
        if method is Method.GTSMR:
            registries, loaded, reason, state = tropical_registries, tropical_rules, tropical_reason, tropical_state
        else:
            registries = gsam_registries if gsam_registries is not None else tropical_registries
            loaded, reason, state = southeast_rules, southeast_reason, southeast_state
        rules = () if loaded is None else tuple(rule for rule in loaded.rules if rule.method is method)
        reference = reason if loaded is None else loaded.qualification_reference
        method_request = replace(
            request,
            methods=(method,),
            packs=registries.packs,
            overrides=tuple(override for override in request.overrides if override.method is method),
        )
        options = None
        if default_options is not None:
            option = replace(
                default_options,
                gsam_eligibility_reference=reference if method is Method.GSAM else None,
            )
            options = {(rule.method, rule.season, rule.zone_id): option for rule in rules if rule.season in seasons}
        try:
            run = assess_with_rules(
                method_request,
                registries,
                rules,
                qualification_reference=reference,
                case_options=options,
                absent_zone_availability=None
                if loaded is not None
                else {(method, season): state for season in seasons},
                base=base,
            )
        except PackError as error:
            reason = f"{method.value} transition resource unavailable: {error}"
            loaded = None
            run = assess_with_rules(
                method_request,
                registries,
                (),
                qualification_reference=reason,
                absent_zone_availability={(method, season): _wa_rule_unavailability(error) for season in seasons},
                base=base,
            )
        cases = tuple(
            replace(
                case,
                resources=tuple(dict.fromkeys((*case.resources, *loaded.resources)))
                if loaded is not None and case.resources
                else case.resources,
                diagnostics=(
                    (*case.diagnostics, Diagnostic("wa_transition_unqualified", Severity.WARNING, reason))
                    if loaded is None
                    else case.diagnostics
                ),
            )
            for case in run.result.cases
        )
        runs.append(replace(run, result=replace(run.result, cases=cases)))
    first = runs[0]
    if any(run.catchment != first.catchment for run in runs):
        raise ValueError("Catchment identity changed between transition assessment contexts")
    return RuleAssessmentRun(
        replace(
            first.result,
            request=request,
            cases=tuple(case for run in runs for case in run.result.cases),
            diagnostics=tuple(diagnostic for run in runs for diagnostic in run.result.diagnostics),
        ),
        first.catchment,
        "; ".join(run.qualification_reference for run in runs),
        tuple(decision for run in runs for decision in run.decisions),
        tuple(candidate for run in runs for candidate in run.candidates),
    )
