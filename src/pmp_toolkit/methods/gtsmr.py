"""GTSMR preliminary depths, distinct from the final duration envelope."""

from bisect import bisect_left
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite, log10
from typing import cast

from pmp_toolkit.core.models import DepthEstimate, RawDepth, ResourceReference, SeasonKind
from pmp_toolkit.core.validation import require_instance as _instance
from pmp_toolkit.core.validation import require_items as _items
from pmp_toolkit.data.raster import NativePointMean, native_factor_means
from pmp_toolkit.data.registry import RegistrySet

TABLE_SCHEMA = "gtsmr.depth-area-v1"
GRID_SCHEMA = "bom.native-grid-v1"
ANNUAL_EPW_ID = "bom.epw.annual"
WINTER_EPW_ID = "bom.gtsmr.epw.winter"
DAF_ID = "bom.gtsmr.daf"
TAF_ID = "bom.gtsmr.taf"
_STANDARD_DURATIONS = (86400, 129600, 172800, 259200, 345600)


class TableKind(StrEnum):
    """Identify the coastal annual, inland annual or southwest WA winter source table."""

    COASTAL_ANNUAL = "coastal-annual"
    INLAND_ANNUAL = "inland-annual"
    SWWA_WINTER = "swwa-winter"


class AreaInterpolation(StrEnum):
    """Declare the admitted interpolation policy for the area axis."""

    EXACT_ONLY = "exact-only"
    LINEAR_AREA = "linear-area"
    LOG_AREA = "log-area"


def standard_durations(kind: TableKind) -> tuple[int, ...]:
    """Return the native source durations in seconds for a table kind.

    Parameters
    ----------
    kind : TableKind
        Resolved regional and seasonal depth-area table.

    Returns
    -------
    tuple of int
        Native durations in seconds. Only the coastal annual table includes 120 hours.

    Examples
    --------
    >>> [seconds // 3600 for seconds in standard_durations(TableKind.COASTAL_ANNUAL)]
    [24, 36, 48, 72, 96, 120]
    """
    _instance(kind, TableKind, "GTSMR table")
    if kind is TableKind.COASTAL_ANNUAL:
        return (*_STANDARD_DURATIONS, 432000)
    return _STANDARD_DURATIONS


def table_for_case(zone: str, season: SeasonKind) -> TableKind:
    """Select a source table for a resolved zone and season, using the source summer table for coastal annual.

    Parameters
    ----------
    zone : str
        Resolved zone, one of coastal, inland or swwa.
    season : SeasonKind
        Requested seasonal case.

    Returns
    -------
    TableKind
        Source table for the supported pairing.

    Raises
    ------
    ValueError
        If the combination is unsupported, including coastal winter.
    """
    _instance(season, SeasonKind, "season")
    if zone == "coastal" and season in (SeasonKind.ANNUAL, SeasonKind.SUMMER):
        return TableKind.COASTAL_ANNUAL
    if zone == "inland" and season is SeasonKind.ANNUAL:
        return TableKind.INLAND_ANNUAL
    if zone == "swwa" and season is SeasonKind.WINTER:
        return TableKind.SWWA_WINTER
    raise ValueError("Unsupported GTSMR zone/season; coastal winter requires special BoM data")


def resource_id(kind: TableKind) -> str:
    """Return the prepared resource identifier for a source table kind.

    Parameters
    ----------
    kind : TableKind
        Regional and seasonal table selection.

    Returns
    -------
    str
        Identifier used to look up the prepared depth-area table.
    """
    standard_durations(kind)
    return f"gtsmr.depth-area.{kind.value}"


def _positive(value: object, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a positive finite number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} must be a positive finite number") from exc
    if not isfinite(result) or result < 0 or (result == 0 and not allow_zero):
        raise ValueError(f"{name} must be a positive finite number")
    return result


def _area(value: object) -> float:
    area = _positive(value, "area_km2")
    if not 1 <= area <= 150_000:
        raise ValueError("GTSMR area must be between 1 and 150000 km2")
    return area


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonblank text")
    return value


