"""Manual-input GSDM candidate engine (BoM 2003 §§4.2–4.5; GTSMR 2005 §2.6)."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext
from enum import StrEnum
from math import fsum, isclose

from pmp_toolkit.core.models import DepthEstimate, RawDepth, ResourceReference
from pmp_toolkit.data.raster import NativePointMean, native_point_mean
from pmp_toolkit.data.registry import Registry

from .dda import (
    RESOURCE_ID,
    SCHEMA_ID,
    GsdmError,
    LoadedDda,
    Terrain,
    finite_number,
    positive_number,
    validate_area,
    validate_duration,
)

ANNUAL_EPW_ID = "bom.epw.annual"
WINTER_EPW_ID = "bom.gtsmr.epw.winter"
NATIVE_GRID_SCHEMA = "bom.native-grid-v1"
NATIVE_GRID_CRS = "EPSG:4283"
GSDM_EPW_DIVISOR_MM = 104.5


def _evidence(value: object) -> None:
    if not isinstance(value, str) or not value.strip():
        raise GsdmError("Input requires a nonblank evidence locator")


def _round(value: float, quantum: str) -> float:
    # Decimal from the shortest round-trip representation of binary64;
    # no intermediate integer-depth rounding and no arbitrary tie tolerance.
    with localcontext() as context:
        context.prec = 350
        return finite_number(float(Decimal(str(value)).quantize(Decimal(quantum), rounding=ROUND_HALF_UP)), "rounding")


class FactorPolicy(StrEnum):
    FULL_PRECISION = "full_precision"
    WORKSHEET_EAF_2DP = "worksheet_eaf_2dp"


class MoistureRoute(StrEnum):
    MANUAL = "manual_figure3"
    ANNUAL_NATIVE = "annual_native_epw"
    WINTER_NATIVE = "winter_native_epw"
    POINT_SCREENING = "point_epw_screening"


@dataclass(frozen=True, slots=True)
class TerrainFractions:
    smooth: float
    rough: float
    evidence: str

    def __post_init__(self) -> None:
        _evidence(self.evidence)
        if any(not 0 <= finite_number(value, "terrain fraction") <= 1 for value in (self.smooth, self.rough)):
            raise GsdmError("Terrain fractions must be in 0..1")
        if not isclose(fsum((self.smooth, self.rough)), 1, rel_tol=0, abs_tol=1e-12):
            raise GsdmError("Smooth and rough fractions must sum to one")


def _elevation_factor(mean_elevation_m: float) -> float:
    return 1 - max(0.0, finite_number(mean_elevation_m, "mean elevation") - 1500) / 6000


@dataclass(frozen=True, slots=True)
class Elevation:
    raw_factor: float
    evidence: str
    mean_elevation_m: float | None = None

    def __post_init__(self) -> None:
        _evidence(self.evidence)
        if not 0.85 <= finite_number(self.raw_factor, "EAF") <= 1:
            raise GsdmError("EAF outside the worksheet range 0.85..1; no clipping")
        if self.mean_elevation_m is not None and self.raw_factor != _elevation_factor(self.mean_elevation_m):
            raise GsdmError("EAF inconsistent with mean elevation")

    @classmethod
    def from_mean(cls, mean_elevation_m: float, evidence: str) -> "Elevation":
        return cls(_elevation_factor(mean_elevation_m), evidence, mean_elevation_m)


@dataclass(frozen=True, slots=True)
class Moisture:
    raw_factor: float
    evidence: str
    route: MoistureRoute = MoistureRoute.MANUAL
    epw_mm: float | None = None
    native_mean: NativePointMean | None = None
    winter_eligibility_reference: str | None = None

    def __post_init__(self) -> None:
        _evidence(self.evidence)
        positive_number(self.raw_factor, "MAF")
        if type(self.route) is not MoistureRoute:
            raise GsdmError("Unsupported moisture route")
        if self.route is MoistureRoute.WINTER_NATIVE:
            _evidence(self.winter_eligibility_reference)
        elif self.winter_eligibility_reference is not None:
            raise GsdmError("Winter eligibility is only valid with winter native EPW")
        if self.route is MoistureRoute.MANUAL:
            if self.epw_mm is not None or self.native_mean is not None:
                raise GsdmError("Manual MAF cannot also declare EPW")
            return
        if self.epw_mm is None or self.raw_factor != positive_number(self.epw_mm, "EPW") / GSDM_EPW_DIVISOR_MM:
            raise GsdmError("GSDM MAF must use EPW / 104.5 mm")
        if self.route in (MoistureRoute.ANNUAL_NATIVE, MoistureRoute.WINTER_NATIVE):
            mean = self.native_mean
            expected = WINTER_EPW_ID if self.route is MoistureRoute.WINTER_NATIVE else ANNUAL_EPW_ID
            if (
                mean is None
                or mean.resource.resource_id != expected
                or mean.resource.resource_schema != NATIVE_GRID_SCHEMA
                or mean.crs != NATIVE_GRID_CRS
                or mean.dtype != "float64"
                or mean.centre_count <= 0
                or mean.valid_count != mean.centre_count
                or mean.nodata_count != 0
                or mean.invalid_count != 0
                or mean.mean != self.epw_mm
                or mean.aggregation != "arithmetic mean of enclosed native grid centres"
                or mean.coverage != "complete extent and selected-cell coverage"
            ):
                raise GsdmError("Native EPW requires the complete qualified season-specific grid-centre mean")
            if self.route is MoistureRoute.WINTER_NATIVE and not -90 <= mean.catchment_bounds[3] < -30:
                raise GsdmError("Winter GSDM requires a catchment entirely south of 30 degrees south")
        elif self.native_mean is not None:
            raise GsdmError("Point screening cannot declare polygon averaging")

    @classmethod
    def from_annual_mean(cls, mean: NativePointMean) -> "Moisture":
        return cls(
            mean.mean / GSDM_EPW_DIVISOR_MM,
            "GTSMR September 2005 §2.6; annual native grid-centre mean",
            MoistureRoute.ANNUAL_NATIVE,
            mean.mean,
            mean,
        )

    @classmethod
    def from_winter_mean(cls, mean: NativePointMean, *, eligibility_reference: str) -> "Moisture":
        """Explicit winter EPW route; not the GTSMR winter divisor or Figure 7."""
        return cls(
            mean.mean / GSDM_EPW_DIVISOR_MM,
            "GTSMR September 2005 §2.6; winter native grid-centre mean",
            MoistureRoute.WINTER_NATIVE,
            mean.mean,
            mean,
            eligibility_reference,
        )

    @classmethod
    def from_point_epw(cls, epw_mm: float, evidence: str) -> "Moisture":
        return cls(
            positive_number(epw_mm, "point EPW") / GSDM_EPW_DIVISOR_MM,
            evidence,
            MoistureRoute.POINT_SCREENING,
            epw_mm,
        )


def annual_moisture(registry: Registry, *, wkt: str, crs: str) -> Moisture:
    """Use only the selected annual native EPW resource; geometry already in its CRS."""
    item = registry.metadata(ANNUAL_EPW_ID)
    if item["units"] != "mm" or item.get("crs") != NATIVE_GRID_CRS:
        raise GsdmError(f"Annual EPW resource must declare mm and adopted {NATIVE_GRID_CRS}")
    return Moisture.from_annual_mean(native_point_mean(registry, ANNUAL_EPW_ID, NATIVE_GRID_SCHEMA, wkt=wkt, crs=crs))


def winter_moisture(registry: Registry, *, wkt: str, crs: str, eligibility_reference: str) -> Moisture:
    """Explicit winter-only resource, with independently established eligibility."""
    _evidence(eligibility_reference)
    item = registry.metadata(WINTER_EPW_ID)
    if item["units"] != "mm" or item.get("crs") != NATIVE_GRID_CRS:
        raise GsdmError(f"Winter EPW resource must declare mm and adopted {NATIVE_GRID_CRS}")
    mean = native_point_mean(registry, WINTER_EPW_ID, NATIVE_GRID_SCHEMA, wkt=wkt, crs=crs)
    return Moisture.from_winter_mean(mean, eligibility_reference=eligibility_reference)


@dataclass(frozen=True, slots=True)
class GsdmInput:
    area_km2: float
    duration_s: int
    maximum_duration_s: int
    area_evidence: str
    duration_limit_evidence: str
    moisture: Moisture
    elevation: Elevation
    terrain: TerrainFractions | None = None
    factor_policy: FactorPolicy = FactorPolicy.FULL_PRECISION

    def __post_init__(self) -> None:
        validate_area(self.area_km2)
        validate_duration(self.duration_s)
        validate_duration(self.maximum_duration_s)
        _evidence(self.area_evidence)
        _evidence(self.duration_limit_evidence)
        if self.duration_s > self.maximum_duration_s:
            raise GsdmError("Requested duration exceeds the supplied applicability limit")
        if type(self.moisture) is not Moisture or type(self.elevation) is not Elevation:
            raise GsdmError("Explicit moisture and elevation inputs are required")
        if self.area_km2 == 0 and self.moisture.route in (MoistureRoute.ANNUAL_NATIVE, MoistureRoute.WINTER_NATIVE):
            raise GsdmError("Zero-area point estimates cannot use polygon EPW averaging")
        if self.moisture.route is MoistureRoute.WINTER_NATIVE and self.area_km2 > 500:
            raise GsdmError("Winter GSDM area must not exceed 500 km²")
        if self.terrain is not None and type(self.terrain) is not TerrainFractions:
            raise GsdmError("Invalid terrain fractions")
        if self.duration_s > 3600 and self.terrain is None:
            raise GsdmError("Terrain fractions required above one hour")
        if type(self.factor_policy) is not FactorPolicy:
            raise GsdmError("Unknown factor rounding policy")

    def active_terrain(self) -> tuple[tuple[Terrain, float], ...]:
        if self.duration_s <= 3600:
            return ((Terrain.COMBINED, 1.0),)
        terrain = self.terrain
        if terrain is None:
            raise GsdmError("Missing terrain fractions")
        return tuple(
            (category, fraction)
            for category, fraction in ((Terrain.SMOOTH, terrain.smooth), (Terrain.ROUGH, terrain.rough))
            if fraction > 0
        )


@dataclass(frozen=True, slots=True)
class GsdmDepth:
    """Unadopted candidate, with exact raw/used inputs and source identities."""

    inputs: GsdmInput
    depth: DepthEstimate
    weighted_dda_mm: float
    raw_maf: float
    used_maf: float
    raw_eaf: float
    used_eaf: float
    full_precision_adjusted_mm: float
    dda_evidence: str
    resources: tuple[ResourceReference, ...]
    dda_distribution: str
    screening: bool


def _calculate(
    inputs: GsdmInput,
    components: tuple[RawDepth, ...],
    evidence: str,
    dda: LoadedDda | None,
) -> GsdmDepth:
    _evidence(evidence)
    values = {component.component: positive_number(component.depth_mm, "raw DDA") for component in components}
    if len(values) != len(components):
        raise GsdmError("Duplicate raw DDA components")
    active = inputs.active_terrain()
    allowed = {Terrain.COMBINED.value} if inputs.duration_s <= 3600 else {Terrain.SMOOTH.value, Terrain.ROUGH.value}
    if not {terrain.value for terrain, _ in active} <= values.keys() or not values.keys() <= allowed:
        raise GsdmError("Missing or incompatible raw DDA components")
    try:
        weighted = positive_number(fsum(values[terrain.value] * weight for terrain, weight in active), "weighted DDA")
    except OverflowError as exc:
        raise GsdmError("Weighted DDA exceeds finite range") from exc
    maf, eaf = inputs.moisture.raw_factor, inputs.elevation.raw_factor
    used_eaf = _round(eaf, "0.01") if inputs.factor_policy is FactorPolicy.WORKSHEET_EAF_2DP else eaf
    adjusted = positive_number(weighted * maf * used_eaf, "adjusted PMP")
    full = positive_number(weighted * maf * eaf, "full-precision PMP")
    resources: list[ResourceReference] = []
    if dda is not None:
        if dda.reference.resource_id != RESOURCE_ID or dda.reference.resource_schema != SCHEMA_ID:
            raise GsdmError("Wrong bound DDA resource identity")
        resources.append(dda.reference)
    mean = inputs.moisture.native_mean
    if mean is not None:
        if dda is not None and mean.resource.pack.pack_version != dda.reference.pack.pack_version:
            raise GsdmError("DDA and EPW must belong to the same selected pack version")
        resources.append(mean.resource)
    return GsdmDepth(
        inputs,
        DepthEstimate(inputs.duration_s, components, adjusted, _round(adjusted, "1E1")),
        weighted,
        maf,
        maf,
        eaf,
        used_eaf,
        full,
        evidence,
        tuple(resources),
        dda.distribution if dda is not None else "manual_unadmitted",
        inputs.area_km2 == 0 or inputs.moisture.route is MoistureRoute.POINT_SCREENING,
    )


def calculate_manual(inputs: GsdmInput, components: tuple[RawDepth, ...], *, evidence: str) -> GsdmDepth:
    """Replay explicit chart readings/fixtures, not a resource admission or adopted value."""
    return _calculate(inputs, components, evidence, None)


def calculate_gsdm(inputs: GsdmInput, dda: LoadedDda) -> GsdmDepth:
    """Compute a candidate using bound DDA data; no applicability inference or adoption."""
    components = tuple(
        RawDepth(terrain.value, dda.table.depth(inputs.duration_s, terrain, inputs.area_km2))
        for terrain, _ in inputs.active_terrain()
    )
    return _calculate(inputs, components, "BoM June 2003 Figure 4; bound tabulation", dda)
