"""Strict versioned JSON round trips for the common assessment contracts."""

import json
from collections.abc import Callable
from dataclasses import asdict
from enum import StrEnum
from math import isfinite
from typing import TypeVar, cast

from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    CatchmentInput,
    CoordinateRole,
    DepthEstimate,
    Diagnostic,
    Footprint,
    GeometryCatchment,
    ManualCatchment,
    ManualOverride,
    Method,
    MethodCaseResult,
    PackReference,
    ParameterValue,
    PointAreaCatchment,
    RawDepth,
    ResourceReference,
    ReviewStatus,
    Season,
    SeasonKind,
    Severity,
    VectorCatchment,
)

SCHEMA_VERSION = 1
T = TypeVar("T")
E = TypeVar("E", bound=StrEnum)


def _record(value: object, *keys: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    data = cast(dict[str, object], value)
    if set(data) != set(keys):
        raise ValueError(f"unexpected or missing fields: {set(data) ^ set(keys)}")
    return data


def _str(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("expected a string")
    return value


def _int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("expected an integer")
    return value


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected a number")
    # Preserve integer-valued JSON numbers exactly; domain checks belong to the model.
    return value


def _enum(value: object, kind: type[E]) -> E:
    return kind(_str(value))


def _optional(value: object, read: Callable[[object], T]) -> T | None:
    return None if value is None else read(value)


def _tuple(value: object, read: Callable[[object], T]) -> tuple[T, ...]:
    if not isinstance(value, list):
        raise ValueError("expected an array")
    return tuple(read(item) for item in cast(list[object], value))


def _season(value: object) -> Season:
    data = _record(value, "kind", "month")
    return Season(_enum(data["kind"], SeasonKind), _optional(data["month"], _int))


def _catchment(value: object) -> CatchmentInput:
    if not isinstance(value, dict):
        raise ValueError("expected a catchment object")
    obj = cast(dict[str, object], value)
    kind = obj.get("kind")
    if kind == "vector":
        data = _record(obj, "kind", "path", "layer", "id_field", "feature_ids")
        return VectorCatchment(
            _str(data["path"]),
            _optional(data["layer"], _str),
            _optional(data["id_field"], _str),
            _tuple(data["feature_ids"], _str),
        )
    if kind == "geometry":
        data = _record(obj, "kind", "wkt", "crs")
        return GeometryCatchment(_str(data["wkt"]), _str(data["crs"]))
    if kind == "manual":
        data = _record(obj, "kind", "area_km2")
        return ManualCatchment(_number(data["area_km2"]))
    if kind == "point_area":
        data = _record(obj, "kind", "x", "y", "crs", "area_km2", "role", "footprint", "aspect_ratio", "orientation_deg")
        return PointAreaCatchment(
            _number(data["x"]),
            _number(data["y"]),
            _str(data["crs"]),
            _number(data["area_km2"]),
            _enum(data["role"], CoordinateRole),
            _enum(data["footprint"], Footprint),
            _optional(data["aspect_ratio"], _number),
            _optional(data["orientation_deg"], _number),
        )
    raise ValueError("unknown catchment kind")


def _pack(value: object) -> PackReference:
    data = _record(value, "pack_version", "profile", "manifest_sha256")
    return PackReference(_str(data["pack_version"]), _str(data["profile"]), _str(data["manifest_sha256"]))


def _resource(value: object) -> ResourceReference:
    data = _record(
        value, "pack", "resource_id", "resource_version", "resource_schema", "sha256", "source_ids", "notice_paths"
    )
    return ResourceReference(
        _pack(data["pack"]),
        _str(data["resource_id"]),
        _str(data["resource_version"]),
        _str(data["resource_schema"]),
        _str(data["sha256"]),
        _tuple(data["source_ids"], _str),
        _tuple(data["notice_paths"], _str),
    )


def _parameter(value: object) -> ParameterValue:
    data = _record(value, "parameter_id", "value", "unit", "evidence_id")
    return ParameterValue(
        _str(data["parameter_id"]), _number(data["value"]), _str(data["unit"]), _str(data["evidence_id"])
    )


def _override(value: object) -> ManualOverride:
    data = _record(value, "parameter", "reason", "method")
    return ManualOverride(
        _parameter(data["parameter"]),
        _str(data["reason"]),
        _optional(data["method"], lambda item: _enum(item, Method)),
    )


def _request(value: object) -> AssessmentRequest:
    data = _record(value, "catchment", "methods", "seasons", "durations_s", "overrides", "packs")
    return AssessmentRequest(
        catchment=_catchment(data["catchment"]),
        methods=_optional(data["methods"], lambda item: _tuple(item, lambda method: _enum(method, Method))),
        seasons=_optional(data["seasons"], lambda item: _tuple(item, _season)),
        durations_s=_optional(data["durations_s"], lambda item: _tuple(item, _int)),
        overrides=_tuple(data["overrides"], _override),
        packs=_tuple(data["packs"], _pack),
    )


def _diagnostic(value: object) -> Diagnostic:
    data = _record(value, "code", "severity", "message")
    return Diagnostic(_str(data["code"]), _enum(data["severity"], Severity), _str(data["message"]))


def _raw(value: object) -> RawDepth:
    data = _record(value, "component", "depth_mm")
    return RawDepth(_str(data["component"]), _number(data["depth_mm"]))


def _depth(value: object) -> DepthEstimate:
    data = _record(
        value, "duration_s", "raw_depths", "adjusted_mm", "preliminary_rounded_mm", "candidate_mm", "adopted_mm"
    )
    return DepthEstimate(
        _int(data["duration_s"]),
        _tuple(data["raw_depths"], _raw),
        _optional(data["adjusted_mm"], _number),
        _optional(data["preliminary_rounded_mm"], _number),
        _optional(data["candidate_mm"], _number),
        _optional(data["adopted_mm"], _number),
    )


def _case(value: object) -> MethodCaseResult:
    data = _record(
        value,
        "case_id",
        "method",
        "season",
        "applicability",
        "availability",
        "calculation",
        "review",
        "zone_id",
        "parameters",
        "depths",
        "resources",
        "diagnostics",
        "adoption_reference",
    )
    return MethodCaseResult(
        case_id=_str(data["case_id"]),
        method=_enum(data["method"], Method),
        season=_season(data["season"]),
        applicability=_enum(data["applicability"], Applicability),
        availability=_enum(data["availability"], Availability),
        calculation=_enum(data["calculation"], CalculationStatus),
        review=_enum(data["review"], ReviewStatus),
        zone_id=_optional(data["zone_id"], _str),
        parameters=_tuple(data["parameters"], _parameter),
        depths=_tuple(data["depths"], _depth),
        resources=_tuple(data["resources"], _resource),
        diagnostics=_tuple(data["diagnostics"], _diagnostic),
        adoption_reference=_optional(data["adoption_reference"], _str),
    )


def _result(value: object) -> AssessmentResult:
    data = _record(value, "request", "cases", "toolkit_version", "diagnostics")
    return AssessmentResult(
        _request(data["request"]),
        _tuple(data["cases"], _case),
        _str(data["toolkit_version"]),
        _tuple(data["diagnostics"], _diagnostic),
    )


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data: dict[str, object] = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON key: {key}")
        data[key] = value
    return data


def _reject_constant(value: str) -> object:
    raise ValueError(f"nonfinite JSON constant: {value}")


def _checked_float(token: str) -> float:
    value = float(token)
    if not isfinite(value):
        raise ValueError(f"JSON number outside the finite float range: {token}")
    significand = token.lower().partition("e")[0]
    if value == 0.0 and any(digit in "123456789" for digit in significand):
        raise ValueError(f"JSON number underflows to zero: {token}")
    return value


def _payload(document: str, kind: str) -> object:
    decoded: object = json.loads(
        document, object_pairs_hook=_unique_object, parse_constant=_reject_constant, parse_float=_checked_float
    )
    data = _record(decoded, "schema_version", "kind", "payload")
    if _int(data["schema_version"]) != SCHEMA_VERSION:
        raise ValueError("unsupported assessment schema version")
    if data["kind"] != kind:
        raise ValueError("unexpected assessment document kind")
    return data["payload"]


def request_to_json(request: AssessmentRequest) -> str:
    """Return a versioned, deterministic JSON document."""
    if type(request) is not AssessmentRequest:
        raise ValueError("expected an AssessmentRequest without extensions")
    return json.dumps(
        {"schema_version": SCHEMA_VERSION, "kind": "assessment_request", "payload": asdict(request)},
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def request_from_json(document: str) -> AssessmentRequest:
    """Decode a JSON assessment request and validate its typed inputs."""
    return _request(_payload(document, "assessment_request"))


def result_to_record(result: AssessmentResult) -> dict[str, object]:
    """Construct the versioned wire record before JSON encoding."""
    if type(result) is not AssessmentResult:
        raise ValueError("expected an AssessmentResult without extensions")
    return {"schema_version": SCHEMA_VERSION, "kind": "assessment_result", "payload": asdict(result)}


def result_to_json(result: AssessmentResult) -> str:
    """Return a versioned, deterministic JSON document."""
    return json.dumps(
        result_to_record(result),
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def result_from_json(document: str) -> AssessmentResult:
    """Reconstruct an assessment result from its JSON representation."""
    return _result(_payload(document, "assessment_result"))
