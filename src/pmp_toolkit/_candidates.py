"""Compute preliminary method candidates and fit explicitly qualified envelopes."""

from __future__ import annotations

# Shapely and PyProj have incomplete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass, replace
from enum import StrEnum
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    Availability,
    CalculationStatus,
    DepthEstimate,
    Diagnostic,
    ManualCatchment,
    ManualOverride,
    Method,
    PackReference,
    PointAreaCatchment,
    ReviewStatus,
    SeasonKind,
    Severity,
    VectorCatchment,
)
from pmp_toolkit.core.validation import require_text
from pmp_toolkit.data.contract import IncompatibleResource
from pmp_toolkit.data.raster import NativePointMean
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.methods import gsam
from pmp_toolkit.methods import gtsmr as tropical
from pmp_toolkit.methods.gsdm import dda, engine
from pmp_toolkit.rainfall import envelope as duration_envelope

if TYPE_CHECKING:
    from pmp_toolkit.gis.catchments import ResolvedCatchment
    from pmp_toolkit.gis.vector import VectorBatch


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
        require_text(self.area_evidence, "Area evidence")
        if self.zone is not None:
            require_text(self.zone, "Zone")
        if self.gsam_eligibility_reference is not None:
            require_text(self.gsam_eligibility_reference, "GSAM eligibility evidence")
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


def resolve_gis(request: AssessmentRequest, base: Path, vector_batch: VectorBatch | None = None) -> ResolvedCatchment:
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


def catchment_receipt(resolved: ResolvedCatchment) -> CatchmentReceipt:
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


def _same_xy_crs(source: str, target: str) -> bool:
    """Compare validated CRS definitions for the Toolkit's always-XY geometry convention."""
    from pyproj import CRS

    return CRS.from_user_input(source).equals(CRS.from_user_input(target), ignore_axis_order=True)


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
        resolved = resolve_gis(request, base)
    receipt = catchment_receipt(resolved)
    if options.route is not FactorRoute.NATIVE:
        return receipt, None
    if resolved.geometry is None or resolved.screening:
        raise ValueError("Native averaging requires a real resolved polygon")

    import shapely
    from pyproj.exceptions import ProjError
    from shapely.errors import GEOSException

    from pmp_toolkit.gis.catchments import AREA_CRS, reproject_polygon

    try:
        if request.methods == (Method.GSAM,) and resolved.source_geometry is not None and resolved.source_crs_wkt:
            native = reproject_polygon(resolved.source_geometry, resolved.source_crs_wkt, gsam.NATIVE_GRID_CRS)
        elif (
            resolved.source_geometry is not None
            and resolved.source_crs_wkt
            and _same_xy_crs(resolved.source_crs_wkt, engine.NATIVE_GRID_CRS)
        ):
            # An equal-area round trip can move GSDM or GTSMR boundaries
            # across native grid centres. Keep the original footprint.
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
    return calculate_resolved_candidate(request, registries, options, base=base)


def calculate_resolved_candidate(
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
        if not _same_xy_crs(receipt.source_crs_wkt, gsam.NATIVE_GRID_CRS):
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
        require_text(no_gsdm_reason, "Reason for absent GSDM anchors")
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
