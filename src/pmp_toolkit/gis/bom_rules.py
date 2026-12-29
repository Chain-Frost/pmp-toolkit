"""Load explicitly qualified BoM applicability from the two native prepared layers."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path

from pmp_toolkit.core.models import (
    AssessmentRequest,
    Availability,
    Diagnostic,
    Method,
    ResourceReference,
    Season,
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
from pmp_toolkit.data.vector import read_vector
from pmp_toolkit.gis.applicability import ZoneRule
from pmp_toolkit.gis.catchments import require_offline
from pmp_toolkit.gis.qualification import (
    DISTANCE_POLICY,
    DurationBand,
    ExternalDomain,
    FaceControl,
    FeatureBinding,
    Qualification,
    ZoneRole,
    decode_qualification,
)
from pmp_toolkit.gis.regions import (
    ANNUAL,
    SIX_HOURS,
    SOURCE_CRS,
    SUMMER,
    THREE_HOURS,
    WINTER,
    GsdmDurationConstraint,
    IntermediateFace,
    regional_rules,
)
from pmp_toolkit.gis.vector import VectorBatch
from pmp_toolkit.workflow import CandidateOptions, FactorRoute, RuleAssessmentRun, assess_with_rules

__all__ = [
    "ANNUAL",
    "DISTANCE_POLICY",
    "LIMIT_ID",
    "LIMIT_SCHEMA",
    "RULE_ID",
    "RULE_SCHEMA",
    "SIX_HOURS",
    "SOURCE_CRS",
    "SUMMER",
    "THREE_HOURS",
    "WINTER",
    "ZONE_ID",
    "ZONE_SCHEMA",
    "AustralianRules",
    "DurationBand",
    "ExternalDomain",
    "FaceControl",
    "FeatureBinding",
    "GsdmDurationConstraint",
    "IntermediateFace",
    "Qualification",
    "ZoneRole",
    "assess_australian",
    "assess_wa_transition",
    "load_australian_rules",
    "prepare_australian_assessment",
]

ZONE_ID = "bom.pmp.method-zones"
ZONE_SCHEMA = "bom.pmp.method-zones-v1"
LIMIT_ID = "bom.gsdm.duration-limits"
LIMIT_SCHEMA = "bom.gsdm.duration-limits-v1"
RULE_ID = "bom.pmp.applicability-rules"
RULE_SCHEMA = "bom.pmp.applicability-rules-v1"


@dataclass(frozen=True, slots=True)
class AustralianRules:
    """Qualified Australian regional rules and associated evidence."""

    rules: tuple[ZoneRule, ...]
    resources: tuple[ResourceReference, ...]
    qualification_reference: str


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
        qualification = registry.json_lookup(RULE_ID, RULE_SCHEMA, decode_qualification)
        qualification_resource = registry.reference(RULE_ID)
        digest = qualification_resource.sha256
    elif qualification_bytes is not None and expected_sha256 is not None:
        digest = sha256(qualification_bytes).hexdigest()
        if digest != expected_sha256:
            raise NotAdmitted("Applicability qualification does not match its independently supplied SHA-256")
        qualification = decode_qualification(read_json(qualification_bytes), allow_wa_transition=wa_transition_only)
        if qualification.manifest_sha256 is None:
            raise NotAdmitted("A sidecar qualification must bind the exact vector manifest")
    else:
        raise ValueError("Supply both qualification bytes and their independently reviewed digest")
    zones = read_vector(registries.resolve(ZONE_ID), ZONE_ID, ZONE_SCHEMA, fields=("PMP_ZONE", "Area"))
    limits = read_vector(registries.resolve(LIMIT_ID), LIMIT_ID, LIMIT_SCHEMA, fields=("GSDM_Limit",))
    rules, duration_status = regional_rules(
        zones,
        limits,
        qualification,
        qualification_resource,
        durations_s=durations_s,
        wa_transition_only=wa_transition_only,
    )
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

    Parameters
    ----------
    request : AssessmentRequest
        Catchment, methods, seasons and durations to assess.
    tropical_registries : RegistrySet
        Installed profiles for Coastal GTSMR.
    gsam_registries : RegistrySet, optional
        Separate profiles for the Inland GSAM alternative.
    qualification_bytes : bytes, optional
        Reviewed tropical rule qualification.
    expected_sha256 : str, optional
        Expected digest of the tropical rule qualification.
    gsam_qualification_bytes : bytes, optional
        Independent WA Inland applicability record.
    gsam_expected_sha256 : str, optional
        Expected digest of the WA Inland record.
    default_options : CandidateOptions, optional
        Calculation settings for applicable cases.
    base : Path
        Base directory for relative vector paths.

    Returns
    -------
    RuleAssessmentRun
        Separate alternatives with blocked cases and supporting evidence retained.

    Notes
    -----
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
