"""Decode a reviewed BoM feature and duration qualification without reading vector data."""

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from typing import cast

from pmp_toolkit.core.models import Season, SeasonKind
from pmp_toolkit.data.contract import IncompatibleResource
from pmp_toolkit.methods import gsam

DISTANCE_POLICY = "albers-nearest-adjacent-lines-whole-catchment-bounds-v1"


class ZoneRole(StrEnum):
    """Method region represented by a qualified feature."""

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
    """GSDM duration domain assigned to a mapped face."""

    THREE = "three"
    INTERMEDIATE = "intermediate"
    SIX = "six"


@dataclass(frozen=True, slots=True)
class FeatureBinding:
    """Expected feature identifier, label and area for a qualified map."""

    fid: int
    label: str
    area: int | float
    role: ZoneRole


@dataclass(frozen=True, slots=True)
class FaceControl:
    """Geographic control point and expected GSDM duration band."""

    longitude: float
    latitude: float
    band: DurationBand


@dataclass(frozen=True, slots=True)
class ExternalDomain:
    """Explicit seasonal duration limits in seconds for a regional role."""

    role: ZoneRole
    season: Season
    durations_s: tuple[int, ...]
    min_area_km2: float
    max_area_km2: float
    evidence: str


@dataclass(frozen=True, slots=True)
class Qualification:
    """Evidence binding rule domains to the reviewed spatial resources."""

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


def decode_qualification(value: object, *, allow_wa_transition: bool = False) -> Qualification:
    """Validate the exact qualification schema, native inventory and scientific domains."""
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
