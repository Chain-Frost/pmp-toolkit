"""Assess qualified rule decisions and expose the high-level workflow API."""

from __future__ import annotations

# Shapely and PyProj have incomplete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from collections.abc import Mapping
from dataclasses import dataclass, replace
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from pmp_toolkit import _candidates
from pmp_toolkit._candidates import CandidateOptions as CandidateOptions
from pmp_toolkit._candidates import CandidateRun as CandidateRun
from pmp_toolkit._candidates import CatchmentReceipt as CatchmentReceipt
from pmp_toolkit._candidates import EnvelopeRun as EnvelopeRun
from pmp_toolkit._candidates import FactorRoute as FactorRoute
from pmp_toolkit._candidates import calculate_candidate as calculate_candidate
from pmp_toolkit._candidates import fit_candidate_envelope as fit_candidate_envelope
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    DepthEstimate,
    Diagnostic,
    ManualOverride,
    Method,
    MethodCaseResult,
    ParameterValue,
    ResourceReference,
    ReviewStatus,
    Season,
    Severity,
)
from pmp_toolkit.core.validation import require_text
from pmp_toolkit.data.contract import AmbiguousResource, IncompatibleResource, MissingResource, NotAdmitted
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.methods import gsam
from pmp_toolkit.rainfall.storm import DepthKind as DepthKind
from pmp_toolkit.rainfall.storm import StormRequest as StormRequest
from pmp_toolkit.rainfall.storm import StormRun as StormRun
from pmp_toolkit.rainfall.storm import generate_storm as generate_storm

if TYPE_CHECKING:
    from pmp_toolkit.gis.applicability import ApplicabilityDecision, ZoneRule
    from pmp_toolkit.gis.catchments import ResolvedCatchment
    from pmp_toolkit.gis.vector import VectorBatch


@dataclass(frozen=True, slots=True)
class RuleAssessmentRun:
    """Canonical result with per-duration rule decisions and original numerical traces.

    The supplied rules and qualification reference are caller attestations, not
    newly qualified source data. Every calculated case still requires review.
    """

    result: AssessmentResult
    catchment: CatchmentReceipt
    qualification_reference: str
    decisions: tuple[ApplicabilityDecision, ...]
    candidates: tuple[tuple[str, CandidateRun], ...]

    @property
    def cases(self) -> tuple[MethodCaseResult, ...]:
        """Expose the cases in the canonical assessment.

        Returns
        -------
        tuple of MethodCaseResult
            All cases in result order, including blocked and inapplicable selections.
        """
        return self.result.cases

    def write_json(self, destination: Path | str) -> None:
        """Write the canonical assessment result for scenario replay.

        Parameters
        ----------
        destination : Path or str
            Output path for the assessment JSON document.
        """
        from pmp_toolkit.reporting import write_assessment

        write_assessment(self, result_json=Path(destination))

    def write_docx(self, destination: Path | str, *, full_worksheet: bool = False) -> None:
        """Write an editable report, optionally expanding all evidence fields.

        Parameters
        ----------
        destination : Path or str
            Output path for the Word report.
        full_worksheet : bool, optional
            Include the expanded calculation evidence when True.
        """
        from pmp_toolkit.reporting import write_assessment

        write_assessment(self, report_docx=Path(destination), full_worksheet=full_worksheet)


def _rule_reference_check(registries: RegistrySet, rules: tuple[ZoneRule, ...]) -> None:
    for resource in dict.fromkeys(rule.resource for rule in rules):
        registry = registries.resolve(resource.resource_id, pack=resource.pack)
        registry.verify()
        if registry.reference(resource.resource_id) != resource:
            raise IncompatibleResource("Qualified rule resource does not match the selected installed identity")


def _case_status(decisions: tuple[ApplicabilityDecision, ...]) -> Applicability:
    states = {decision.applicability for decision in decisions}
    if Applicability.APPLICABLE in states:
        return Applicability.APPLICABLE
    if Applicability.UNCERTAIN in states:
        return Applicability.UNCERTAIN
    if states == {Applicability.NOT_APPLICABLE}:
        return Applicability.NOT_APPLICABLE
    return Applicability.NOT_ASSESSED


def _unavailable(error: Exception) -> Availability:
    if isinstance(error, MissingResource):
        return Availability.MISSING
    if isinstance(error, NotAdmitted):
        return Availability.NOT_ADMITTED
    if isinstance(error, (AmbiguousResource, IncompatibleResource)):
        return Availability.INCOMPATIBLE
    return Availability.NOT_ASSESSED


