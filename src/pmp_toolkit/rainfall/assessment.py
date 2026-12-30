"""Select a gross historical storm from an assessed polygon without transcribing quantities."""

from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from pmp_toolkit._candidates import catchment_receipt, resolve_gis
from pmp_toolkit.core.codec import SCHEMA_VERSION, result_from_json, result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    CalculationStatus,
    DepthEstimate,
    Method,
    MethodCaseResult,
    SeasonKind,
)
from pmp_toolkit.core.validation import json_array, json_object, require_instance, require_positive_int, require_text
from pmp_toolkit.data.contract import json_bytes, read_json
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.methods import gtsmr
from pmp_toolkit.methods.gsdm import dda
from pmp_toolkit.rainfall.climate import DepthStage
from pmp_toolkit.rainfall.storm import DepthKind, StormRequest
from pmp_toolkit.reporting import report_json_record
from pmp_toolkit.workflow import RuleAssessmentRun


def _audit(source: RuleAssessmentRun | bytes) -> dict[str, object]:
    if isinstance(source, RuleAssessmentRun):
        return json_object(report_json_record(asdict(source)))
    record = json_object(read_json(source))
    if (
        record.get("kind") != "australian_rule_assessment"
        or type(record.get("schema_version")) is not int
        or record.get("schema_version") != 1
    ):
        raise ValueError("Supply the version 1 polygon assessment audit from --run-json")
    return json_object(record.get("run"))


def _check_trace(audit: dict[str, object], case: MethodCaseResult, depth: DepthEstimate) -> None:
    decisions = [
        row
        for row in map(json_object, json_array(audit.get("decisions")))
        if row.get("method") == case.method
        and row.get("season") == asdict(case.season)
        and row.get("zone_id") == case.zone_id
        and row.get("duration_s") == depth.duration_s
    ]
    if len(decisions) != 1 or decisions[0].get("applicability") != Applicability.APPLICABLE:
        raise ValueError("Missing or ambiguous applicability decision for the selected duration")
    matches = [
        json_object(value) for key, value in map(json_array, json_array(audit.get("candidates"))) if key == case.case_id
    ]
    if len(matches) != 1 or matches[0].get("catchment") != audit.get("catchment"):
        raise ValueError("Missing or ambiguous calculation trace for this polygon")
    trace = matches[0]
    required = [decisions[0].get("resource")]
    if case.method is Method.GSDM:
        rows = [json_object(item) for item in json_array(trace.get("gsdm"))]
        traces = [item.get("depth") for item in rows]
        for row in rows:
            required.extend(json_array(row.get("resources")))
    else:
        calculation = json_object(trace.get("gtsmr"))
        traces = json_array(json_object(calculation.get("preliminary")).get("depths"))
        required.append(calculation.get("table_reference"))
        required.extend(json_object(mean).get("resource") for mean in json_array(calculation.get("grid_means")))
    if [item for item in traces if json_object(item).get("duration_s") == depth.duration_s] != [
        report_json_record(asdict(depth))
    ]:
        raise ValueError("Selected depth differs from the calculation trace")
    resources = [report_json_record(asdict(ref)) for ref in case.resources]
    if any(ref not in resources for ref in required):
        raise ValueError("Assessment lacks a required resource identity")


def assessed_storm_request(
    source: RuleAssessmentRun | bytes,
    registries: RegistrySet,
    *,
    case_id: str,
    duration_s: int,
    depth_stage: DepthStage,
    pattern_id: str,
    pattern_season: SeasonKind,
    timestep_s: int,
    eligibility_reference: str,
    standard_area_km2: float | None = None,
    base: Path = Path("."),
) -> StormRequest:
    """Bind one historical GSDM or GTSMR depth to a temporal request.

    Parameters
    ----------
    source
        Live polygon assessment or its trusted version 1 run JSON bytes, including the full result.
    registries
        Verified project selection for the assessment resources and temporal pattern.
    case_id, duration_s, depth_stage
        Exact computed case, duration in seconds and available depth stage in millimetres.
    pattern_id, pattern_season, timestep_s
        Explicit catalogue selection and interval length in seconds.
    eligibility_reference
        Reviewed evidence for using the selected case and pattern.
    standard_area_km2
        Explicit catalogue area in square kilometres where required.
    base
        Original base directory for relative vector paths.

    Returns
    -------
    StormRequest
        Historical request for generate_storm or generate_design_storm. No depth is adopted here.
    """
    require_instance(depth_stage, DepthStage, "depth stage")
    require_instance(pattern_season, SeasonKind, "pattern season")
    require_positive_int(duration_s, "duration_s")
    require_positive_int(timestep_s, "timestep_s")
    require_text(pattern_id, "pattern ID")
    audit = _audit(source)
    require_text(audit.get("qualification_reference"), "assessment qualification")
    record = {"kind": "assessment_result", "schema_version": SCHEMA_VERSION, "payload": audit.get("result")}
    result = result_from_json(json_bytes(record).decode())
    case = next((item for item in result.cases if item.case_id == case_id), None)
    if (
        case is None
        or case.applicability is not Applicability.APPLICABLE
        or case.calculation is not CalculationStatus.COMPUTED
        or not case.zone_id
    ):
        raise ValueError("Select a complete applicable polygon case by its exact ID")
    depth = next((item for item in case.depths if item.duration_s == duration_s), None)
    if depth is None:
        raise ValueError("Selected duration is absent from the assessment")
    selected = depth_stage.select(depth)
    if case.method is Method.GSDM and case.season.kind is pattern_season is SeasonKind.ANNUAL:
        table = dda.RESOURCE_ID
        zone = None
    elif case.method is Method.GTSMR:
        zone = case.zone_id
        table = gtsmr.resource_id(gtsmr.table_for_case(zone, case.season.kind))
        if pattern_season is not case.season.kind and not (
            zone == "coastal" and case.season.kind is SeasonKind.ANNUAL and pattern_season is SeasonKind.SUMMER
        ):
            raise ValueError("Pattern season is incompatible with this GTSMR case")
    else:
        raise ValueError("Select annual GSDM or a supported GTSMR case and pattern season")

    live = catchment_receipt(resolve_gis(result.request, base))
    receipt = report_json_record(asdict(live))
    if live.mode != "polygon" or not live.geometry_sha256 or receipt != audit.get("catchment"):
        raise ValueError("Assessment polygon, source identity or area has changed")
    _check_trace(audit, case, depth)
    if not result.request.packs or set(result.request.packs) != set(registries.packs):
        raise ValueError("Select the exact project profiles used in the assessment")
    if table not in {ref.resource_id for ref in case.resources}:
        raise ValueError("Selected case lacks its depth table identity")
    for pack in dict.fromkeys(ref.pack for ref in case.resources):
        refs = [ref for ref in case.resources if ref.pack == pack]
        registry = registries.resolve(refs[0].resource_id, pack=pack)
        registry.verify()
        if any(registry.reference(ref.resource_id) != ref for ref in refs):
            raise ValueError("Assessment resource identity differs from the installed project")
    digest = sha256(result_to_json(result).encode()).hexdigest()
    return StormRequest(
        case.method,
        pattern_season,
        live.area_km2,
        duration_s,
        timestep_s,
        selected,
        pattern_id,
        DepthKind.HISTORICAL,
        f"assessment={digest} geometry={live.geometry_sha256} case={case_id} "
        f"duration_s={duration_s} stage={depth_stage.value}",
        eligibility_reference,
        zone,
        standard_area_km2,
    )
