"""GSAM worksheet arithmetic; not a geographic or final-envelope assessment."""

from dataclasses import dataclass, replace
from enum import StrEnum
from math import floor, isfinite, log1p
from typing import cast

from pmp_toolkit.core.models import DepthEstimate, GeometryCatchment, RawDepth, ResourceReference
from pmp_toolkit.data.raster import NativePointMean, native_factor_means
from pmp_toolkit.data.registry import RegistrySet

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
    """Modify an unmodified GSAM point enhancement for PMP.

    Parameters
    ----------
    enhancement : float
        Positive finite dimensionless point enhancement.

    Returns
    -------
    float
        Modified dimensionless factor in [1, 2].

    Notes
    -----
    Apply this nonlinear transform to each point before spatial averaging.
    See BoM HRS4, Table 4 and Figure 17.

    Examples
    --------
    >>> modified_topographic_factor(2.0)
    1.75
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
        """Calculate the summer moisture adjustment factor.

        Returns
        -------
        float
            Dimensionless ratio of summer EPW to the standard 80.8 mm.
        """
        return self.summer_epw_mm / SUMMER_STANDARD_EPW_MM

    @property
    def autumn_maf(self) -> float:
        """Calculate the autumn moisture adjustment factor.

        Returns
        -------
        float
            Dimensionless ratio of autumn EPW to the standard 71.0 mm.
        """
        return self.autumn_epw_mm / AUTUMN_STANDARD_EPW_MM


@dataclass(frozen=True, slots=True)
class PreliminaryResult:
    """Record unenveloped GSAM worksheet depths before engineering adoption.

    Attributes
    ----------
    factors : CatchmentFactors
        Seasonal equivalent precipitable water (EPW), modified topographic adjustment factor and evidence.
    raw_depth_evidence : str
        Locator for the source chart readings or replay fixture.
    summer_adjusted_mm : float
        Summer component after applying the summer moisture and topographic factors, in millimetres.
    autumn_adjusted_mm : float
        Autumn component after applying the autumn moisture and topographic factors, in millimetres.
    depth : DepthEstimate
        Raw components, the larger seasonal adjusted depth and its preliminary value rounded to 10 mm.
    """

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
    """Calculate the two-season GSAM worksheet preliminary depth.

    Parameters
    ----------
    duration_s : int
        Native duration of 24, 36, 48, 72 or 96 hours, in seconds.
    summer_raw_mm : float
        Positive unadjusted summer depth in millimetres.
    autumn_raw_mm : float
        Positive unadjusted autumn depth in millimetres.
    factors : CatchmentFactors
        Evidenced catchment adjustment factors.
    raw_depth_evidence : str
        Locator for the seasonal raw depth readings.

    Returns
    -------
    PreliminaryResult
        Seasonal adjusted depths and their maximum rounded to the nearest 10 mm.

    Notes
    -----
    The caller must establish the applicable zone, area and duration
    under the BoM October 2006 GSAM guidebook.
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
    """Retain a seasonal source cell with duration in seconds, area in km² and optional depth in mm."""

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
    """Store the case zone, table policy evidence and unique seasonal source nodes."""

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
        """Retrieve the available source cell at the given season, duration in seconds and area in km².

        Parameters
        ----------
        season : str
            Source season, one of summer, autumn, winter or spring.
        duration_s : int
            Positive source duration in seconds.
        area_km2 : float
            Exact source area in square kilometres.

        Returns
        -------
        DepthNode
            Recorded depth in millimetres and source evidence.

        Raises
        ------
        MissingSeasonalDepth
            If the source cell is absent or has no recorded depth.
        """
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
        """Interpolate a GSAM depth linearly against log area.

        Parameters
        ----------
        season : str
            Source season.
        duration_s : int
            Requested duration in seconds.
        area_km2 : float
            Catchment area in square kilometres.

        Returns
        -------
        tuple of (float, str)
            Depth in millimetres and source evidence.

        Notes
        -----
        Use adjacent available source cells at a single native duration.
        Unavailable cells or extrapolation raise MissingSeasonalDepth.
        """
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
    """Decode a prepared GSAM seasonal depth-area payload.

    Parameters
    ----------
    value : object
        Parsed JSON-compatible resource payload.

    Returns
    -------
    DepthAreaTable
        Validated source cells, including explicitly unavailable cells.
    """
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
    """Select exact source nodes or interpolation in log area."""

    EXACT = "exact"
    LOG_AREA = "log-area"