def _case_resources(run: CandidateRun) -> tuple[ResourceReference, ...]:
    if run.gtsmr is not None:
        return (run.gtsmr.table_reference, *(mean.resource for mean in run.gtsmr.grid_means))
    if run.gsam:
        return tuple(
            dict.fromkeys(
                resource
                for candidate in run.gsam
                for resource in (candidate.table_reference, *(mean.resource for mean in candidate.grid_means))
            )
        )
    return tuple(dict.fromkeys(resource for depth in run.gsdm for resource in depth.resources))


def _group_decisions(
    request: AssessmentRequest,
    registries: RegistrySet,
    resolved: ResolvedCatchment,
    rules: tuple[ZoneRule, ...],
    absent: Mapping[tuple[Method, Season], Availability],
) -> dict[tuple[Method, Season, str | None], tuple[ApplicabilityDecision, ...]]:
    """Keep requested duration order and explicit missing-zone cases."""
    from pmp_toolkit.gis.applicability import evaluate_applicability, evaluate_candidates

    methods = request.methods or tuple(dict.fromkeys(rule.method for rule in rules))
    seasons = request.seasons or tuple(dict.fromkeys(rule.season for rule in rules if rule.method in methods))
    if not methods or not seasons:
        raise MissingResource("No qualified rule dimensions; supply explicit methods and seasons for blocked cases")
    selected = tuple(rule for rule in rules if rule.method in methods and rule.season in seasons)
    _rule_reference_check(registries, selected)
    pairs = {(method, season) for method in methods for season in seasons}
    allowed_absence = (
        Availability.MISSING,
        Availability.INCOMPATIBLE,
        Availability.NOT_ADMITTED,
        Availability.NOT_ASSESSED,
    )
    if any(key not in pairs or state not in allowed_absence for key, state in absent.items()):
        raise ValueError("Invalid rule availability for an unselected pair or ready state")
    if any((rule.method, rule.season) in absent for rule in selected):
        raise ValueError("Rule availability cannot declare absence for a supplied rule")
    groups: dict[tuple[Method, Season, str | None], tuple[ApplicabilityDecision, ...]] = {}
    for method in methods:
        for season in seasons:
            pair = tuple(rule for rule in selected if rule.method == method and rule.season == season)
            if request.durations_s is not None:
                decisions = tuple(
                    decision
                    for duration in request.durations_s
                    for decision in evaluate_applicability(
                        resolved,
                        method,
                        season,
                        duration,
                        pair,
                        absent_zone_availability=absent.get((method, season), Availability.NOT_ASSESSED),
                    )
                )
                for zone in dict.fromkeys(decision.zone_id for decision in decisions):
                    groups[(method, season, zone)] = tuple(
                        decision for decision in decisions if decision.zone_id == zone
                    )
            elif pair:
                for zone in dict.fromkeys(rule.zone_id for rule in pair):
                    zone_rules = tuple(rule for rule in pair if rule.zone_id == zone)
                    durations = tuple(sorted({duration for rule in zone_rules for duration in rule.durations_s}))
                    groups[(method, season, zone)] = evaluate_candidates(
                        resolved, (method,), (season,), durations, zone_rules
                    )
            else:
                groups[(method, season, None)] = ()
    return groups


