"""GTSMR section 3 native TAF distribution and separate physical-volume accounting."""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import fsum, isclose, isfinite, isnan
from typing import TYPE_CHECKING

from pmp_toolkit.core.validation import require_text as _text
from pmp_toolkit.data.raster import NativePointMean, native_polygon_means
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.methods import gsam
from pmp_toolkit.methods.gtsmr import GRID_SCHEMA, TAF_ID
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth

if TYPE_CHECKING:
    from pmp_toolkit.gis.catchments import ResolvedCatchment

# Floating-point area and volume closure, not a geometric gap tolerance.
_CLOSURE_RTOL = 1e-12


def _number(value: object, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} exceeds binary64 range") from exc
    if not isfinite(result) or result < 0 or (result == 0 and not allow_zero):
        raise ValueError(f"{name} must be finite and {'nonnegative' if allow_zero else 'positive'}")
    return result


def _require_inputs(selected_depth: object, subareas: object) -> None:
    if not isinstance(selected_depth, SelectedGrossDepth):
        raise ValueError("Expected a SelectedGrossDepth")
    if not isinstance(subareas, tuple) or not all(isinstance(item, TAFSubarea) for item in subareas):
        raise ValueError("Expected a tuple of TAFSubarea records")


def _taf(value: object) -> float:
    result = _number(value, "TAF mean")
    if not 1 <= result <= 2:
        raise ValueError("TAF mean must be in [1, 2]")
    return result


def _sum(values: tuple[float, ...], name: str) -> float:
    try:
        result = fsum(values)
    except OverflowError as exc:
        raise ValueError(f"{name} exceeds binary64 range") from exc
    return _number(result, name, allow_zero=True)


def _scale(value: float, factor: float, name: str) -> float:
    result = _number(value * factor, name, allow_zero=True)
    if value > 0 and factor > 0 and result == 0:
        raise ValueError(f"{name} underflows binary64 range")
    return result


def _volume(area_km2: float, depth_mm: float) -> float:
    return _scale(_scale(depth_mm, area_km2, "rainfall volume"), 1000.0, "rainfall volume")


@dataclass(frozen=True, slots=True)
class SelectedGrossDepth:
    """Explicit upstream depth, already scaled if a climate scenario was selected."""

    duration_s: int
    gross_depth_mm: float
    depth_reference: str
    scenario_reference: str | None = None

    def __post_init__(self) -> None:
        if type(self.duration_s) is not int or self.duration_s <= 0:
            raise ValueError("duration_s must be a positive integer")
        _number(self.gross_depth_mm, "gross depth", allow_zero=True)
        _text(self.depth_reference, "depth reference")
        if self.scenario_reference is not None:
            _text(self.scenario_reference, "scenario reference")


@dataclass(frozen=True, slots=True)
class TAFSubarea:
    """Identify a physical subarea in square kilometres and its native mean TAF."""

    identifier: str
    area_km2: float
    taf_mean: float

    def __post_init__(self) -> None:
        _text(self.identifier, "subarea identifier")
        _number(self.area_km2, "subarea area")
        _taf(self.taf_mean)


@dataclass(frozen=True, slots=True)
class TAFSubareaResult:
    """Method-specific raw TAF values for the selected historical or scenario event."""

    identifier: str
    area_km2: float
    taf_mean: float
    raw_multiplier: float
    raw_depth_mm: float
    raw_volume_m3: float
    normalized_depth_mm: float | None
    normalized_volume_m3: float | None


@dataclass(frozen=True, slots=True)
class GTSMRSpatialResult:
    """Retain raw TAF-distributed depths and any separately normalised candidate.

    Attributes
    ----------
    catchment_area_km2 : float
        Physical catchment area in square kilometres.
    catchment_taf_mean : float
        Catchment mean of the source topographic adjustment factors.
    subareas : tuple of TAFSubareaResult
        Raw and optional normalised depth and volume by subarea.
    raw_volume_imbalance_m3 : float
        Raw distributed volume minus the selected catchment volume in cubic metres.
    normalization_factor : float or None
        Dimensionless factor for the optional volume-conserving candidate.
    """

    selected_depth: SelectedGrossDepth
    catchment_area_km2: float
    catchment_taf_mean: float
    subareas: tuple[TAFSubareaResult, ...]
    target_volume_m3: float
    raw_volume_m3: float
    raw_volume_imbalance_m3: float
    normalization_reference: str | None
    normalization_factor: float | None
    normalized_volume_m3: float | None


