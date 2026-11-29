"""Explicit preliminary candidate replay; never establish geographic eligibility or adoption."""

from __future__ import annotations

# Shapely and PyProj have incomplete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass, replace
from enum import StrEnum
from importlib.metadata import version
from pathlib import Path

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
from pmp_toolkit.data.contract import IncompatibleResource
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.methods import gtsmr as tropical
from pmp_toolkit.methods.gsdm import dda, engine
from pmp_toolkit.rainfall import envelope as duration_envelope
from pmp_toolkit.rainfall import temporal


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

    def __post_init__(self) -> None:
        if type(self.route) is not FactorRoute or type(self.factor_policy) is not engine.FactorPolicy:
            raise ValueError("Unknown factor route or policy")
        _nonblank(self.area_evidence, "Area evidence is required")
        if self.zone is not None:
            _nonblank(self.zone, "Zone must be nonblank")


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

    @property
    def depths(self) -> tuple[DepthEstimate, ...]:
        if self.gtsmr is not None:
            return self.gtsmr.preliminary.depths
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


def _resolve(request: AssessmentRequest, options: CandidateOptions, base: Path) -> tuple[CatchmentReceipt, str | None]:
    catchment = request.catchment
    if isinstance(catchment, ManualCatchment):
        if options.route is not FactorRoute.MANUAL:
            raise ValueError("Manual area requires manual factors")
        return CatchmentReceipt(catchment.area_km2, "declared_manual", "manual_area"), None
    if options.route is FactorRoute.NATIVE and isinstance(catchment, PointAreaCatchment):
        raise ValueError("Native polygon averaging cannot use point-area screening")
    if options.route is FactorRoute.POINT_EPW and not isinstance(catchment, PointAreaCatchment):
        raise ValueError("Point EPW requires a representative point-area input")
    # Import optional GIS only for spatial inputs. The existing resolver owns area and identity.
    try:
        import shapely
        from pyogrio.errors import DataLayerError, DataSourceError, FeatureError, GeometryError
        from pyproj.exceptions import ProjError

        # Public PyProj API; its stub omits the re-export.
        from pyproj.network import is_network_enabled  # pyright: ignore[reportPrivateImportUsage]
        from shapely.errors import GEOSException

        from pmp_toolkit.gis.catchments import AREA_CRS, reproject_polygon, resolve_catchment
    except ImportError as error:
        raise IncompatibleResource("Install pmp-toolkit[gis] for spatial inputs") from error
    if is_network_enabled():
        raise ValueError("Disable PROJ network access for offline candidate replay")
    if isinstance(catchment, VectorCatchment):
        catchment = replace(catchment, path=str(base / Path(catchment.path).expanduser()))
    try:
        resolved = resolve_catchment(catchment)
        receipt = CatchmentReceipt(
            resolved.area_km2,
            resolved.area_method,
            "screening" if resolved.screening else "polygon",
            resolved.geometry_sha256,
            resolved.source_geometry_sha256,
            resolved.source_crs_wkt,
            tuple((item.name, item.sha256) for item in resolved.source_files),
            resolved.layer,
            resolved.feature_ids,
            resolved.gis_versions,
            resolved.footprint_area_km2,
        )
        if options.route is not FactorRoute.NATIVE:
            return receipt, None
        if resolved.geometry is None or resolved.screening:
            raise ValueError("Native averaging requires a real resolved polygon")
        native = reproject_polygon(resolved.geometry, AREA_CRS, engine.NATIVE_GRID_CRS)
        return receipt, shapely.to_wkt(native, rounding_precision=-1)
    except (ProjError, GEOSException, DataLayerError, DataSourceError, FeatureError, GeometryError, Warning) as error:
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
    method, season = _selection(request)
    if request.packs and set(request.packs) != set(registries.packs):
        raise IncompatibleResource("Selected registry profiles must match the request's exact pins")
    if method is Method.GSDM and (season is not SeasonKind.ANNUAL or options.zone is not None):
        raise ValueError("Initial GSDM replay supports annual cases without a GTSMR zone")
    if method not in (Method.GSDM, Method.GTSMR):
        raise ValueError("No preliminary engine for the requested method")
    receipt, wkt = _resolve(request, options, base)
    gs: tuple[engine.GsdmDepth, ...] = ()
    gt: tropical.RegistryCalculation | None = None
    if method is Method.GSDM:
        gs, diagnostics = _gsdm(request, options, registries, receipt, wkt)
    else:
        gt, diagnostics = _gtsmr(request, season, options, registries, receipt, wkt)
    has_depths = bool(gs) or gt is not None
    if has_depths:
        calculation = CalculationStatus.PARTIAL if diagnostics else CalculationStatus.COMPUTED
    else:
        calculation = CalculationStatus.BLOCKED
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