def _assess_case(
    key: tuple[Method, Season, str | None],
    decisions: tuple[ApplicabilityDecision, ...],
    *,
    request: AssessmentRequest,
    registries: RegistrySet,
    resolved: ResolvedCatchment,
    options: Mapping[tuple[Method, Season, str], CandidateOptions],
    absent: Mapping[tuple[Method, Season], Availability],
    base: Path,
    automatic_gsdm_limit: bool,
    qualification_reference: str,
) -> tuple[MethodCaseResult, CandidateRun | None]:
    """Retain the decision evidence even when arithmetic is refused."""
    method, season, zone = key
    candidate = None
    case_id = f"{method.value}:{season.kind.value}:{season.month or 0}:" + (
        "unresolved" if zone is None else f"zone:{zone}"
    )
    applicability = _case_status(decisions)
    applicable = tuple(
        decision.duration_s for decision in decisions if decision.applicability is Applicability.APPLICABLE
    )
    resources = tuple(dict.fromkeys(decision.resource for decision in decisions if decision.resource is not None))
    diagnostics = [
        Diagnostic(
            "applicability_decision",
            Severity.INFO if decision.applicability is Applicability.APPLICABLE else Severity.WARNING,
            f"{decision.duration_s} s: {decision.applicability.value}: {decision.reason}",
        )
        for decision in decisions
    ]
    if method is Method.GSAM:
        for duration in applicable:
            if duration not in gsam.WORKSHEET_DURATIONS_S:
                diagnostics.append(
                    Diagnostic(
                        "gsam_no_preliminary_duration",
                        Severity.WARNING,
                        f"{duration} s: no native GSAM preliminary depth; separate conditional review required",
                    )
                )
        applicable = tuple(duration for duration in applicable if duration in gsam.WORKSHEET_DURATIONS_S)
    availability = Availability.NOT_ASSESSED
    calculation = CalculationStatus.BLOCKED
    depths: tuple[DepthEstimate, ...] = ()
    overrides: tuple[ManualOverride, ...] = ()
    option = None if zone is None else options.get((method, season, zone))
    if not decisions:
        diagnostics.append(Diagnostic("no_qualified_zone_rule", Severity.WARNING, "No qualified duration axis"))
        availability = absent.get((method, season), Availability.NOT_ASSESSED)
    elif not applicable:
        zone_states = {decision.zone_availability for decision in decisions}
        if len(zone_states) == 1 and Availability.READY not in zone_states:
            availability = next(iter(zone_states))
        if applicability is Applicability.NOT_APPLICABLE:
            calculation = CalculationStatus.NOT_RUN
    elif method not in (Method.GSDM, Method.GTSMR) and (
        method is not Method.GSAM or option is None or option.gsam_eligibility_reference is None
    ):
        message = (
            "GSAM requires explicit calculation options and independently qualified scoped rules"
            if method is Method.GSAM
            else "No implemented preliminary engine"
        )
        diagnostics.append(Diagnostic("external_method", Severity.WARNING, message))
    elif option is None:
        diagnostics.append(Diagnostic("case_options_required", Severity.WARNING, "Explicit case factor route required"))
    else:
        try:
            if method in (Method.GTSMR, Method.GSAM):
                if option.zone is not None and option.zone != zone:
                    raise ValueError("Case option zone conflicts with qualified rule zone")
                option = replace(option, zone=zone)
            if option.route is FactorRoute.MANUAL and any(
                other_method == method and other_season != season and other.route is FactorRoute.MANUAL
                for (other_method, other_season, _), other in options.items()
            ):
                raise ValueError("Separate requests are required for seasonal manual factor overrides")
            selected_overrides = tuple(item for item in request.overrides if item.method in (None, method))
            if (
                method is Method.GSDM
                and automatic_gsdm_limit
                and not any(item.parameter.parameter_id == "maximum_duration_s" for item in selected_overrides)
            ):
                # The largest applicable requested duration is a conservative
                # engine validation bound, not a claimed exact geographic maximum.
                selected_overrides = (
                    *selected_overrides,
                    ManualOverride(
                        ParameterValue("maximum_duration_s", max(applicable), "s", qualification_reference),
                        "Conservative bound from applicable duration decisions",
                        Method.GSDM,
                    ),
                )
            case_request = replace(
                request,
                methods=(method,),
                seasons=(season,),
                durations_s=applicable,
                overrides=selected_overrides,
            )
            run = _candidates.calculate_resolved_candidate(
                case_request, registries, option, base=base, resolved=resolved
            )
            candidate = run
            resources = tuple(dict.fromkeys((*resources, *_case_resources(run))))
            depths = run.depths
            overrides = case_request.overrides
            diagnostics.extend(item for item in run.diagnostics if item.code != "candidate_only")
            diagnostics.append(
                Diagnostic("review_required", Severity.WARNING, "Calculated depths are not engineering-adopted")
            )
            availability = run.availability
            calculation = run.calculation
            if depths and len(applicable) != len(decisions):
                calculation = CalculationStatus.PARTIAL
                diagnostics.append(
                    Diagnostic(
                        "eligible_subset",
                        Severity.WARNING,
                        "Only applicable, supported durations calculated; see all duration decisions",
                    )
                )
        except (ValueError, OSError) as error:
            availability = _unavailable(error)
            diagnostics.append(Diagnostic("calculation_refused", Severity.ERROR, str(error)))
    case = MethodCaseResult(
        case_id,
        method,
        season,
        applicability,
        availability,
        calculation,
        ReviewStatus.REVIEW_REQUIRED,
        zone_id=zone,
        parameters=tuple(item.parameter for item in overrides),
        depths=depths,
        resources=resources,
        diagnostics=tuple(diagnostics),
    )
    return case, candidate


