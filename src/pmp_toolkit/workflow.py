"""Preliminary candidate replay and explicitly supplied qualified applicability decisions."""

from __future__ import annotations

# Shapely and PyProj have incomplete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    DepthEstimate,
    Diagnostic,
    ManualCatchment,
    ManualOverride,
    Method,
    MethodCaseResult,
    PackReference,
    ParameterValue,
    PointAreaCatchment,
    ResourceReference,
    ReviewStatus,
    Season,
    SeasonKind,
    Severity,
    VectorCatchment,
)
from pmp_toolkit.data.contract import AmbiguousResource, IncompatibleResource, MissingResource, NotAdmitted
from pmp_toolkit.data.raster import NativePointMean
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.methods import gsam
from pmp_toolkit.methods import gtsmr as tropical
from pmp_toolkit.methods.gsdm import dda, engine
from pmp_toolkit.rainfall import envelope as duration_envelope
from pmp_toolkit.rainfall import temporal

if TYPE_CHECKING:
    from pmp_toolkit.gis.applicability import ApplicabilityDecision, ZoneRule
    from pmp_toolkit.gis.catchments import ResolvedCatchment
    from pmp_toolkit.gis.vector import VectorBatch


def _nonblank(value: object, message: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(message)


class FactorRoute(StrEnum):
    MANUAL = "manual"
    NATIVE = "native"
    POINT_EPW = "point-epw"


@dataclass(frozen=True, slots=True)
class CandidateOptions:
    """Explicit choices for a single method/season candidate, not eligibility rules."""

    route: FactorRoute
    area_evidence: str
    zone: str | None = None
    factor_policy: engine.FactorPolicy = engine.FactorPolicy.FULL_PRECISION
    gsam_eligibility_reference: str | None = None
    gsam_interpolation: gsam.AreaInterpolation = gsam.AreaInterpolation.EXACT

    def __post_init__(self) -> None:
        if type(self.route) is not FactorRoute or type(self.factor_policy) is not engine.FactorPolicy:
            raise ValueError("Unknown factor route or policy")
        _nonblank(self.area_evidence, "Area evidence is required")
        if self.zone is not None:
            _nonblank(self.zone, "Zone must be nonblank")
        if self.gsam_eligibility_reference is not None:
            _nonblank(self.gsam_eligibility_reference, "GSAM eligibility evidence must be nonblank")
        if type(self.gsam_interpolation) is not gsam.AreaInterpolation:
            raise ValueError("Unknown GSAM interpolation policy")


@dataclass(frozen=True, slots=True)
class CatchmentReceipt:
    area_km2: float
    area_method: str
    mode: str
    geometry_sha256: str | None = None
    source_geometry_sha256: str | None = None
    source_crs_wkt: str | None = None
    source_files: tuple[tuple[str, str], ...] = ()
    layer: str | None = None
    feature_ids: tuple[str, ...] = ()
    gis_versions: tuple[tuple[str, str], ...] = ()
    footprint_area_km2: float | None = None


@dataclass(frozen=True, slots=True)
class CandidateRun:
    """Typed arithmetic evidence, deliberately not an applicable AssessmentResult."""

    request: AssessmentRequest
    options: CandidateOptions
    catchment: CatchmentReceipt
    packs: tuple[PackReference, ...]
    toolkit_version: str
    applicability: Applicability
    calculation: CalculationStatus
    availability: Availability
    diagnostics: tuple[Diagnostic, ...]
    gsdm: tuple[engine.GsdmDepth, ...] = ()
    gtsmr: tropical.RegistryCalculation | None = None
    review: ReviewStatus = ReviewStatus.REVIEW_REQUIRED
    gsam: tuple[gsam.RegistryCalculation, ...] = ()

    @property
    def depths(self) -> tuple[DepthEstimate, ...]:
        if self.gtsmr is not None:
            return self.gtsmr.preliminary.depths
        if self.gsam:
            return tuple(candidate.preliminary.depth for candidate in self.gsam)
        return tuple(candidate.depth for candidate in self.gsdm)


def _selection(request: AssessmentRequest) -> tuple[Method, SeasonKind]:
    if request.methods is None or len(request.methods) != 1 or request.seasons is None or len(request.seasons) != 1:
        raise ValueError("Candidate replay requires exactly one explicit method and season")
    return request.methods[0], request.seasons[0].kind


def _overrides(request: AssessmentRequest, method: Method, allowed: dict[str, str]) -> dict[str, ManualOverride]:
    supplied: dict[str, ManualOverride] = {}
    for override in request.overrides:
        parameter = override.parameter
        name = parameter.parameter_id
        if override.method not in (None, method) or name not in allowed:
            raise ValueError(f"Unsupported override for {method}: {name}")
        if name in supplied or parameter.unit != allowed[name]:
            raise ValueError(f"Conflicting override or incorrect unit: {name}; expected {allowed[name]}")
        supplied[name] = override
    return supplied


def _required(overrides: dict[str, ManualOverride], name: str) -> ManualOverride:
    if name not in overrides:
        raise ValueError(f"Missing explicit override: {name}")
    return overrides[name]


def _resolve_gis(request: AssessmentRequest, base: Path, vector_batch: VectorBatch | None = None) -> ResolvedCatchment:
    # The existing GIS resolver owns geometry validation, area and identity.
    try:
        from pyogrio.errors import DataLayerError, DataSourceError, FeatureError, GeometryError
        from pyproj.exceptions import ProjError
        from shapely.errors import GEOSException

        from pmp_toolkit.gis.catchments import require_offline, resolve_catchment
    except ImportError as error:
        raise IncompatibleResource("Install pmp-toolkit[gis] for spatial inputs") from error
    require_offline()
    catchment = request.catchment
    if isinstance(catchment, VectorCatchment):
        catchment = replace(catchment, path=str(base / Path(catchment.path).expanduser()))
    try:
        if isinstance(catchment, VectorCatchment) and vector_batch is not None:
            return vector_batch.resolve(catchment)
        return resolve_catchment(catchment)
    except (ProjError, GEOSException, DataLayerError, DataSourceError, FeatureError, GeometryError, Warning) as error:
        raise ValueError(f"Invalid spatial input or transformation: {error}") from error


def _catchment_receipt(resolved: ResolvedCatchment) -> CatchmentReceipt:
    if resolved.source_kind == "manual":
        mode = "manual_area"
    else:
        mode = "screening" if resolved.screening else "polygon"
    return CatchmentReceipt(
        resolved.area_km2,
        resolved.area_method,
        mode,
        resolved.geometry_sha256,
        resolved.source_geometry_sha256,
        resolved.source_crs_wkt,
        tuple((item.name, item.sha256) for item in resolved.source_files),
        resolved.layer,
        resolved.feature_ids,
        resolved.gis_versions,
        resolved.footprint_area_km2,
    )


def _resolve(
    request: AssessmentRequest,
    options: CandidateOptions,
    base: Path,
    resolved: ResolvedCatchment | None = None,
) -> tuple[CatchmentReceipt, str | None]:
    catchment = request.catchment
    if isinstance(catchment, ManualCatchment):
        if options.route is not FactorRoute.MANUAL:
            raise ValueError("Manual area requires manual factors")
        return CatchmentReceipt(catchment.area_km2, "declared_manual", "manual_area"), None
    if options.route is FactorRoute.NATIVE and isinstance(catchment, PointAreaCatchment):
        raise ValueError("Native polygon averaging cannot use point-area screening")
    if options.route is FactorRoute.POINT_EPW and not isinstance(catchment, PointAreaCatchment):
        raise ValueError("Point EPW requires a representative point-area input")
    if resolved is None:
        resolved = _resolve_gis(request, base)
    receipt = _catchment_receipt(resolved)
    if options.route is not FactorRoute.NATIVE:
        return receipt, None
    if resolved.geometry is None or resolved.screening:
        raise ValueError("Native averaging requires a real resolved polygon")

    import shapely
    from pyproj import CRS
    from pyproj.exceptions import ProjError
    from shapely.errors import GEOSException

    from pmp_toolkit.gis.catchments import AREA_CRS, reproject_polygon

    try:
        if request.methods == (Method.GSAM,) and resolved.source_geometry is not None and resolved.source_crs_wkt:
            native = reproject_polygon(resolved.source_geometry, resolved.source_crs_wkt, gsam.NATIVE_GRID_CRS)
        elif (
            request.methods == (Method.GTSMR,)
            and resolved.source_geometry is not None
            and resolved.source_crs_wkt
            and CRS.from_wkt(resolved.source_crs_wkt) == CRS.from_user_input(engine.NATIVE_GRID_CRS)
        ):
            # Replay the exact native TAF footprint in the spatial stage.
            # An equal-area round trip can move vertices across grid centres.
            native = resolved.source_geometry
        else:
            native = reproject_polygon(resolved.geometry, AREA_CRS, engine.NATIVE_GRID_CRS)
        return receipt, shapely.to_wkt(native, rounding_precision=-1)
    except (ProjError, GEOSException, Warning) as error:
        raise ValueError(f"Invalid spatial input or transformation: {error}") from error


def _gsdm(
    request: AssessmentRequest,
    options: CandidateOptions,
    registries: RegistrySet,
    receipt: CatchmentReceipt,
    wkt: str | None,
) -> tuple[tuple[engine.GsdmDepth, ...], tuple[Diagnostic, ...]]:
    allowed = {
        "maximum_duration_s": "s",
        "eaf": "dimensionless",
        "mean_elevation_m": "m",
        "smooth_fraction": "dimensionless",
        "rough_fraction": "dimensionless",
    }
    if options.route is FactorRoute.MANUAL:
        allowed["maf"] = "dimensionless"
    elif options.route is FactorRoute.POINT_EPW:
        allowed["epw_mm"] = "mm"
    overrides = _overrides(request, Method.GSDM, allowed)
    limit = _required(overrides, "maximum_duration_s").parameter
    if int(limit.value) != limit.value:
        raise ValueError("maximum_duration_s must be an integer number of seconds")
    maximum = int(limit.value)
    dda.validate_duration(maximum)
    if ("eaf" in overrides) == ("mean_elevation_m" in overrides):
        raise ValueError("Supply exactly one of eaf or mean_elevation_m")
    if "eaf" in overrides:
        elevation = overrides["eaf"].parameter
        eaf = engine.Elevation(elevation.value, elevation.evidence_id)
    else:
        elevation = overrides["mean_elevation_m"].parameter
        eaf = engine.Elevation.from_mean(elevation.value, elevation.evidence_id)
    terrain = None
    if "smooth_fraction" in overrides or "rough_fraction" in overrides:
        smooth = _required(overrides, "smooth_fraction").parameter
        rough = _required(overrides, "rough_fraction").parameter
        terrain = engine.TerrainFractions(smooth.value, rough.value, f"{smooth.evidence_id}; {rough.evidence_id}")
    if options.route is FactorRoute.MANUAL:
        maf = _required(overrides, "maf").parameter
        moisture = engine.Moisture(maf.value, maf.evidence_id)
    elif options.route is FactorRoute.POINT_EPW:
        epw = _required(overrides, "epw_mm").parameter
        moisture = engine.Moisture.from_point_epw(epw.value, epw.evidence_id)
    else:
        if wkt is None:
            raise ValueError("Native EPW requires polygon geometry")
        moisture = engine.annual_moisture(registries.resolve(engine.ANNUAL_EPW_ID), wkt=wkt, crs=engine.NATIVE_GRID_CRS)
    table = dda.load_dda(registries.resolve(dda.RESOURCE_ID))
    durations = request.durations_s or tuple(duration for duration in dda.DURATIONS_S if duration <= maximum)
    depths: list[engine.GsdmDepth] = []
    diagnostics: list[Diagnostic] = []
    for duration in durations:
        try:
            inputs = engine.GsdmInput(
                area_km2=receipt.area_km2,
                duration_s=duration,
                maximum_duration_s=maximum,
                area_evidence=options.area_evidence,
                duration_limit_evidence=limit.evidence_id,
                moisture=moisture,
                elevation=eaf,
                terrain=terrain,
                factor_policy=options.factor_policy,
            )
            depths.append(engine.calculate_gsdm(inputs, table))
        except dda.GsdmError as error:
            diagnostics.append(Diagnostic("duration_blocked", Severity.ERROR, f"{duration} s: {error}"))
    return tuple(depths), tuple(diagnostics)


def _gtsmr(
    request: AssessmentRequest,
    season: SeasonKind,
    options: CandidateOptions,
    registries: RegistrySet,
    receipt: CatchmentReceipt,
    wkt: str | None,
) -> tuple[tropical.RegistryCalculation | None, tuple[Diagnostic, ...]]:
    if options.zone is None or options.route is FactorRoute.POINT_EPW:
        raise ValueError("GTSMR requires an explicit zone and manual or native factors")
    if options.factor_policy is not engine.FactorPolicy.FULL_PRECISION:
        raise ValueError("GSDM factor rounding policy is not applicable to GTSMR")
    kind = tropical.table_for_case(options.zone, season)
    native = tropical.standard_durations(kind)
    durations = request.durations_s or native
    supported = tuple(duration for duration in durations if duration in native)
    diagnostics = tuple(
        Diagnostic("duration_blocked", Severity.ERROR, f"{duration} s: no preliminary GTSMR source duration")
        for duration in durations
        if duration not in native
    )
    if options.route is FactorRoute.MANUAL:
        overrides = _overrides(request, Method.GTSMR, {"epw_mm": "mm", "daf": "dimensionless", "taf": "dimensionless"})
        epw, daf, taf = (_required(overrides, name) for name in ("epw_mm", "daf", "taf"))
        factors = tropical.CatchmentFactors(
            epw.parameter.value,
            SeasonKind.WINTER if kind is tropical.TableKind.SWWA_WINTER else SeasonKind.ANNUAL,
            daf.parameter.value,
            taf.parameter.value,
            epw.parameter.evidence_id,
            daf.parameter.evidence_id,
            taf.parameter.evidence_id,
            "; ".join(override.reason for override in (epw, daf, taf)),
        )
        if not supported:
            return None, diagnostics
        result = tropical.calculate_with_manual_factors(
            registries, kind, receipt.area_km2, factors, durations_s=supported
        )
    else:
        _overrides(request, Method.GTSMR, {})
        if wkt is None:
            raise ValueError("Native GTSMR factors require polygon geometry")
        if not supported:
            return None, diagnostics
        result = tropical.calculate_from_registry(
            registries, kind, receipt.area_km2, wkt=wkt, crs=engine.NATIVE_GRID_CRS, durations_s=supported
        )
    return result, diagnostics


def _gsam(
    request: AssessmentRequest,
    season: SeasonKind,
    options: CandidateOptions,
    registries: RegistrySet,
    receipt: CatchmentReceipt,
    wkt: str | None,
) -> tuple[tuple[gsam.RegistryCalculation, ...], tuple[Diagnostic, ...]]:
    zone, evidence, durations = options.zone, options.gsam_eligibility_reference, request.durations_s
    if zone not in ("coastal", "inland") or season is not SeasonKind.ANNUAL or evidence is None or not durations:
        raise ValueError("GSAM replay requires an explicit zone, annual case, eligible durations and evidence")
    if options.factor_policy is not engine.FactorPolicy.FULL_PRECISION or options.route is FactorRoute.POINT_EPW:
        raise ValueError("GSAM replay requires manual seasonal inputs or native grid means at full precision")
    if any(duration not in gsam.WORKSHEET_DURATIONS_S for duration in durations):
        raise ValueError("GSAM replay requires standard source durations from 24 to 96 hours")
    grid_means: tuple[NativePointMean, ...] = ()
    if options.route is FactorRoute.MANUAL:
        overrides = _overrides(
            request, Method.GSAM, {"summer_epw_mm": "mm", "autumn_epw_mm": "mm", "taf": "dimensionless"}
        )
        summer, autumn, taf = (_required(overrides, name) for name in ("summer_epw_mm", "autumn_epw_mm", "taf"))
        factors = gsam.CatchmentFactors(
            summer.parameter.value,
            autumn.parameter.value,
            taf.parameter.value,
            summer.parameter.evidence_id,
            autumn.parameter.evidence_id,
            taf.parameter.evidence_id,
        )
    else:
        _overrides(request, Method.GSAM, {})
        if wkt is None:
            raise ValueError("Native GSAM factors require polygon geometry")
        factors, grid_means = gsam.sample_native_factors(registries, wkt=wkt, crs=gsam.NATIVE_GRID_CRS)
    # Use the original resolved physical area, not a second area calculation
    # on the transformed native-grid sampling polygon.
    loaded = gsam.LoadedDepthArea(registries, zone)
    results: list[gsam.RegistryCalculation] = []
    diagnostics: list[Diagnostic] = []
    for duration in durations:
        try:
            result = loaded.calculate(
                receipt.area_km2,
                duration,
                factors,
                eligibility_evidence=evidence,
                interpolation=options.gsam_interpolation,
            )
        except gsam.MissingSeasonalDepth as error:
            diagnostics.append(Diagnostic("duration_blocked", Severity.ERROR, f"{duration} s: {error}"))
        else:
            results.append(replace(result, grid_means=grid_means))
    return tuple(results), tuple(diagnostics)


def calculate_candidate(
    request: AssessmentRequest,
    registries: RegistrySet,
    options: CandidateOptions,
    *,
    base: Path = Path("."),
) -> CandidateRun:
    """Calculate explicitly selected preliminary candidates with retained engine traces.

    No national zone inference, engineering adoption, envelope, scenario or storm selection.
    Exceptions from validation/providers are left to the caller; duration-level refusals
    are retained in the candidate run where the engine supports independent durations.
    """
    return _calculate_candidate(request, registries, options, base=base)


def _calculate_candidate(
    request: AssessmentRequest,
    registries: RegistrySet,
    options: CandidateOptions,
    *,
    base: Path,
    resolved: ResolvedCatchment | None = None,
) -> CandidateRun:
    method, season = _selection(request)
    if request.packs and set(request.packs) != set(registries.packs):
        raise IncompatibleResource("Selected registry profiles must match the request's exact pins")
    if method is Method.GSDM and (season is not SeasonKind.ANNUAL or options.zone is not None):
        raise ValueError("Initial GSDM replay supports annual cases without a GTSMR zone")
    if method not in (Method.GSAM, Method.GSDM, Method.GTSMR):
        raise ValueError("No preliminary engine for the requested method")
    receipt, wkt = _resolve(request, options, base, resolved)
    gs: tuple[engine.GsdmDepth, ...] = ()
    gt: tropical.RegistryCalculation | None = None
    southeast: tuple[gsam.RegistryCalculation, ...] = ()
    if method is Method.GSDM:
        gs, diagnostics = _gsdm(request, options, registries, receipt, wkt)
    elif method is Method.GTSMR:
        gt, diagnostics = _gtsmr(request, season, options, registries, receipt, wkt)
    else:
        southeast, diagnostics = _gsam(request, season, options, registries, receipt, wkt)
    has_depths = bool(gs or southeast) or gt is not None
    if has_depths:
        calculation = CalculationStatus.PARTIAL if diagnostics else CalculationStatus.COMPUTED
    else:
        calculation = CalculationStatus.BLOCKED
    if method is Method.GSAM and options.route is FactorRoute.NATIVE and receipt.source_crs_wkt is not None:
        from pyproj import CRS

        if CRS.from_user_input(receipt.source_crs_wkt) != CRS.from_user_input(gsam.NATIVE_GRID_CRS):
            diagnostics = (
                *diagnostics,
                Diagnostic(
                    "gsam_crs_area",
                    Severity.INFO,
                    f"Using the resolved catchment area ({receipt.area_km2:.6g} km2). "
                    "Raster sampling uses EPSG:4283; areas calculated in another CRS may differ. "
                    "Use consistent catchment and raster CRS when comparing areas.",
                ),
            )
    return CandidateRun(
        request=replace(request, packs=registries.packs),
        options=options,
        catchment=receipt,
        packs=registries.packs,
        toolkit_version=version("pmp-toolkit"),
        applicability=Applicability.UNCERTAIN if receipt.mode == "screening" else Applicability.NOT_ASSESSED,
        calculation=calculation,
        availability=Availability.READY if has_depths else Availability.NOT_ASSESSED,
        diagnostics=(
            Diagnostic(
                "candidate_only", Severity.WARNING, "Geographic applicability and scientific admission not assessed"
            ),
            *diagnostics,
        ),
        gsdm=gs,
        gtsmr=gt,
        gsam=southeast,
    )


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
        """All cases, including blocked and inapplicable selections."""
        return self.result.cases

    def write_json(self, destination: Path | str) -> None:
        """Write the canonical assessment result for scenario replay."""
        from pmp_toolkit.reporting import write_assessment

        write_assessment(self, result_json=Path(destination))

    def write_docx(self, destination: Path | str) -> None:
        """Write an editable assessment worksheet."""
        from pmp_toolkit.reporting import write_assessment

        write_assessment(self, report_docx=Path(destination))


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
            run = _calculate_candidate(case_request, registries, option, base=base, resolved=resolved)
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

    None method/season selections discover dimensions from these rules only. None
    durations select the exact qualified axes for each zone. No national mapping,
    duration interpolation, automatic factor assignment or adoption is inferred.
    Requires the optional GIS extra. The caller must establish scientific rule
    qualification; resource identity and installation are verified here.
    Absent rules default to not assessed; a provider can explicitly report a
    missing, incompatible or unadmitted method/season pair.
    """
    _nonblank(qualification_reference, "Qualified rule evidence reference required")
    if request.packs and set(request.packs) != set(registries.packs):
        raise IncompatibleResource("Selected registry profiles must match the request's exact pins")
    resolved = _resolve_gis(request, base, vector_batch)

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
        _catchment_receipt(resolved),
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
    """Bind explicit inputs to GSDM, preserving evidence for each override."""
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


@dataclass(frozen=True, slots=True)
class EnvelopeRun:
    """A provisional fit with its original preliminary calculation records."""

    gtsmr: CandidateRun
    gsdm: CandidateRun | None
    no_gsdm_reason: str | None
    envelope: duration_envelope.EnvelopeResult
    review: ReviewStatus = ReviewStatus.REVIEW_REQUIRED


def fit_candidate_envelope(
    gtsmr: CandidateRun,
    gsdm: CandidateRun | None,
    *,
    case_reference: str,
    eligibility_reference: str,
    no_gsdm_reason: str | None = None,
    twelve_hour_policy: duration_envelope.TwelveHourPolicy = duration_envelope.TwelveHourPolicy.OMIT,
    twelve_hour_reference: str | None = None,
    twelve_hour_depth_mm: float | None = None,
) -> EnvelopeRun:
    """Fit explicitly eligible, complete preliminary runs without inferring eligibility."""
    method, season = _selection(gtsmr.request)
    if method is not Method.GTSMR or gtsmr.gtsmr is None or gtsmr.calculation is not CalculationStatus.COMPUTED:
        raise ValueError("Envelope requires a complete GTSMR preliminary run")
    if gtsmr.catchment.mode == "screening":
        raise ValueError("Screening inputs cannot establish an eligible envelope")
    if gsdm is None:
        _nonblank(no_gsdm_reason, "Explicit reason for absent GSDM anchors required")
    else:
        if no_gsdm_reason is not None:
            raise ValueError("Cannot supply both GSDM anchors and a reason for their absence")
        if (
            _selection(gsdm.request) != (Method.GSDM, season)
            or gsdm.calculation is not CalculationStatus.COMPUTED
            or not gsdm.gsdm
        ):
            raise ValueError("Envelope requires a complete GSDM run for the same season")
        if (
            gsdm.request.catchment != gtsmr.request.catchment
            or gsdm.catchment != gtsmr.catchment
            or gsdm.options.area_evidence != gtsmr.options.area_evidence
            or set(gsdm.packs) != set(gtsmr.packs)
            or gsdm.toolkit_version != gtsmr.toolkit_version
        ):
            raise ValueError("Envelope inputs must identify the same catchment, build and pack selection")
    fitted = duration_envelope.fit_duration_envelope(
        () if gsdm is None else gsdm.depths,
        gtsmr.depths,
        case_reference=case_reference,
        eligibility_reference=eligibility_reference,
        twelve_hour_policy=twelve_hour_policy,
        twelve_hour_reference=twelve_hour_reference,
        twelve_hour_depth_mm=twelve_hour_depth_mm,
    )
    return EnvelopeRun(gtsmr, gsdm, no_gsdm_reason, fitted)


class DepthKind(StrEnum):
    HISTORICAL = "historical"
    SCENARIO = "scenario"


@dataclass(frozen=True, slots=True)
class StormRequest:
    """An explicitly chosen gross depth; no climate or adoption inference."""

    method: Method
    season: SeasonKind
    area_km2: float
    duration_s: int
    timestep_s: int
    gross_depth_mm: float
    pattern_id: str
    depth_kind: DepthKind
    depth_reference: str
    eligibility_reference: str
    zone: str | None = None
    standard_area_km2: float | None = None

    def __post_init__(self) -> None:
        if type(self.method) is not Method or type(self.season) is not SeasonKind:
            raise ValueError("Explicit method and season required")
        if type(self.depth_kind) is not DepthKind:
            raise ValueError("Explicit historical or scenario depth kind required")
        _nonblank(self.depth_reference, "Gross-depth reference required")
        _nonblank(self.eligibility_reference, "Eligibility reference required")


@dataclass(frozen=True, slots=True)
class StormRun:
    request: StormRequest
    packs: tuple[PackReference, ...]
    toolkit_version: str
    series: temporal.RainfallSeries
    review: ReviewStatus = ReviewStatus.REVIEW_REQUIRED


def generate_storm(request: StormRequest, registries: RegistrySet) -> StormRun:
    """Load an exact installed pattern and distribute the supplied gross depth once."""
    if request.method is Method.GSDM:
        if request.zone is not None or request.season is not SeasonKind.ANNUAL:
            raise ValueError("Initial GSDM storm replay supports annual cases without a zone")
    elif request.method is Method.GTSMR:
        if request.zone is None:
            raise ValueError("GTSMR requires an explicit zone")
    elif request.method is Method.GSAM:
        if (
            request.zone is None
            or request.season is not SeasonKind.ANNUAL
            or request.depth_kind is not DepthKind.HISTORICAL
        ):
            raise ValueError("GSAM design storms require an explicit zone and historical annual depth")
    else:
        raise ValueError("No temporal workflow for this method")
    # The gross depth is supplied independently of the preliminary depth tables.
    # Only the selected temporal catalogue determines available GTSMR seasons.
    resource_id = next(
        (identifier for identifier, case in temporal.RESOURCE_IDS.items() if case == (request.method, request.zone)),
        None,
    )
    if resource_id is None:
        raise ValueError("Unsupported temporal method/zone")
    selection = temporal.load_pattern(
        registries.resolve(resource_id),
        resource_id,
        duration_seconds=request.duration_s,
        catchment_area_km2=request.area_km2,
        pattern_id=request.pattern_id,
        season=request.season,
        standard_area_km2=request.standard_area_km2,
    )
    series = temporal.rainfall_series(selection, request.gross_depth_mm, request.timestep_s)
    return StormRun(request, registries.packs, version("pmp-toolkit"), series)