@dataclass(frozen=True, slots=True)
class RegistryCalculation:
    """Retain the preliminary result, selected table identity and native sampling evidence."""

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
    """Calculate a GSAM preliminary depth with explicit factors.

    Parameters
    ----------
    registries : RegistrySet
        Selected offline resource registries.
    zone : str
        Independently resolved coastal or inland zone.
    area_km2 : float
        Catchment area in square kilometres.
    duration_s : int
        Requested duration in seconds.
    factors : CatchmentFactors
        Evidenced catchment adjustment factors.
    eligibility_evidence : str
        Locator for independently established case eligibility.
    interpolation : AreaInterpolation, default: AreaInterpolation.EXACT
        Policy for exact nodes or admitted log-area interpolation.

    Returns
    -------
    RegistryCalculation
        Two-season worksheet calculation and source table identity.

    Notes
    -----
    The ordinary-area outer bound is 1–40,000 km². Case eligibility is
    independent of the calculation.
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
    """Bind the seasonal table and its source identity in one verified registry read.

    Parameters
    ----------
    registries : RegistrySet
        Installed profiles from which to resolve the depth-area table.
    zone : str
        Either coastal or inland. The table must match the requested zone.
    """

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
        """Calculate a GSAM preliminary depth from the loaded table.

        Parameters
        ----------
        area_km2 : float
            Catchment area in square kilometres.
        duration_s : int
            Requested duration in seconds.
        factors : CatchmentFactors
            Evidenced catchment adjustment factors.
        eligibility_evidence : str
            Locator for independently established case eligibility.
        interpolation : AreaInterpolation, default: AreaInterpolation.EXACT
            Policy for exact nodes or admitted log-area interpolation.

        Returns
        -------
        RegistryCalculation
            Seasonal preliminary result with its selected source table identity.
        """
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
    """Sample duration-independent GSAM factors on their native grids.

    Parameters
    ----------
    registries : RegistrySet
        Selected offline resource registries.
    wkt : str
        Polygon or multipolygon in the native factor grid CRS (EPSG:4283).
    crs : str
        CRS identifier for the supplied geometry.

    Returns
    -------
    tuple
        Catchment factors and native sampling receipts.

    Notes
    -----
    Compute complete enclosed-centre means independently on the annual EPW,
    autumn EPW and modified TAF grids.
    """
    receipts = native_factor_means(
        registries,
        {ANNUAL_EPW_ID: "mm", AUTUMN_EPW_ID: "mm", TAF_ID: "dimensionless"},
        GRID_SCHEMA,
        wkt=wkt,
        crs=crs,
        required_crs=NATIVE_GRID_CRS,
    )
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
    """Calculate a GSAM preliminary depth with native factor grid means.

    Parameters
    ----------
    registries : RegistrySet
        Selected offline resource registries.
    zone : str
        Independently resolved coastal or inland zone.
    duration_s : int
        Requested duration in seconds.
    wkt : str
        Polygon or multipolygon in the native factor grid CRS (EPSG:4283).
    crs : str
        CRS identifier for the supplied geometry.
    eligibility_evidence : str
        Locator for independently established case eligibility.
    interpolation : AreaInterpolation, default: AreaInterpolation.EXACT
        Policy for exact nodes or admitted log-area interpolation.

    Returns
    -------
    RegistryCalculation
        Seasonal worksheet depths with verified table and sampling provenance.

    Notes
    -----
    Resolve physical area from the polygon. Each source grid is sampled
    independently and its TAF source must already be modified for PMP.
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