def _object(value: object, fields: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Expected a GTSMR JSON object")
    result = cast(dict[str, object], value)
    if set(result) != fields:
        raise ValueError(f"Expected exactly these GTSMR fields: {sorted(fields)}")
    return result


def _array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("Expected a GTSMR JSON array")
    return cast(list[object], value)


@dataclass(frozen=True, slots=True)
class AreaSample:
    """Store one source area in km² and depth in mm, including explicit missing values."""

    area_km2: float
    depth_mm: float | None
    missing_reason: str | None = None

    def __post_init__(self) -> None:
        _area(self.area_km2)
        if self.depth_mm is None:
            _text(self.missing_reason, "missing_reason")
        else:
            _positive(self.depth_mm, "depth_mm")
            if self.missing_reason is not None:
                raise ValueError("Available samples cannot have a missing reason")


@dataclass(frozen=True, slots=True)
class DepthAreaCurve:
    """Store the ordered area samples for one duration in seconds."""

    duration_s: int
    samples: tuple[AreaSample, ...]

    def __post_init__(self) -> None:
        if type(self.duration_s) is not int or self.duration_s not in (*_STANDARD_DURATIONS, 432000):
            raise ValueError("Unsupported GTSMR raw duration")
        _items(self.samples, AreaSample, "samples")
        if len(self.samples) < 2:
            raise ValueError("A curve needs at least two ordered samples")
        if any(a.area_km2 >= b.area_km2 for a, b in zip(self.samples, self.samples[1:])):
            raise ValueError("Area axis must be strictly increasing")
        if not any(sample.depth_mm is not None for sample in self.samples):
            raise ValueError("Curve has no available samples")


@dataclass(frozen=True, slots=True)
class DepthAreaTable:
    """Store the native duration curves and admitted area interpolation policy."""

    kind: TableKind
    interpolation: AreaInterpolation
    policy_evidence: str
    curves: tuple[DepthAreaCurve, ...]

    def __post_init__(self) -> None:
        _instance(self.interpolation, AreaInterpolation, "interpolation")
        _text(self.policy_evidence, "policy_evidence")
        _items(self.curves, DepthAreaCurve, "curves")
        if tuple(curve.duration_s for curve in self.curves) != standard_durations(self.kind):
            raise ValueError("Table must contain all and only its standard durations in ascending order")


def decode_depth_area(value: object) -> DepthAreaTable:
    """Decode a prepared GTSMR depth-area table.

    Parameters
    ----------
    value : object
        Parsed JSON-compatible resource payload.

    Returns
    -------
    DepthAreaTable
        Validated native durations, area samples and interpolation policy.
    """
    obj = _object(value, {"table_kind", "interpolation", "policy_evidence", "curves"})
    kind = TableKind(_text(obj["table_kind"], "table_kind"))
    interpolation = AreaInterpolation(_text(obj["interpolation"], "interpolation"))
    curves: list[DepthAreaCurve] = []
    for item in _array(obj["curves"]):
        row = _object(item, {"duration_s", "samples"})
        duration = row["duration_s"]
        if type(duration) is not int:
            raise ValueError("duration_s must be an integer")
        samples: list[AreaSample] = []
        for raw in _array(row["samples"]):
            sample = _object(raw, {"area_km2", "depth_mm", "missing_reason"})
            area = _area(sample["area_km2"])
            depth = sample["depth_mm"]
            reason = sample["missing_reason"]
            samples.append(
                AreaSample(
                    area,
                    None if depth is None else _positive(depth, "depth_mm"),
                    None if reason is None else _text(reason, "missing_reason"),
                )
            )
        curves.append(DepthAreaCurve(duration, tuple(samples)))
    return DepthAreaTable(kind, interpolation, _text(obj["policy_evidence"], "policy_evidence"), tuple(curves))


@dataclass(frozen=True, slots=True)
class RawLookup:
    """Retain the raw depth in millimetres and its exact node or interpolation bracket."""

    duration_s: int
    lower: AreaSample
    upper: AreaSample
    depth_mm: float
    interpolation: AreaInterpolation

    @property
    def increasing_bracket(self) -> bool:
        """Report whether the source depth increases across the bracket.

        Returns
        -------
        bool
            True when both source depths are present and the upper-area depth exceeds the lower-area depth.
        """
        return (
            self.lower.depth_mm is not None
            and self.upper.depth_mm is not None
            and self.lower.depth_mm < self.upper.depth_mm
        )


def lookup_raw(table: DepthAreaTable, area_km2: float, duration_s: int) -> RawLookup:
    """Retrieve a raw GTSMR depth at a native duration.

    Parameters
    ----------
    table : DepthAreaTable
        Prepared source table.
    area_km2 : float
        Catchment area in square kilometres.
    duration_s : int
        Requested duration in seconds.

    Returns
    -------
    RawLookup
        Raw depth in mm and exact source sample or interpolation bracket.

    Notes
    -----
    The outer area range is 1–150,000 km². The selected curve can impose
    a narrower range. Missing nodes, missing brackets and extrapolation
    raise ValueError.
    """
    area = _area(area_km2)
    if type(duration_s) is not int or duration_s not in standard_durations(table.kind):
        raise ValueError("Unsupported raw duration; the 12-hour estimate belongs to the final envelope")
    curve = next(curve for curve in table.curves if curve.duration_s == duration_s)
    axis = tuple(sample.area_km2 for sample in curve.samples)
    index = bisect_left(axis, area)
    if index < len(axis) and axis[index] == area:
        node = curve.samples[index]
        if node.depth_mm is None:
            raise ValueError("Requested area has an unavailable source sample")
        return RawLookup(duration_s, node, node, node.depth_mm, AreaInterpolation.EXACT_ONLY)
    if index == 0 or index == len(axis):
        raise ValueError("Area outside the available source axis; extrapolation is not allowed")
    if table.interpolation is AreaInterpolation.EXACT_ONLY:
        raise ValueError("No admitted area interpolation for this table")
    lower, upper = curve.samples[index - 1], curve.samples[index]
    if lower.depth_mm is None or upper.depth_mm is None:
        raise ValueError("Area bracket contains an unavailable source sample")
    if table.interpolation is AreaInterpolation.LINEAR_AREA:
        fraction = (area - lower.area_km2) / (upper.area_km2 - lower.area_km2)
    else:
        lo, hi = log10(lower.area_km2), log10(upper.area_km2)
        if hi == lo:
            raise ValueError("Area bracket cannot be resolved on the log axis")
        fraction = (log10(area) - lo) / (hi - lo)
    depth = lower.depth_mm + fraction * (upper.depth_mm - lower.depth_mm)
    return RawLookup(duration_s, lower, upper, _positive(depth, "interpolated depth"), table.interpolation)


@dataclass(frozen=True, slots=True)
class CatchmentFactors:
    """Store evidenced EPW in mm and dimensionless decay and topographic factors."""

    epw_mm: float
    epw_season: SeasonKind
    daf: float
    taf: float
    epw_evidence: str
    daf_evidence: str
    taf_evidence: str
    manual_reason: str | None

    def __post_init__(self) -> None:
        _positive(self.epw_mm, "EPW")
        _instance(self.epw_season, SeasonKind, "EPW season")
        if self.epw_season not in (SeasonKind.ANNUAL, SeasonKind.WINTER):
            raise ValueError("EPW must identify the annual or winter grid")
        if not 0.4 <= self.maf <= 1.1:
            raise ValueError("MAF outside the guidebook worksheet range [0.4, 1.1]")
        if not 0.7 <= _positive(self.daf, "DAF") <= 1:
            raise ValueError("DAF outside the guidebook worksheet range [0.7, 1]")
        if not 1 <= _positive(self.taf, "TAF") <= 2:
            raise ValueError("TAF must be in [1, 2]")
        for evidence in (self.epw_evidence, self.daf_evidence, self.taf_evidence):
            _text(evidence, "factor evidence")
        if self.manual_reason is not None:
            _text(self.manual_reason, "manual_reason")

    @property
    def standard_epw_mm(self) -> float:
        """Select the reference equivalent precipitable water (EPW).

        Returns
        -------
        float
            Standard EPW in millimetres. The annual value is 120.0 and the winter value is 82.30.
        """
        return 82.30 if self.epw_season is SeasonKind.WINTER else 120.0

    @property
    def maf(self) -> float:
        """Calculate the moisture adjustment factor.

        Returns
        -------
        float
            Dimensionless ratio of catchment EPW to the standard EPW for the selected season.
        """
        return self.epw_mm / self.standard_epw_mm


def round_preliminary(depth_mm: float) -> float:
    """Round a nonnegative depth to the nearest 10 mm.

    Parameters
    ----------
    depth_mm : float
        Finite adjusted depth in millimetres.

    Returns
    -------
    float
        Rounded depth in millimetres, with exact midpoint ties rounded upward.

    Examples
    --------
    >>> round_preliminary(125.0)
    130.0
    """
    depth = _positive(depth_mm, "adjusted depth", allow_zero=True)
    quotient, remainder = divmod(depth, 10.0)
    rounded = (quotient + (1 if remainder >= 5.0 else 0)) * 10.0
    if not isfinite(rounded):
        raise ValueError("Rounded depth is not finite")
    return rounded


@dataclass(frozen=True, slots=True)
class PreliminaryResult:
    """Retain raw lookups, preliminary estimates and durations with increasing source segments."""

    table_kind: TableKind
    area_km2: float
    factors: CatchmentFactors
    policy_evidence: str
    lookups: tuple[RawLookup, ...]
    depths: tuple[DepthEstimate, ...]
    increasing_source_durations_s: tuple[int, ...]


def calculate_preliminary(
    table: DepthAreaTable,
    area_km2: float,
    factors: CatchmentFactors,
    *,
    durations_s: tuple[int, ...] | None = None,
) -> PreliminaryResult:
    """Calculate GTSMR preliminary depths at native durations.

    Parameters
    ----------
    table : DepthAreaTable
        Depth-area curves for the resolved case.
    area_km2 : float
        Catchment area in square kilometres.
    factors : CatchmentFactors
        Evidenced catchment adjustment factors.
    durations_s : tuple of int or None, optional
        Unique native durations in seconds. None selects every duration in the table.

    Returns
    -------
    PreliminaryResult
        Raw, adjusted and rounded depths in mm with source bracket diagnostics.

    Notes
    -----
    The caller establishes case applicability and data admission separately.
    Apply MAF, DAF and TAF once to each raw depth. The moisture factor
    season must match the table. See the BoM September 2005 GTSMR
    guidebook, §§2.1–2.4 and Appendix C.
    """
    area = _area(area_km2)
    expected_season = SeasonKind.WINTER if table.kind is TableKind.SWWA_WINTER else SeasonKind.ANNUAL
    if factors.epw_season is not expected_season:
        raise ValueError("EPW season does not match the raw depth table")
    native = standard_durations(table.kind)
    requested = native if durations_s is None else durations_s
    _items(requested, int, "durations_s")
    if not requested:
        raise ValueError("Expected nonempty unique duration tuple")
    if any(type(duration) is not int or duration not in native for duration in requested):
        raise ValueError("Unsupported GTSMR preliminary duration")
    if len(set(requested)) != len(requested):
        raise ValueError("Expected nonempty unique duration tuple")
    lookups = tuple(lookup_raw(table, area, duration) for duration in requested)
    depths: list[DepthEstimate] = []
    for lookup in lookups:
        adjusted = _positive(
            lookup.depth_mm * factors.maf * factors.daf * factors.taf,
            "adjusted depth",
        )
        depths.append(
            DepthEstimate(
                lookup.duration_s,
                raw_depths=(RawDepth("gtsmr", lookup.depth_mm),),
                adjusted_mm=adjusted,
                preliminary_rounded_mm=round_preliminary(adjusted),
            )
        )
    increasing = tuple(
        curve.duration_s
        for curve in table.curves
        if curve.duration_s in requested
        and any(
            left.depth_mm is not None and right.depth_mm is not None and left.depth_mm < right.depth_mm
            for left, right in zip(curve.samples, curve.samples[1:])
        )
    )
    return PreliminaryResult(table.kind, area, factors, table.policy_evidence, lookups, tuple(depths), increasing)


@dataclass(frozen=True, slots=True)
class RegistryCalculation:
    """Associate a preliminary result with its table reference and any native grid means."""

    preliminary: PreliminaryResult
    table_reference: ResourceReference
    grid_means: tuple[NativePointMean, ...]


def load_table(registries: RegistrySet, kind: TableKind) -> tuple[DepthAreaTable, ResourceReference]:
    """Load the verified table for a resolved GTSMR case.

    Parameters
    ----------
    registries : RegistrySet
        Selected offline resource registries.
    kind : TableKind
        Resolved source table kind.

    Returns
    -------
    tuple of (DepthAreaTable, ResourceReference)
        Decoded table and its verified resource reference.
    """
    identifier = resource_id(kind)
    registry = registries.resolve(identifier)
    if registry.metadata(identifier)["units"] != "mm":
        raise ValueError(f"Unexpected units for {identifier}")
    table = registry.json_lookup(identifier, TABLE_SCHEMA, decode_depth_area)
    if table.kind is not kind:
        raise ValueError("Resource payload table kind does not match the selected resource")
    return table, registry.reference(identifier)


def calculate_with_manual_factors(
    registries: RegistrySet,
    kind: TableKind,
    area_km2: float,
    factors: CatchmentFactors,
    *,
    durations_s: tuple[int, ...] | None = None,
) -> RegistryCalculation:
    """Calculate GTSMR preliminary depths with explicit factors.

    Parameters
    ----------
    registries : RegistrySet
        Selected offline resource registries.
    kind : TableKind
        Resolved source table kind.
    area_km2 : float
        Catchment area in square kilometres.
    factors : CatchmentFactors
        Evidenced catchment adjustment factors.
    durations_s : tuple of int or None, optional
        Unique native durations in seconds. None selects every duration in the table.

    Returns
    -------
    RegistryCalculation
        Preliminary depths and selected source table identity.

    Notes
    -----
    The factors must include a nonblank reason for manual use.
    """
    if factors.manual_reason is None:
        raise ValueError("Manual factors require an explicit reason and evidence")
    table, reference = load_table(registries, kind)
    return RegistryCalculation(calculate_preliminary(table, area_km2, factors, durations_s=durations_s), reference, ())


def calculate_from_registry(
    registries: RegistrySet,
    kind: TableKind,
    area_km2: float,
    *,
    wkt: str,
    crs: str,
    durations_s: tuple[int, ...] | None = None,
) -> RegistryCalculation:
    """Calculate GTSMR preliminary depths with native factor grid means.

    Parameters
    ----------
    registries : RegistrySet
        Selected offline resource registries.
    kind : TableKind
        Resolved source table kind.
    area_km2 : float
        Catchment area in square kilometres.
    wkt : str
        Polygon or multipolygon in the native factor grid CRS (EPSG:4283).
    crs : str
        CRS identifier for the supplied geometry.
    durations_s : tuple of int or None, optional
        Unique native durations in seconds. None selects every duration in the table.

    Returns
    -------
    RegistryCalculation
        Preliminary depths, selected table reference and native sampling receipts.

    Notes
    -----
    The caller resolves applicability and the area. Complete Float64 EPW,
    DAF and TAF grids must share the same native geometry and centre selection.
    """
    table, reference = load_table(registries, kind)
    area = _area(area_km2)
    winter = kind is TableKind.SWWA_WINTER
    epw_id = WINTER_EPW_ID if winter else ANNUAL_EPW_ID
    receipts = native_factor_means(
        registries,
        {epw_id: "mm", DAF_ID: "dimensionless", TAF_ID: "dimensionless"},
        GRID_SCHEMA,
        wkt=wkt,
        crs=crs,
    )
    if any(receipt.dtype != "float64" for receipt in receipts.values()):
        raise ValueError("GTSMR requires the source-precision Float64 native grid")
    epw, daf, taf = receipts[epw_id], receipts[DAF_ID], receipts[TAF_ID]
    for factor in (daf, taf):
        if (
            factor.crs != epw.crs
            or factor.affine != epw.affine
            or factor.raster_shape != epw.raster_shape
            or factor.centre_count != epw.centre_count
            or factor.geometry_wkb_sha256 != epw.geometry_wkb_sha256
        ):
            raise ValueError("GTSMR factor grids do not share identical native geometry and centre selection")
    factors = CatchmentFactors(
        epw.mean,
        SeasonKind.WINTER if winter else SeasonKind.ANNUAL,
        daf.mean,
        taf.mean,
        epw.resource.resource_id,
        daf.resource.resource_id,
        taf.resource.resource_id,
        None,
    )
    preliminary = calculate_preliminary(table, area, factors, durations_s=durations_s)
    return RegistryCalculation(preliminary, reference, (epw, daf, taf))
