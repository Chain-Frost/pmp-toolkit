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
    Availability,
    AssessmentRequest,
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
        if not isinstance(self.area_evidence, str) or not self.area_evidence.strip():
            raise ValueError("Area evidence is required")
        if self.zone is not None and (not isinstance(self.zone, str) or not self.zone.strip()):
            raise ValueError("Zone must be nonblank")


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


def _resolve(
    request: AssessmentRequest, options: CandidateOptions, base: Path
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
    # Import optional GIS only for spatial inputs. The existing resolver owns area and identity.
    try:
        import pyproj
        import shapely
        from pyogrio.errors import DataLayerError, DataSourceError, FeatureError, GeometryError
        from pyproj.exceptions import ProjError
        from shapely.errors import GEOSException

        from pmp_toolkit.gis.catchments import AREA_CRS, resolve_catchment, validate_polygon
    except ImportError as error:
        raise IncompatibleResource("Install pmp-toolkit[gis] for spatial inputs") from error
    if pyproj.network.is_network_enabled():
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
        transformer = pyproj.Transformer.from_crs(
            AREA_CRS, engine.NATIVE_GRID_CRS, always_xy=True, allow_ballpark=False
        )
        native = validate_polygon(shapely.transform(resolved.geometry, transformer.transform, interleaved=False))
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
        moisture = engine.annual_moisture(
            registries.resolve(engine.ANNUAL_EPW_ID), wkt=wkt, crs=engine.NATIVE_GRID_CRS
        )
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
