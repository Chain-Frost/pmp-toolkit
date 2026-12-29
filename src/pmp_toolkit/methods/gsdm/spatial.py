"""Explicit GSDM template placement and conservative annular gross rainfall."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass, replace
from math import fsum, isclose
from typing import Literal

import shapely
from pyproj import CRS
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from pmp_toolkit.core.models import RawDepth, ResourceReference
from pmp_toolkit.gis.catchments import (
    Polygonal,
    ResolvedCatchment,
    reproject_polygon,
    reproject_polygon_partition,
    validate_polygon,
    validate_polygon_partition,
    validated_crs,
)
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth

from .dda import GsdmError, LoadedDda, finite_number, positive_number, validate_duration
from .engine import GsdmDepth, calculate_gsdm, calculate_manual
from .placement import M2_PER_KM2, catchment_crs, require_spatial_evidence
from .placement import SPATIAL_ABS_TOL as SPATIAL_ABS_TOL
from .placement import SPATIAL_REL_TOL as SPATIAL_REL_TOL
from .placement import EllipseFit as EllipseFit
from .placement import EllipseParameters as EllipseParameters
from .placement import Placement as Placement
from .placement import SpatialTemplate as SpatialTemplate
from .placement import TemplateEllipse as TemplateEllipse
from .placement import TemplateFit as TemplateFit
from .placement import fit_template as fit_template
from .placement import require_closure as require_closure
from .placement import require_real_polygon as require_real_polygon

TEMPLATE_RESOURCE_ID = "gsdm.spatial-template"
TEMPLATE_SCHEMA_ID = "gsdm.spatial-template-v1"
PARAMETRIC_SCHEMA_ID = "gsdm.spatial-template-v2"
TABLE2_RESOURCE_ID = "gsdm.table2"
TABLE2_SCHEMA_ID = "gsdm.table2-v1"

DepthSource = Literal["table2", "dda", "empty"]


def _nonnegative(value: float, name: str) -> float:
    value = finite_number(value, name)
    if value < 0:
        raise GsdmError(f"{name} must be nonnegative")
    return value


@dataclass(frozen=True, slots=True)
class Table2Row:
    """Store the initial terrain depth components in millimetres for one contour."""

    ellipse_id: str
    components: tuple[RawDepth, ...]


@dataclass(frozen=True, slots=True)
class Table2Depths:
    """Explicit initial mean depths for one duration, optionally registry-bound."""

    duration_s: int
    rows: tuple[Table2Row, ...]
    evidence: str
    resource: ResourceReference | None = None

    def __post_init__(self) -> None:
        validate_duration(self.duration_s)
        require_spatial_evidence(self.evidence)
        if len({row.ellipse_id for row in self.rows}) != len(self.rows):
            raise GsdmError("duplicate Table 2 ellipse")
        for row in self.rows:
            require_spatial_evidence(row.ellipse_id)
            if not row.components or len({item.component for item in row.components}) != len(row.components):
                raise GsdmError("Table 2 requires unique depth components")
            for item in row.components:
                positive_number(item.depth_mm, "Table 2 depth")

    def components_for(self, identifier: str) -> tuple[RawDepth, ...]:
        """Return the raw terrain depth components in millimetres for a contour identifier."""
        for row in self.rows:
            if row.ellipse_id == identifier:
                return row.components
        raise GsdmError(f"missing Table 2 depths for fully filled ellipse {identifier}")


@dataclass(frozen=True, slots=True)
class RingInput:
    """Specify the incremental area in km² and initial enclosed mean depth in mm."""

    ellipse_id: str
    area_km2: float
    initial_mean_mm: float | None
    source: DepthSource


@dataclass(frozen=True, slots=True)
class RingDepth:
    """Retain enclosed and incremental areas, rainfall depths and volumes for a ring."""

    ellipse_id: str
    source: DepthSource
    area_km2: float
    enclosed_area_km2: float
    initial_mean_mm: float | None
    adjusted_mean_mm: float | None
    enclosed_volume_mm_km2: float
    volume_mm_km2: float
    depth_mm: float | None


def derive_ring_depths(inputs: tuple[RingInput, ...], *, maf: float, eaf: float) -> tuple[RingDepth, ...]:
    """Derive incremental GSDM ring depths from enclosed means.

    Parameters
    ----------
    inputs : tuple of RingInput
        Unique contours ordered inner to outer with incremental areas and enclosed mean depths.
    maf : float
        Positive dimensionless moisture adjustment factor.
    eaf : float
        Positive dimensionless elevation adjustment factor.

    Returns
    -------
    tuple of RingDepth
        Incremental depths in mm and volumes in mm km² in input order.

    Notes
    -----
    Follow BoM June 2003 GSDM §6. Differences between cumulative
    volumes yield the unrounded ring volumes.
    """
    positive_number(maf, "MAF")
    positive_number(eaf, "EAF")
    if not inputs or len({item.ellipse_id for item in inputs}) != len(inputs):
        raise GsdmError("ring identifiers must be nonempty and unique")
    result: list[RingDepth] = []
    areas: list[float] = []
    previous_volume = 0.0
    previous_initial: float | None = None
    previous_adjusted: float | None = None
    for item in inputs:
        require_spatial_evidence(item.ellipse_id)
        area = _nonnegative(item.area_km2, "ring area")
        areas.append(area)
        enclosed = finite_number(fsum(areas), "enclosed area")
        if area == 0:
            if item.initial_mean_mm is not None or item.source != "empty":
                raise GsdmError("empty rings cannot specify new rainfall depths")
            result.append(
                RingDepth(
                    item.ellipse_id,
                    "empty",
                    area,
                    enclosed,
                    previous_initial,
                    previous_adjusted,
                    previous_volume,
                    0.0,
                    None,
                )
            )
            continue
        if item.initial_mean_mm is None or item.source not in ("table2", "dda"):
            raise GsdmError("nonempty rings require an initial mean and source")
        initial = positive_number(item.initial_mean_mm, "initial mean depth")
        adjusted = positive_number(initial * maf * eaf, "adjusted mean depth")
        volume = positive_number(enclosed * adjusted, "enclosed volume")
        incremental = _nonnegative(volume - previous_volume, "incremental volume")
        depth = _nonnegative(incremental / area, "ring depth")
        result.append(
            RingDepth(item.ellipse_id, item.source, area, enclosed, initial, adjusted, volume, incremental, depth)
        )
        previous_volume = volume
        previous_initial = initial
        previous_adjusted = adjusted
    if result[-1].enclosed_area_km2 == 0:
        raise GsdmError("spatial distribution has no positive area")
    require_closure(fsum(item.volume_mm_km2 for item in result), previous_volume, "ring volume")
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SpatialScaling:
    """Explicit optional target and duration-specific climate multiplier with evidence."""

    adopted_depth_mm: float | None = None
    adoption_evidence: str | None = None
    climate_factor: float = 1.0
    climate_evidence: str | None = None

    def __post_init__(self) -> None:
        if self.adopted_depth_mm is not None:
            _nonnegative(self.adopted_depth_mm, "adopted target depth")
            if self.adoption_evidence is None:
                raise GsdmError("adopted-depth scaling requires evidence")
            require_spatial_evidence(self.adoption_evidence)
        elif self.adoption_evidence is not None:
            raise GsdmError("adoption evidence requires an adopted target")
        positive_number(self.climate_factor, "climate factor")
        if self.climate_evidence is not None:
            require_spatial_evidence(self.climate_evidence)
        elif self.climate_factor != 1:
            raise GsdmError("climate scaling requires scenario evidence")


@dataclass(frozen=True, slots=True)
class SpatialGeometryOutput:
    """Output polygons in one requested CRS; numerical integration stays in the area CRS.

    Contours follow fit order, rings follow result order. An empty ring has no
    output polygon. Boundary-only contacts do not constitute rainfall area.
    """

    crs_wkt: str
    contours: tuple[Polygonal, ...]
    rings: tuple[Polygonal | None, ...]


def _polygon_parts(geometry: BaseGeometry) -> list[Polygon]:
    if isinstance(geometry, Polygon):
        return [] if geometry.is_empty else [geometry]
    if isinstance(geometry, (MultiPolygon, GeometryCollection)):
        return [part for item in geometry.geoms for part in _polygon_parts(item)]
    return []


def _output_polygon(geometry: BaseGeometry) -> Polygonal | None:
    if geometry.area == 0:
        return None
    if isinstance(geometry, (Polygon, MultiPolygon)):
        return validate_polygon(geometry)
    return validate_polygon(shapely.union_all(_polygon_parts(geometry)))


def _geometry_output(fit: TemplateFit, ring_geometries: tuple[BaseGeometry, ...], target: CRS) -> SpatialGeometryOutput:
    frame = validated_crs(fit.frame_crs_wkt)
    if target == frame:
        # Preserve exact geometry in the calculation CRS.
        return SpatialGeometryOutput(
            target.to_wkt(), tuple(item.polygon for item in fit.ellipses), tuple(map(_output_polygon, ring_geometries))
        )

    contours = tuple(reproject_polygon(item.polygon, frame, target, densify=True) for item in fit.ellipses)
    # Form bands between projected contours before clipping them against the
    # projected parent. Independently clipping cumulative contours can split a
    # shared parent edge at different floating-point positions.
    output_parent = reproject_polygon(fit.catchment_polygon, frame, target, densify=True)
    output_rings: list[Polygonal | None] = []
    previous: Polygonal = Polygon()
    for index, (contour, canonical) in enumerate(zip(contours[: len(ring_geometries)], ring_geometries, strict=True)):
        if not previous.is_empty and not contour.covers(previous):
            raise GsdmError("output projection does not preserve nested coverage")
        band = (
            output_parent.difference(previous)
            if index == fit.outer_index
            else output_parent.intersection(contour.difference(previous))
        )
        ring = _output_polygon(band)
        if (ring is None) != (canonical.area == 0):
            raise GsdmError("output projection changes ring occupancy")
        output_rings.append(ring)
        previous = contour

    return SpatialGeometryOutput(target.to_wkt(), contours, tuple(output_rings))


@dataclass(frozen=True, slots=True)
class GsdmSpatialResult:
    """Retain a placed storm, its canonical rings, scaling and output geometries."""

    parent: ResolvedCatchment
    estimate: GsdmDepth
    template: SpatialTemplate
    fit: TemplateFit
    table2: Table2Depths
    rings: tuple[RingDepth, ...]
    ring_geometries: tuple[BaseGeometry, ...]
    scaling: SpatialScaling
    normalisation_factor: float
    resources: tuple[ResourceReference, ...]
    output: SpatialGeometryOutput
    input_estimate: GsdmDepth

    @property
    def area_km2(self) -> float:
        """Return the planar catchment area in the calculation CRS, in square kilometres."""
        return self.fit.area_km2

    @property
    def physical_ring_areas_km2(self) -> tuple[float, ...]:
        """Return the area in square kilometres of each canonical ring polygon."""
        return tuple(geometry.area * self.fit.km2_per_square_unit for geometry in self.ring_geometries)

    @property
    def physical_ring_depths_mm(self) -> tuple[float | None, ...]:
        """Return equivalent depths on physical ring polygons preserving prescribed annular volume."""
        return tuple(
            None if area == 0 else ring.volume_mm_km2 / area
            for area, ring in zip(self.physical_ring_areas_km2, self.rings, strict=True)
        )

    @property
    def raw_volume_mm_km2(self) -> float:
        """Return the factor-adjusted spatial volume before normalisation or climate scaling."""
        return self.rings[-1].enclosed_volume_mm_km2

    @property
    def raw_depth_mm(self) -> float:
        """Return the factor-adjusted spatial volume divided by the catchment area, in millimetres."""
        return self.raw_volume_mm_km2 / self.area_km2

    @property
    def raw_minus_adjusted_mm(self) -> float:
        """Return the raw spatial mean minus the adjusted catchment estimate, in millimetres."""
        adjusted = self.estimate.depth.adjusted_mm
        if adjusted is None:
            raise GsdmError("missing adjusted catchment depth")
        return self.raw_depth_mm - adjusted

    @property
    def normalised_volume_mm_km2(self) -> float:
        """Return the spatial volume after normalisation, in mm km²."""
        return self.raw_volume_mm_km2 * self.normalisation_factor

    @property
    def gross_volume_mm_km2(self) -> float:
        """Return the normalised volume after climate scaling, in mm km²."""
        return self.normalised_volume_mm_km2 * self.scaling.climate_factor

    @property
    def gross_depth_mm(self) -> float:
        """Return the gross volume divided by catchment area, in millimetres."""
        return self.gross_volume_mm_km2 / self.area_km2


def calculate_spatial(
    parent: ResolvedCatchment,
    template: SpatialTemplate,
    placement: Placement,
    estimate: GsdmDepth,
    dda: LoadedDda,
    table2: Table2Depths,
    *,
    scaling: SpatialScaling = SpatialScaling(),
    output_crs: str | CRS | None = None,
) -> GsdmSpatialResult:
    """Distribute GSDM rainfall across a placed ellipse template.

    Parameters
    ----------
    parent : ResolvedCatchment
        Resolved catchment with its original polygon and CRS.
    template : SpatialTemplate
        Nested GSDM storm contours in local metres.
    placement : Placement
        Anchor coordinates, CRS and clockwise rotation in degrees.
    estimate : GsdmDepth
        Bound non-screening estimate for the requested duration.
    dda : LoadedDda
        Verified depth-duration-area table used by the estimate.
    table2 : Table2Depths
        Initial ellipse mean depths in millimetres for the estimate duration.
    scaling : SpatialScaling, optional
        Evidenced normalisation target and climate factor, if supplied.
    output_crs : str or CRS or None, optional
        CRS for returned polygons. None uses the catchment input CRS.

    Returns
    -------
    GsdmSpatialResult
        Placed rings, raw and scaled rainfall volumes, polygons and resource identities.

    Notes
    -----
    Area and volume use the placement calculation frame. See BoM June 2003
    GSDM §6, steps 1–8. The bound depth, template and Table 2 must use
    compatible data identities.
    """
    target = catchment_crs(parent) if output_crs is None else validated_crs(output_crs)
    if estimate.screening or estimate != calculate_gsdm(estimate.inputs, dda):
        raise GsdmError("spatial calculation requires the matching bound non-screening depth estimate")
    input_estimate = estimate
    if table2.duration_s != estimate.inputs.duration_s:
        raise GsdmError("Table 2 duration does not match the estimate")
    if not {row.ellipse_id for row in table2.rows} <= {item.identifier for item in template.ellipses}:
        raise GsdmError("Table 2 includes an unknown template ellipse")
    if (template.resource is None) != (table2.resource is None):
        raise GsdmError("template and Table 2 must both be registry-bound or both explicit")
    if template.resource is not None and table2.resource is not None:
        if (
            template.resource.resource_id != TEMPLATE_RESOURCE_ID
            or template.resource.resource_schema not in (TEMPLATE_SCHEMA_ID, PARAMETRIC_SCHEMA_ID)
            or table2.resource.resource_id != TABLE2_RESOURCE_ID
            or table2.resource.resource_schema != TABLE2_SCHEMA_ID
            or template.resource.pack != table2.resource.pack
            or template.resource.pack != dda.reference.pack
        ):
            raise GsdmError("incorrect bound spatial resource identities")
    resources = tuple(dict.fromkeys((*estimate.resources, template.resource, table2.resource)))
    references = tuple(item for item in resources if item is not None)
    if any(item.pack.pack_version != dda.reference.pack.pack_version for item in references):
        raise GsdmError("spatial and depth resources must use the same pack version")

    for ellipse in template.ellipses:
        target_area = ellipse.target_area_km2
        if target_area is not None and not isclose(
            ellipse.polygon.area / M2_PER_KM2, target_area, rel_tol=SPATIAL_REL_TOL, abs_tol=SPATIAL_ABS_TOL
        ):
            raise GsdmError("uncalibrated nominal ellipse area; prepare an area-constrained parametric template")
    fit = fit_template(parent, template, placement)
    if fit.outer_index is None:
        raise GsdmError("no supplied ellipse encloses the catchment at this placement")
    polygon = fit.catchment_polygon
    area_km2 = fit.area_km2
    supplied_area = estimate.inputs.area_km2
    if not any(
        isclose(supplied_area, area, rel_tol=SPATIAL_REL_TOL, abs_tol=SPATIAL_ABS_TOL)
        for area in (parent.area_km2, area_km2)
    ):
        raise GsdmError("depth-input area does not match the catchment or spatial calculation area")
    if supplied_area != area_km2:
        # Reuse the bound factors and curves, not the preliminary area's depth.
        # The original estimate remains in the result for provenance.
        estimate = calculate_gsdm(
            replace(estimate.inputs, area_km2=area_km2, area_evidence="GSDM placement CRS planar polygon area"), dda
        )
    geometries: list[BaseGeometry] = []
    inputs: list[RingInput] = []
    areas: list[float] = []
    previous: BaseGeometry = Polygon()
    for item in fit.ellipses[: fit.outer_index + 1]:
        enclosed = polygon if item.encloses_catchment else polygon.intersection(item.polygon)
        ring = enclosed.difference(previous)
        physical_area = ring.area * fit.km2_per_square_unit
        area = physical_area
        if item.completely_filled and item.ellipse.nominal_area_km2 is not None:
            # BoM section 6 step 2: use the published enclosed area difference
            # for fully filled intervals; partial intervals use GIS intersections.
            area = _nonnegative(item.ellipse.nominal_area_km2 - fsum(areas), "prescribed ring area")
            require_closure(physical_area, area, "prescribed versus physical ring area")
        if (area == 0) != (physical_area == 0):
            raise GsdmError("prescribed and physical ring occupancy differ")
        geometries.append(ring)
        areas.append(area)
        cumulative = fsum(areas)
        require_closure(cumulative, item.enclosed_area_km2, "cumulative catchment area")
        identifier = item.ellipse.identifier
        if area == 0:
            inputs.append(RingInput(identifier, area, None, "empty"))
        else:
            # Full coverage is a topology decision, not approximate nominal-area equality.
            if item.completely_filled:
                request = replace(estimate.inputs, area_km2=cumulative)
                initial = calculate_manual(
                    request, table2.components_for(identifier), evidence=table2.evidence
                ).weighted_dda_mm
                source: DepthSource = "table2"
            else:
                request = replace(estimate.inputs, area_km2=area_km2 if item.encloses_catchment else cumulative)
                initial = calculate_gsdm(request, dda).weighted_dda_mm
                source = "dda"
            inputs.append(RingInput(identifier, area, initial, source))
        previous = enclosed

    require_closure(fsum(areas), area_km2, "catchment ring area")
    rings = derive_ring_depths(tuple(inputs), maf=estimate.used_maf, eaf=estimate.used_eaf)
    raw_volume = rings[-1].enclosed_volume_mm_km2
    factor = 1.0
    if scaling.adopted_depth_mm is not None:
        factor = _nonnegative(scaling.adopted_depth_mm * area_km2 / raw_volume, "normalisation factor")
    ring_geometries = tuple(geometries)
    result = GsdmSpatialResult(
        parent,
        estimate,
        template,
        fit,
        table2,
        rings,
        ring_geometries,
        scaling,
        factor,
        references,
        _geometry_output(fit, ring_geometries, target),
        input_estimate,
    )
    finite_number(result.raw_depth_mm, "raw depth")
    finite_number(result.normalised_volume_mm_km2, "normalised volume")
    finite_number(result.normalised_volume_mm_km2 / area_km2, "normalised depth")
    finite_number(result.gross_volume_mm_km2, "gross volume")
    finite_number(result.gross_depth_mm, "gross depth")
    for ring, physical_depth in zip(rings, result.physical_ring_depths_mm, strict=True):
        if ring.area_km2 == 0:
            continue
        normalised = finite_number(ring.volume_mm_km2 * factor, "normalised ring volume")
        gross = finite_number(normalised * scaling.climate_factor, "gross ring volume")
        finite_number(normalised / ring.area_km2, "normalised ring depth")
        finite_number(gross / ring.area_km2, "gross ring depth")
        if physical_depth is None:
            raise GsdmError("missing physical ring depth")
        finite_number(physical_depth, "physical ring depth")
        finite_number(physical_depth * factor * scaling.climate_factor, "gross physical ring depth")
    if scaling.adopted_depth_mm is not None:
        require_closure(result.normalised_volume_mm_km2, scaling.adopted_depth_mm * area_km2, "normalised volume")
    return result


def aggregate_subareas(
    result: GsdmSpatialResult, children: tuple[tuple[str, ResolvedCatchment], ...]
) -> tuple[SubareaGrossDepth, ...]:
    """Integrate canonical GSDM ring volumes over a subarea partition.

    Parameters
    ----------
    result : GsdmSpatialResult
        Canonical parent spatial depth and ring geometries.
    children : tuple of (str, ResolvedCatchment)
        Identified subarea polygons forming a complete parent partition.

    Returns
    -------
    tuple of SubareaGrossDepth
        Subarea gross depths in millimetres and associated areas and volumes.

    Notes
    -----
    Shared source boundaries are transformed together when all subareas
    use the parent CRS.
    """
    frame = validated_crs(result.fit.frame_crs_wkt)
    source = catchment_crs(result.parent)
    if all(catchment_crs(child) == source for _, child in children):
        projected = reproject_polygon_partition(
            require_real_polygon(result.parent),
            tuple((identifier, require_real_polygon(child)) for identifier, child in children),
            source,
            frame,
        )
    else:
        # A partition submitted in other CRSs has no common original source
        # network. Preserve the existing strict calculation-frame pathway;
        # do not reconcile unrelated transformed boundaries or infer coverage.
        projected = tuple(
            (identifier, reproject_polygon(require_real_polygon(child), catchment_crs(child), frame, densify=True))
            for identifier, child in children
        )
        validate_polygon_partition(result.fit.catchment_polygon, projected)
    depths: list[SubareaGrossDepth] = []
    per_ring: list[list[float]] = [[] for _ in result.rings]
    physical_depths = result.physical_ring_depths_mm
    for (_, child), (identifier, polygon) in zip(children, projected, strict=True):
        area_km2 = polygon.area * result.fit.km2_per_square_unit
        area_factor = result.fit.km2_per_square_unit
        areas = tuple(polygon.intersection(ring).area * area_factor for ring in result.ring_geometries)
        require_closure(fsum(areas), area_km2, f"ring coverage for {identifier}")
        for parts, area in zip(per_ring, areas, strict=True):
            parts.append(area)
        volume = fsum(area * (depth or 0.0) for area, depth in zip(areas, physical_depths, strict=True))
        if child.geometry_sha256 is None:
            raise GsdmError("missing subarea geometry identity")
        depths.append(
            SubareaGrossDepth(
                identifier,
                child.geometry_sha256,
                area_km2,
                volume,
                result.normalisation_factor,
                result.scaling.climate_factor,
            )
        )
    for parts, ring, area in zip(per_ring, result.rings, result.physical_ring_areas_km2, strict=True):
        require_closure(fsum(parts), area, f"partition coverage of {ring.ellipse_id}")
    require_closure(fsum(item.raw_volume_mm_km2 for item in depths), result.raw_volume_mm_km2, "raw subarea volume")
    require_closure(
        fsum(item.normalised_volume_mm_km2 for item in depths),
        result.normalised_volume_mm_km2,
        "normalised subarea volume",
    )
    require_closure(
        fsum(item.gross_volume_mm_km2 for item in depths), result.gross_volume_mm_km2, "gross subarea volume"
    )
    return tuple(depths)