def distribute_taf(
    selected_depth: SelectedGrossDepth,
    catchment_area_km2: float,
    catchment_taf_mean: float,
    subareas: tuple[TAFSubarea, ...],
    *,
    normalization_reference: str | None = None,
) -> GTSMRSpatialResult:
    """Distribute the selected gross depth using subarea-to-catchment TAF ratios.

    Parameters
    ----------
    selected_depth : SelectedGrossDepth
        Independently selected catchment gross depth in millimetres.
    catchment_area_km2 : float
        Positive physical area in square kilometres.
    catchment_taf_mean : float
        Positive dimensionless catchment topographic adjustment factor mean.
    subareas : tuple of TAFSubarea
        Nonempty physical partition with unique identifiers, areas in square
        kilometres and positive TAF means from a compatible source.
    normalization_reference : str or None, optional
        Nonblank policy reference to calculate a separate volume-conserving
        candidate.

    Returns
    -------
    GTSMRSpatialResult
        Raw depths in millimetres, volumes in cubic metres and any separately
        normalised candidate.

    Notes
    -----
    Raw depth equals the selected depth multiplied by each subarea TAF mean
    divided by the catchment TAF mean. The optional common multiplier is the
    catchment area divided by the sum of subarea areas weighted by raw ratios.
    Source-native ratios and raw volume imbalance are retained. The caller
    verifies geometry, sampling, method eligibility and any normalisation policy.
    """
    _require_inputs(selected_depth, subareas)
    area = _number(catchment_area_km2, "catchment area")
    mean = _taf(catchment_taf_mean)
    if not subareas or len({item.identifier for item in subareas}) != len(subareas):
        raise ValueError("subarea identifiers must be nonempty and unique")
    if not isclose(_sum(tuple(item.area_km2 for item in subareas), "partition area"), area, rel_tol=_CLOSURE_RTOL):
        raise ValueError("physical subarea areas do not close to catchment area")
    depth = selected_depth.gross_depth_mm
    ratios = tuple(item.taf_mean / mean for item in subareas)
    target = _volume(area, depth)
    factor = None
    if normalization_reference is not None:
        _text(normalization_reference, "normalization reference")
        weighted = _sum(
            tuple(_scale(item.area_km2, ratio, "weighted area") for item, ratio in zip(subareas, ratios, strict=True)),
            "weighted area",
        )
        factor = _number(area / weighted, "normalization factor")
    rows: list[TAFSubareaResult] = []
    for item, ratio in zip(subareas, ratios, strict=True):
        raw = _scale(depth, ratio, "raw depth")
        normalized = None if factor is None else _scale(raw, factor, "normalized depth")
        rows.append(
            TAFSubareaResult(
                item.identifier,
                item.area_km2,
                item.taf_mean,
                ratio,
                raw,
                _volume(item.area_km2, raw),
                normalized,
                None if normalized is None else _volume(item.area_km2, normalized),
            )
        )
    raw_volume = _sum(tuple(row.raw_volume_m3 for row in rows), "raw volume")
    normalized_volume = None
    if factor is not None:
        normalized_volume = _sum(
            tuple(row.normalized_volume_m3 for row in rows if row.normalized_volume_m3 is not None),
            "normalized volume",
        )
        if not isclose(normalized_volume, target, rel_tol=_CLOSURE_RTOL):
            raise ValueError("normalized physical volume does not close")
    return GTSMRSpatialResult(
        selected_depth,
        area,
        mean,
        tuple(rows),
        target,
        raw_volume,
        raw_volume - target,
        normalization_reference,
        factor,
        normalized_volume,
    )


@dataclass(frozen=True, slots=True)
class NativeTAFReceipt:
    """Identify the native TAF sampling evidence for one geometry."""

    geometry: ResolvedCatchment
    native_mean: NativePointMean