def assess_with_rules(
    request: AssessmentRequest,
    registries: RegistrySet,
    rules: tuple[ZoneRule, ...],
    *,
    qualification_reference: str,
    case_options: Mapping[tuple[Method, Season, str], CandidateOptions] | None = None,
    absent_zone_availability: Mapping[tuple[Method, Season], Availability] | None = None,
    base: Path = Path("."),
    automatic_gsdm_limit: bool = False,
    vector_batch: VectorBatch | None = None,
) -> RuleAssessmentRun:
    """Evaluate all caller-qualified rules; calculate only explicitly configured applicable cases.

    Parameters
    ----------
    request : AssessmentRequest
        Catchment, filters, durations in seconds and overrides.
    registries : RegistrySet
        Installed resources referenced by the rules.
    rules : tuple of ZoneRule
        Caller-qualified spatial and temporal domains.
    qualification_reference : str
        Evidence supporting the rule set.
    case_options : mapping, optional
        Calculation inputs keyed by method, season and zone.
    absent_zone_availability : mapping, optional
        Resource status for missing method and season pairs.
    base : Path, optional
        Base directory for relative vector paths.
    automatic_gsdm_limit : bool, optional
        Apply the automatic GSDM duration limit when enabled.
    vector_batch : VectorBatch, optional
        Prepared source for repeated feature selections.

    Returns
    -------
    RuleAssessmentRun
        Decisions and calculation traces for the requested cases.

    Notes
    -----
    None method/season selections discover dimensions from these rules only. None
    durations select the exact qualified axes for each zone. No national mapping,
    duration interpolation, automatic factor assignment or adoption is inferred.
    Requires the optional GIS extra. The caller must establish scientific rule
    qualification; resource identity and installation are verified here.
    Absent rules default to not assessed; a provider can explicitly report a
    missing, incompatible or unadmitted method/season pair.
    """
    require_text(qualification_reference, "Qualified rule evidence reference")
    if request.packs and set(request.packs) != set(registries.packs):
        raise IncompatibleResource("Selected registry profiles must match the request's exact pins")
    resolved = _candidates.resolve_gis(request, base, vector_batch)

    options = {} if case_options is None else case_options
    absent = {} if absent_zone_availability is None else absent_zone_availability
    groups = _group_decisions(request, registries, resolved, rules, absent)
    request = replace(request, packs=registries.packs)
    if any(key not in groups for key in options):
        raise ValueError("Case options identify an unselected method, season or zone")
    cases: list[MethodCaseResult] = []
    candidates: list[tuple[str, CandidateRun]] = []
    for key, decisions in groups.items():
        case, candidate = _assess_case(
            key,
            decisions,
            request=request,
            registries=registries,
            resolved=resolved,
            options=options,
            absent=absent,
            base=base,
            automatic_gsdm_limit=automatic_gsdm_limit,
            qualification_reference=qualification_reference,
        )
        cases.append(case)
        if candidate is not None:
            candidates.append((case.case_id, candidate))
    result = AssessmentResult(
        request,
        tuple(cases),
        version("pmp-toolkit"),
        (Diagnostic("qualified_rule_reference", Severity.INFO, qualification_reference),),
    )
    return RuleAssessmentRun(
        result,
        _candidates.catchment_receipt(resolved),
        qualification_reference,
        tuple(decision for decisions in groups.values() for decision in decisions),
        tuple(candidates),
    )


