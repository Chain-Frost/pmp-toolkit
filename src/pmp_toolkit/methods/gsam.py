"""GSAM worksheet arithmetic; not a geographic or final-envelope assessment."""

from dataclasses import dataclass, replace
from enum import StrEnum
from math import floor, isfinite, log1p
from typing import cast

from pmp_toolkit.core.models import DepthEstimate, GeometryCatchment, RawDepth, ResourceReference
from pmp_toolkit.data.raster import NativePointMean, native_point_means
from pmp_toolkit.data.registry import Registry, RegistrySet

# HRS4, chapter 4; corroborated by the published two-season worksheets.
SUMMER_STANDARD_EPW_MM = 80.8
AUTUMN_STANDARD_EPW_MM = 71.0
WORKSHEET_DURATIONS_S = (86400, 129600, 172800, 259200, 345600)


def _positive(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a positive finite number")
    try:
        valid = isfinite(value) and value > 0
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(f"{label} must be a positive finite number")
    return float(value)


def _evidence(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} requires explicit evidence")
    return value


def modified_topographic_factor(enhancement: float) -> float:
    """HRS4 Table 4 and Figure 17 modification of an *unmodified* point enhancement.

    Do not apply to a prepared, already modified TAF field. The transformation
    is nonlinear and precedes spatial averaging of the unmodified field.
    """
    _positive(enhancement, "enhancement")
    if enhancement <= 1:
        return 1.0
    if enhancement <= 1.5:
        return float(enhancement)
    if enhancement < 2.5:
        return 0.5 * enhancement + 0.75
    return 2.0


@dataclass(frozen=True, slots=True)
class CatchmentFactors:
    """Explicit native-grid means or independently evidenced worksheet inputs.

    Summer/annual and autumn EPW must be supplied separately. TAF is already
    modified; no GTSMR decay adjustment or additional elevation correction.
    """

    summer_epw_mm: float
    autumn_epw_mm: float
    taf: float
    summer_evidence: str
    autumn_evidence: str
    taf_evidence: str

    def __post_init__(self) -> None:
        _positive(self.summer_epw_mm, "summer EPW")
        _positive(self.autumn_epw_mm, "autumn EPW")
        _positive(self.taf, "modified TAF")
        if not 1 <= self.taf <= 2:
            raise ValueError("modified TAF must lie in [1, 2]")
        _evidence(self.summer_evidence, "summer EPW")
        _evidence(self.autumn_evidence, "autumn EPW")
        _evidence(self.taf_evidence, "TAF")

    @property
    def summer_maf(self) -> float:
        return self.summer_epw_mm / SUMMER_STANDARD_EPW_MM

    @property
    def autumn_maf(self) -> float:
        return self.autumn_epw_mm / AUTUMN_STANDARD_EPW_MM


@dataclass(frozen=True, slots=True)
class PreliminaryResult:
    """Unenveloped worksheet values, not an adopted design estimate."""

    factors: CatchmentFactors
    raw_depth_evidence: str
    summer_adjusted_mm: float
    autumn_adjusted_mm: float
    depth: DepthEstimate


def calculate_preliminary(
    duration_s: int,
    summer_raw_mm: float,
    autumn_raw_mm: float,
    factors: CatchmentFactors,
    *,
    raw_depth_evidence: str,
) -> PreliminaryResult:
    """Calculate two-season GSAM preliminary depth from explicit raw depths.

    Only worksheet durations are accepted here. This is not a statement of
    eligibility for every location or area. The caller must establish the
    applicable source curves and geographic/duration/season domain separately.
    No area interpolation, duration envelope or engineering adoption.
    """
    if type(duration_s) is not int or duration_s not in WORKSHEET_DURATIONS_S:
        raise ValueError("unsupported GSAM worksheet duration")
    _positive(summer_raw_mm, "summer raw depth")
    _positive(autumn_raw_mm, "autumn raw depth")
    _evidence(raw_depth_evidence, "raw depths")

    summer = summer_raw_mm * factors.summer_maf * factors.taf
    autumn = autumn_raw_mm * factors.autumn_maf * factors.taf
    _positive(summer, "summer adjusted depth")
    _positive(autumn, "autumn adjusted depth")
    return PreliminaryResult(
        factors=factors,
        raw_depth_evidence=raw_depth_evidence,
        summer_adjusted_mm=summer,
        autumn_adjusted_mm=autumn,
        depth=DepthEstimate(
            duration_s=duration_s,
            raw_depths=(RawDepth("summer", summer_raw_mm), RawDepth("autumn", autumn_raw_mm)),
            adjusted_mm=max(summer, autumn),
            preliminary_rounded_mm=10 * floor(max(summer, autumn) / 10 + 0.5),
        ),
    )


TABLE_SCHEMA = "gsam.depth-area-v1"
GRID_SCHEMA = "bom.native-grid-v1"
ANNUAL_EPW_ID = "bom.epw.annual"
AUTUMN_EPW_ID = "bom.gsam.epw.autumn"
TAF_ID = "bom.gsam.taf"  # The prepared field must already contain modified PMP TAF values.
NATIVE_GRID_CRS = "EPSG:4283"


@dataclass(frozen=True, slots=True)
class DepthNode:
    season: str
    duration_s: int
    area_km2: float
    depth_mm: float | None
    source_locator: str
    missing_reason: str | None

    def __post_init__(self) -> None:
        if self.season not in ("summer", "autumn", "winter", "spring"):
            raise ValueError("unknown source season")
        if type(self.duration_s) is not int or self.duration_s <= 0:
            raise ValueError("duration must be a positive integer in seconds")
        _positive(self.area_km2, "area")
        _evidence(self.source_locator, "source locator")
        if self.depth_mm is None:
            _evidence(self.missing_reason, "missing depth")
        else:
            _positive(self.depth_mm, "raw depth")
            if self.missing_reason is not None:
                raise ValueError("available depth cannot have a missing reason")


class MissingSeasonalDepth(ValueError):
    """The selected duration lacks a source value or an admissible bracket."""


@dataclass(frozen=True, slots=True)
class DepthAreaTable:
    zone: str
    policy_evidence: str
    nodes: tuple[DepthNode, ...]

    def __post_init__(self) -> None:
        if self.zone not in ("coastal", "inland"):
            raise ValueError("unknown GSAM zone")
        _evidence(self.policy_evidence, "table policy")
        if not self.nodes:
            raise ValueError("empty GSAM table")
        keys = {(n.season, n.duration_s, n.area_km2) for n in self.nodes}
        if len(keys) != len(self.nodes):
            raise ValueError("duplicate GSAM source node")

    def exact_node(self, season: str, duration_s: int, area_km2: float) -> DepthNode:
        _positive(area_km2, "area")
        if type(duration_s) is not int or duration_s <= 0:
            raise ValueError("duration must be a positive integer in seconds")
        for node in self.nodes:
            if (node.season, node.duration_s, node.area_km2) == (season, duration_s, area_km2):
                if node.depth_mm is None:
                    raise MissingSeasonalDepth(f"unavailable GSAM source node: {node.missing_reason}")
                return node
        raise MissingSeasonalDepth("no exact GSAM source node; interpolation is not qualified")

    def log_area_depth(self, season: str, duration_s: int, area_km2: float) -> tuple[float, str]:
        """Interpolate in the published plot coordinates, using adjacent source cells."""
        area = _positive(area_km2, "area")
        if type(duration_s) is not int or duration_s not in WORKSHEET_DURATIONS_S:
            raise ValueError("unsupported GSAM worksheet duration")
        nodes = sorted(
            (node for node in self.nodes if (node.season, node.duration_s) == (season, duration_s)),
            key=lambda node: node.area_km2,
        )
        for node in nodes:
            if node.area_km2 == area:
                if node.depth_mm is None:
                    raise MissingSeasonalDepth(f"unavailable GSAM source node: {node.missing_reason}")
                return node.depth_mm, node.source_locator
        for left, right in zip(nodes, nodes[1:]):
            if left.area_km2 < area < right.area_km2:
                if left.depth_mm is None or right.depth_mm is None:
                    raise MissingSeasonalDepth("GSAM interpolation requires two available adjacent source nodes")
                span = right.area_km2 - left.area_km2
                fraction = log1p((area - left.area_km2) / left.area_km2) / log1p(span / left.area_km2)
                depth = left.depth_mm + fraction * (right.depth_mm - left.depth_mm)
                return depth, f"log-area interpolation between {left.source_locator} and {right.source_locator}"
        raise MissingSeasonalDepth("no GSAM source bracket; extrapolation is unsupported")


def _object(value: object, fields: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("expected GSAM JSON object")
    obj = cast(dict[str, object], value)
    if obj.keys() != fields:
        raise ValueError("unexpected or missing GSAM JSON fields")
    return obj


def decode_depth_area(value: object) -> DepthAreaTable:
    """Decode the candidate Datapack exact-node schema without inferring data."""
    obj = _object(value, {"zone", "policy_evidence", "nodes"})
    raw_nodes = obj["nodes"]
    if not isinstance(raw_nodes, list):
        raise ValueError("expected GSAM source node array")
    nodes: list[DepthNode] = []
    for raw in cast(list[object], raw_nodes):
        row = _object(raw, {"season", "duration_s", "area_km2", "depth_mm", "source_locator", "missing_reason"})
        duration = row["duration_s"]
        if type(duration) is not int:
            raise ValueError("duration must be an integer")
        depth = row["depth_mm"]
        reason = row["missing_reason"]
        nodes.append(
            DepthNode(
                _evidence(row["season"], "source season"),
                duration,
                _positive(row["area_km2"], "area"),
                None if depth is None else _positive(depth, "depth"),
                _evidence(row["source_locator"], "source locator"),
                None if reason is None else _evidence(reason, "missing reason"),
            )
        )
    return DepthAreaTable(
        _evidence(obj["zone"], "zone"), _evidence(obj["policy_evidence"], "table policy"), tuple(nodes)
    )


class AreaInterpolation(StrEnum):
    EXACT = "exact"
    LOG_AREA = "log-area"


@dataclass(frozen=True, slots=True)
class RegistryCalculation:
    preliminary: PreliminaryResult
    area_km2: float
    zone: str
    table_reference: ResourceReference
    eligibility_evidence: str
    grid_means: tuple[NativePointMean, ...] = ()


def calculate_with_manual_factors(
    registries: RegistrySet,
    zone: str,
    area_km2: float,
    duration_s: int,
    factors: CatchmentFactors,
    *,
    eligibility_evidence: str,
    interpolation: AreaInterpolation = AreaInterpolation.EXACT,
) -> RegistryCalculation:
    """Read seasonal depths from a selected pack and apply explicit factors.

    The evidence reference is a caller attestation, not automatic geographic
    verification. This diagnostic route is not enabled in assessment dispatch.
    The ordinary-area bound excludes special requests.
    """
    return LoadedDepthArea(registries, zone).calculate(
        area_km2,
        duration_s,
        factors,
        eligibility_evidence=eligibility_evidence,
        interpolation=interpolation,
    )


@dataclass(frozen=True, slots=True, init=False)
class LoadedDepthArea:
    """Bind the seasonal table and its source identity in one verified registry read."""

    table: DepthAreaTable
    reference: ResourceReference

    def __init__(self, registries: RegistrySet, zone: str) -> None:
        if zone not in ("coastal", "inland"):
            raise ValueError("unknown GSAM zone")
        identifier = f"gsam.depth-area.{zone}"
        registry = registries.resolve(identifier)
        if registry.metadata(identifier)["units"] != "mm":
            raise ValueError("unexpected GSAM depth-area units")
        table = registry.json_lookup(identifier, TABLE_SCHEMA, decode_depth_area)
        if table.zone != zone:
            raise ValueError("GSAM resource zone mismatch")
        object.__setattr__(self, "table", table)
        object.__setattr__(self, "reference", registry.reference(identifier))

    def calculate(
        self,
        area_km2: float,
        duration_s: int,
        factors: CatchmentFactors,
        *,
        eligibility_evidence: str,
        interpolation: AreaInterpolation,
    ) -> RegistryCalculation:
        """Calculate one duration using the same verified seasonal table."""
        table = self.table
        _evidence(eligibility_evidence, "eligibility")
        area = _positive(area_km2, "area")
        if not 1 <= area <= 40_000:
            raise ValueError("outside GSAM ordinary area bound")
        if interpolation is AreaInterpolation.LOG_AREA:
            summer, summer_source = table.log_area_depth("summer", duration_s, area)
            autumn, autumn_source = table.log_area_depth("autumn", duration_s, area)
        elif interpolation is AreaInterpolation.EXACT:
            summer_node = table.exact_node("summer", duration_s, area)
            autumn_node = table.exact_node("autumn", duration_s, area)
            if summer_node.depth_mm is None or autumn_node.depth_mm is None:
                raise ValueError("both seasonal source depths are required")
            summer, summer_source = summer_node.depth_mm, summer_node.source_locator
            autumn, autumn_source = autumn_node.depth_mm, autumn_node.source_locator
        else:
            raise ValueError("select an explicit GSAM interpolation policy")
        result = calculate_preliminary(
            duration_s,
            summer,
            autumn,
            factors,
            raw_depth_evidence=f"{table.policy_evidence}; {summer_source}; {autumn_source}",
        )
        return RegistryCalculation(result, area, table.zone, self.reference, eligibility_evidence)


def sample_native_factors(
    registries: RegistrySet, *, wkt: str, crs: str
) -> tuple[CatchmentFactors, tuple[NativePointMean, ...]]:
    """Sample the three duration-independent factors using the same native polygon."""

    grouped: dict[Registry, list[str]] = {}
    for identifier, units in ((ANNUAL_EPW_ID, "mm"), (AUTUMN_EPW_ID, "mm"), (TAF_ID, "dimensionless")):
        registry = registries.resolve(identifier)
        item = registry.metadata(identifier)
        if item["units"] != units or item.get("crs") != NATIVE_GRID_CRS:
            raise ValueError(f"unexpected units or CRS for {identifier}")
        grouped.setdefault(registry, []).append(identifier)
    receipts: dict[str, NativePointMean] = {}
    for registry, identifiers in grouped.items():
        receipts.update(native_point_means(registry, tuple(identifiers), GRID_SCHEMA, wkt=wkt, crs=crs))
    if any(receipt.dtype != "float64" or receipt.crs != NATIVE_GRID_CRS for receipt in receipts.values()):
        raise ValueError("GSAM requires source-precision Float64 in adopted EPSG:4283")
    summer, autumn, taf = receipts[ANNUAL_EPW_ID], receipts[AUTUMN_EPW_ID], receipts[TAF_ID]
    if len({item.geometry_wkb_sha256 for item in (summer, autumn, taf)}) != 1:
        raise ValueError("GSAM factors must use the same catchment geometry")
    factors = CatchmentFactors(
        summer.mean,
        autumn.mean,
        taf.mean,
        summer.resource.resource_id,
        autumn.resource.resource_id,
        taf.resource.resource_id,
    )
    return factors, (summer, autumn, taf)


def calculate_with_native_factors(
    registries: RegistrySet,
    zone: str,
    duration_s: int,
    *,
    wkt: str,
    crs: str,
    eligibility_evidence: str,
    interpolation: AreaInterpolation = AreaInterpolation.EXACT,
) -> RegistryCalculation:
    """Candidate native-factor route, requiring admitted GSAM-specific fields.

    Physical area is resolved from the submitted polygon using the existing GIS
    contract. The caller supplies eligibility evidence. Each source grid is
    sampled at its own native centres;
    no common grid registration is assumed. The TAF must already be modified
    for PMP. The selected interpolation policy applies to the table only.
    """
    from pmp_toolkit.gis.catchments import resolve_catchment

    _evidence(eligibility_evidence, "eligibility")
    area_km2 = resolve_catchment(GeometryCatchment(wkt, crs)).area_km2

    factors, grid_means = sample_native_factors(registries, wkt=wkt, crs=crs)
    result = calculate_with_manual_factors(
        registries,
        zone,
        area_km2,
        duration_s,
        factors,
        eligibility_evidence=eligibility_evidence,
        interpolation=interpolation,
    )
    return replace(result, grid_means=grid_means)