@dataclass(frozen=True, slots=True)
class NativeTAFDistribution:
    """Link a TAF distribution to the installed resource and sampling receipts."""

    distribution: GTSMRSpatialResult
    catchment: NativeTAFReceipt
    subareas: tuple[tuple[str, NativeTAFReceipt], ...]
    shared_boundary_centre_excess: int
    eligibility_reference: str | None = None

    @property
    def gross_subareas(self) -> tuple[SubareaGrossDepth, ...]:
        """Shared consumer receipts; selected event depth is already climate-adjusted."""
        factor = self.distribution.normalization_factor
        rows: list[SubareaGrossDepth] = []
        for row, (identifier, receipt) in zip(self.distribution.subareas, self.subareas, strict=True):
            geometry_hash = receipt.geometry.geometry_sha256
            if identifier != row.identifier or geometry_hash is None or row.area_km2 != receipt.geometry.area_km2:
                raise ValueError("Subarea depth and geometry receipts do not agree")
            rows.append(
                SubareaGrossDepth(
                    identifier=identifier,
                    geometry_sha256=geometry_hash,
                    area_km2=row.area_km2,
                    raw_volume_mm_km2=row.raw_depth_mm * row.area_km2,
                    normalisation_factor=1.0 if factor is None else factor,
                    climate_factor=1.0,
                )
            )
        return tuple(rows)


def _same_native_receipt(expected: NativePointMean, actual: NativePointMean) -> bool:
    # NaN is valid as a raster NoData marker, even though all selected values
    # must be finite. Treat matching NaN markers as equal; compare every other
    # field exactly, including masks, coverage, selection and resource identity.
    left, right = expected.nodata, actual.nodata
    same_nodata = left == right or (left is not None and right is not None and isnan(left) and isnan(right))
    return same_nodata and replace(expected, nodata=None) == replace(actual, nodata=None)


# Shapely's WKT parser lacks complete type information.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownVariableType=false
def distribute_from_registry(
    registries: RegistrySet,
    selected_depth: SelectedGrossDepth,
    *,
    catchment_wkt: str,
    subareas: tuple[tuple[str, str], ...],
    crs: str,
    normalization_reference: str | None = None,
    expected_catchment_taf: NativePointMean | None = None,
) -> NativeTAFDistribution:
    """Use exact native-CRS polygon inputs and existing equal-area geometry receipts.

    Parameters
    ----------
    registries : RegistrySet
        Verified profiles supplying the terrain adjustment grid.
    selected_depth : SelectedGrossDepth
        Previously selected catchment gross depth in millimetres and its provenance.
    catchment_wkt : str
        Catchment polygon in the native grid coordinate system.
    subareas : tuple[tuple[str, str], ...]
        Ordered identifier and polygon WKT pairs forming an exact partition.
    crs : str
        Coordinate system shared by the catchment and subareas.
    normalization_reference : str, optional
        Justification for explicit normalisation when required.
    expected_catchment_taf : NativePointMean, optional
        Prior catchment sampling record to check against the native extraction.

    Returns
    -------
    NativeTAFDistribution
        Subarea depths in millimetres with native grid sampling and volume evidence.

    Notes
    -----
    The source partition and transformed partition must both be exact; supply
    common boundary vertices in the source when required by edge segmentization.
    No point fallback, repair, resampling, depth calculation or scenario scaling.
    """
    return _distribute_native_taf(
        registries,
        selected_depth,
        TAF_ID,
        catchment_wkt,
        subareas,
        crs,
        normalization_reference,
        expected_catchment_taf,
    )


def distribute_gsam_from_registry(
    registries: RegistrySet,
    selected_depth: SelectedGrossDepth,
    *,
    catchment_wkt: str,
    subareas: tuple[tuple[str, str], ...],
    crs: str,
    eligibility_reference: str,
    normalization_reference: str | None = None,
    expected_catchment_taf: NativePointMean | None = None,
) -> NativeTAFDistribution:
    """Apply the October 2006 GSAM modified TAF ratios and account for volume.

    Parameters
    ----------
    registries : RegistrySet
        Verified profiles supplying the terrain adjustment grid.
    selected_depth : SelectedGrossDepth
        Previously selected catchment gross depth in millimetres and its provenance.
    catchment_wkt : str
        Catchment polygon in the native grid coordinate system.
    subareas : tuple[tuple[str, str], ...]
        Ordered identifier and polygon WKT pairs forming an exact partition.
    crs : str
        Coordinate system shared by the catchment and subareas.
    eligibility_reference : str
        Record supporting use of the GSAM spatial method for this case.
    normalization_reference : str, optional
        Justification for explicit normalisation when required.
    expected_catchment_taf : NativePointMean, optional
        Prior catchment sampling record to check against the native extraction.

    Returns
    -------
    NativeTAFDistribution
        Subarea depths in millimetres with native grid sampling and volume evidence.
    """
    _text(eligibility_reference, "eligibility reference")
    if selected_depth.duration_s not in (43200, *gsam.WORKSHEET_DURATIONS_S):
        raise ValueError("GSAM spatial distribution requires an eligible GSAM duration")
    if selected_depth.scenario_reference is not None:
        raise ValueError("GSAM spatial replay supports historical depth only")
    if crs != gsam.NATIVE_GRID_CRS:
        raise ValueError("GSAM requires native EPSG:4283 geometry")
    return _distribute_native_taf(
        registries,
        selected_depth,
        gsam.TAF_ID,
        catchment_wkt,
        subareas,
        crs,
        normalization_reference,
        expected_catchment_taf,
        eligibility_reference=eligibility_reference,
    )