def polygon_overrides(
    *,
    area_evidence: str | None,
    mean_elevation_m: float | None,
    eaf: float | None,
    smooth_fraction: float | None,
    rough_fraction: float | None,
    input_evidence: str | None,
) -> tuple[ManualOverride, ...]:
    """Bind explicit inputs to GSDM, preserving evidence for each override.

    Parameters
    ----------
    area_evidence : str or None
        Area evidence required when supplying calculation factors.
    mean_elevation_m : float or None
        Mean catchment elevation in metres, mutually exclusive with EAF.
    eaf : float or None
        Explicit dimensionless elevation adjustment factor.
    smooth_fraction, rough_fraction : float or None
        Fractions of the catchment assigned to smooth and rough terrain.
    input_evidence : str or None
        Source for the supplied factors.

    Returns
    -------
    tuple of ManualOverride
        GSDM overrides for the supplied values only.
    """
    inputs = (
        ("mean_elevation_m", mean_elevation_m, "m"),
        ("eaf", eaf, "dimensionless"),
        ("smooth_fraction", smooth_fraction, "dimensionless"),
        ("rough_fraction", rough_fraction, "dimensionless"),
    )
    if mean_elevation_m is not None and eaf is not None:
        raise ValueError("Supply mean_elevation_m or eaf, not both")
    if input_evidence is not None and all(value is None for _, value, _ in inputs):
        raise ValueError("Input evidence requires an explicit GSDM factor")
    overrides: list[ManualOverride] = []
    for name, value, unit in inputs:
        if value is not None:
            if area_evidence is None:
                raise ValueError("GSDM factor inputs require a native calculation, not eligibility only")
            if input_evidence is None:
                raise ValueError("Explicit evidence is required for user-supplied GSDM factors")
            overrides.append(
                ManualOverride(
                    ParameterValue(name, value, unit, input_evidence),
                    "User-supplied GSDM factor input",
                    Method.GSDM,
                )
            )
    return tuple(overrides)


def assess_polygon(
    path: Path | str,
    registries: RegistrySet,
    *,
    area_evidence: str | None = None,
    layer: str | None = None,
    id_field: str | None = None,
    feature_ids: tuple[str, ...] = (),
    methods: tuple[Method, ...] | None = None,
    seasons: tuple[Season, ...] | None = None,
    durations_s: tuple[int, ...] | None = None,
    mean_elevation_m: float | None = None,
    eaf: float | None = None,
    smooth_fraction: float | None = None,
    rough_fraction: float | None = None,
    input_evidence: str | None = None,
    qualification_bytes: bytes | None = None,
    expected_sha256: str | None = None,
    base: Path = Path("."),
) -> RuleAssessmentRun:
    """Assess a real polygon using installed rules and native factor extraction.

    Parameters
    ----------
    path : Path or str
        Catchment vector dataset. Selected features form one union.
    registries : RegistrySet
        Installed profiles for national rules and factor extraction.
    area_evidence : str, optional
        Evidence for the catchment area. Omit for eligibility checks only.
    layer : str, optional
        Layer in a multi-layer dataset.
    id_field : str, optional
        Attribute used to match feature identifiers.
    feature_ids : tuple of str, optional
        Identifiers to select from the layer.
    methods : tuple of Method, optional
        Restrict the assessment to these methods.
    seasons : tuple of Season, optional
        Restrict the assessment to these seasonal cases.
    durations_s : tuple of int, optional
        Storm durations in seconds. Omit to use the qualified durations.
    mean_elevation_m : float, optional
        Mean catchment elevation in metres for GSDM.
    eaf : float, optional
        Dimensionless elevation adjustment factor in place of mean elevation.
    smooth_fraction, rough_fraction : float, optional
        GSDM terrain area fractions expressed on a zero-to-one scale.
    input_evidence : str, optional
        Evidence required for explicitly supplied GSDM inputs.
    qualification_bytes : bytes, optional
        Reviewed qualification record for the rules.
    expected_sha256 : str, optional
        Expected digest of the supplied qualification record.
    base : Path, optional
        Base directory for relative catchment paths.

    Returns
    -------
    RuleAssessmentRun
        Rule decisions, numerical traces and cases, including blocked cases.
        Computed rainfall depths in millimetres require engineering review.

    Raises
    ------
    ValueError
        If both elevation and EAF are given or a manual factor lacks evidence.

    Notes
    -----
    With no area evidence, evaluate eligibility only. Otherwise calculate the
    applicable cases using the native route. GSDM inputs are explicitly supplied
    and method-scoped; missing factors remain blocked cases rather than defaults.
    Multiple selected features describe one union, not independent catchments.
    No engineering adoption, storm choice or climate adjustment is inferred.
    """
    from pmp_toolkit.session import AssessmentSession

    session = AssessmentSession(registries, qualification_bytes=qualification_bytes, expected_sha256=expected_sha256)
    return session.assess_polygon(
        path,
        layer=layer,
        id_field=id_field,
        feature_ids=feature_ids,
        methods=methods,
        seasons=seasons,
        durations_s=durations_s,
        area_evidence=area_evidence,
        mean_elevation_m=mean_elevation_m,
        eaf=eaf,
        smooth_fraction=smooth_fraction,
        rough_fraction=rough_fraction,
        input_evidence=input_evidence,
        base=base,
    )