def _distribute_native_taf(
    registries: RegistrySet,
    selected_depth: SelectedGrossDepth,
    resource_id: str,
    catchment_wkt: str,
    subareas: tuple[tuple[str, str], ...],
    crs: str,
    normalization_reference: str | None,
    expected_catchment_taf: NativePointMean | None,
    *,
    eligibility_reference: str | None = None,
) -> NativeTAFDistribution:
    try:
        import shapely

        from pmp_toolkit.gis.catchments import (
            resolve_geometry,
            validate_partition,
            validate_polygon,
            validate_polygon_partition,
        )
    except ImportError as exc:
        raise ValueError("Install pmp-toolkit[gis] to distribute native TAF") from exc

    parent_polygon = validate_polygon(shapely.from_wkt(catchment_wkt))
    child_polygons = tuple((identifier, validate_polygon(shapely.from_wkt(wkt))) for identifier, wkt in subareas)
    validate_polygon_partition(parent_polygon, child_polygons)
    parent = resolve_geometry(parent_polygon, crs)
    if resource_id == gsam.TAF_ID:
        if not 1 <= parent.area_km2 <= 40_000:
            raise ValueError("outside GSAM ordinary parent area bound")
        if selected_depth.duration_s == 43200 and parent.area_km2 >= 1000:
            raise ValueError("GSAM 12-hour spatial distribution requires area below 1000 km2")
    children = tuple((identifier, resolve_geometry(polygon, crs)) for identifier, polygon in child_polygons)
    validate_partition(parent, children)

    registry = registries.resolve(resource_id)
    if registry.metadata(resource_id)["units"] != "dimensionless":
        raise ValueError("Unexpected units for the selected TAF resource")

    catchment_mean, *child_means = native_polygon_means(
        registry, resource_id, GRID_SCHEMA, wkts=(catchment_wkt, *(wkt for _, wkt in subareas)), crs=crs
    )
    if catchment_mean.dtype != "float64":
        raise ValueError("TAF distribution requires the source-precision Float64 native grid")
    _taf(catchment_mean.mean)
    if expected_catchment_taf is not None and not _same_native_receipt(expected_catchment_taf, catchment_mean):
        raise ValueError("Selected catchment TAF receipt does not match the native replay")
    child_receipts: list[tuple[str, NativeTAFReceipt]] = []
    factors: list[TAFSubarea] = []
    for (identifier, child), receipt in zip(children, child_means, strict=True):
        _taf(receipt.mean)
        if (
            receipt.resource != catchment_mean.resource
            or receipt.crs != catchment_mean.crs
            or receipt.affine != catchment_mean.affine
            or receipt.raster_shape != catchment_mean.raster_shape
        ):
            raise ValueError("Spatial factors do not share the same native TAF grid")
        child_receipts.append((identifier, NativeTAFReceipt(child, receipt)))
        factors.append(TAFSubarea(identifier, child.area_km2, receipt.mean))
    excess = sum(item.native_mean.centre_count for _, item in child_receipts) - catchment_mean.centre_count
    if excess < 0:
        raise ValueError("Subareas do not cover every selected catchment grid centre")
    result = distribute_taf(
        selected_depth,
        parent.area_km2,
        catchment_mean.mean,
        tuple(factors),
        normalization_reference=normalization_reference,
    )
    return NativeTAFDistribution(
        result,
        NativeTAFReceipt(parent, catchment_mean),
        tuple(child_receipts),
        excess,
        eligibility_reference=eligibility_reference,
    )
