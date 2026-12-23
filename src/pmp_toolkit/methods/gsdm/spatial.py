"""Explicit GSDM template placement and conservative annular gross rainfall."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass, replace
from math import cos, fsum, isclose, pi, radians, sin, sqrt
from typing import Literal

import shapely
from pyproj import CRS
from shapely.affinity import rotate, scale, translate
from shapely.geometry import GeometryCollection, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry

from pmp_toolkit.core.models import RawDepth, ResourceReference
from pmp_toolkit.gis.catchments import (
    Polygonal,
    ResolvedCatchment,
    local_equal_area_crs,
    reproject_polygon,
    reproject_polygon_partition,
    validate_polygon,
    validate_polygon_partition,
    validated_crs,
)
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth

from .dda import GsdmError, LoadedDda, finite_number, positive_number, validate_duration
from .engine import GsdmDepth, calculate_gsdm, calculate_manual

TEMPLATE_RESOURCE_ID = "gsdm.spatial-template"
TEMPLATE_SCHEMA_ID = "gsdm.spatial-template-v1"
PARAMETRIC_SCHEMA_ID = "gsdm.spatial-template-v2"
_ELLIPSE_VERTICES = 2048
TABLE2_RESOURCE_ID = "gsdm.table2"
TABLE2_SCHEMA_ID = "gsdm.table2-v1"

_M2_PER_KM2 = 1_000_000
SPATIAL_REL_TOL = 1e-9
SPATIAL_ABS_TOL = 1e-12
DepthSource = Literal["table2", "dda", "empty"]


def _evidence(value: str) -> None:
    if not value.strip():
        raise GsdmError("explicit spatial evidence is required")


def _nonnegative(value: float, name: str) -> float:
    value = finite_number(value, name)
    if value < 0:
        raise GsdmError(f"{name} must be nonnegative")
    return value


def require_closure(actual: float, expected: float, name: str) -> None:
    """Require spatial area or volume closure at the provisional numerical tolerance."""
    if not isclose(actual, expected, rel_tol=SPATIAL_REL_TOL, abs_tol=SPATIAL_ABS_TOL):
        raise GsdmError(f"{name} does not close: {actual!r} versus {expected!r}")


def require_real_polygon(catchment: ResolvedCatchment) -> Polygonal:
    """Return the original real polygon, not a round trip through another CRS."""
    if catchment.screening or catchment.source_geometry is None:
        raise GsdmError("spatial rainfall requires the original real catchment polygon")
    return catchment.source_geometry


@dataclass(frozen=True, slots=True)
class EllipseParameters:
    """Fitted Figure 6 parameters in local metres; angle is CCW from positive x."""

    center_x_m: float
    center_y_m: float
    fitted_semi_major_m: float
    fitted_semi_minor_m: float
    major_axis_deg: float

    def __post_init__(self) -> None:
        finite_number(self.center_x_m, "ellipse centre x")
        finite_number(self.center_y_m, "ellipse centre y")
        major = positive_number(self.fitted_semi_major_m, "fitted semi-major axis")
        minor = positive_number(self.fitted_semi_minor_m, "fitted semi-minor axis")
        if major < minor:
            raise GsdmError("ellipse semi-major axis must be at least its semi-minor axis")
        if not 0 <= finite_number(self.major_axis_deg, "ellipse axis angle") < 180:
            raise GsdmError("ellipse axis angle must be in [0, 180) degrees")
        positive_number(self.fitted_area_km2, "fitted ellipse area")

    @property
    def fitted_area_km2(self) -> float:
        return pi * self.fitted_semi_major_m * self.fitted_semi_minor_m / _M2_PER_KM2

    def axes(self, nominal_area_km2: float | None) -> tuple[float, float]:
        """Keep the fitted aspect ratio, substituting a prescribed continuous ellipse area."""
        if nominal_area_km2 is None:
            return self.fitted_semi_major_m, self.fitted_semi_minor_m
        factor = sqrt(positive_number(nominal_area_km2, "nominal area") / self.fitted_area_km2)
        return (
            positive_number(self.fitted_semi_major_m * factor, "calibrated semi-major axis"),
            positive_number(self.fitted_semi_minor_m * factor, "calibrated semi-minor axis"),
        )

    def polygon(self, nominal_area_km2: float | None) -> Polygon:
        """Use a regular angular tessellation with the exact continuous-area correction."""
        a, b = self.axes(nominal_area_km2)
        n = _ELLIPSE_VERTICES
        step = 2 * pi / n
        # The regular inscribed polygon has area n*a*b*sin(step)/2.
        correction = sqrt(2 * pi / (n * sin(step)))
        angle = radians(self.major_axis_deg)
        c, s = cos(angle), sin(angle)
        points: list[tuple[float, float]] = []
        for index in range(n):
            u, v = a * correction * cos(index * step), b * correction * sin(index * step)
            points.append((self.center_x_m + c * u - s * v, self.center_y_m + s * u + c * v))
        polygon = Polygon(points)
        validate_polygon(polygon)
        require_closure(polygon.area / _M2_PER_KM2, pi * a * b / _M2_PER_KM2, "ellipse tessellation area")
        return polygon


@dataclass(frozen=True, slots=True)
class TemplateEllipse:
    """A local contour, with optional independent fitted parameters and prescribed area."""

    identifier: str
    polygon: Polygon
    nominal_area_km2: float | None = None
    parameters: EllipseParameters | None = None

    @classmethod
    def from_parameters(
        cls, identifier: str, parameters: EllipseParameters, nominal_area_km2: float | None
    ) -> "TemplateEllipse":
        return cls(identifier, parameters.polygon(nominal_area_km2), nominal_area_km2, parameters)

    @property
    def target_area_km2(self) -> float | None:
        if self.nominal_area_km2 is not None:
            return self.nominal_area_km2
        return None if self.parameters is None else self.parameters.fitted_area_km2

    def __post_init__(self) -> None:
        _evidence(self.identifier)
        validated = validate_polygon(self.polygon)
        if not isinstance(validated, Polygon) or validated.interiors:
            raise GsdmError("template contours must be simple polygons without holes")
        if self.nominal_area_km2 is not None:
            positive_number(self.nominal_area_km2, "nominal ellipse area")


@dataclass(frozen=True, slots=True)
class SpatialTemplate:
    """Nested supplied contours, relative to an explicit local anchor, inner to outer."""

    ellipses: tuple[TemplateEllipse, ...]
    evidence: str
    resource: ResourceReference | None = None

    def __post_init__(self) -> None:
        _evidence(self.evidence)
        if not self.ellipses or len({item.identifier for item in self.ellipses}) != len(self.ellipses):
            raise GsdmError("template needs unique ordered ellipse identifiers")
        for inner, outer in zip(self.ellipses, self.ellipses[1:]):
            if not outer.polygon.covers(inner.polygon) or outer.polygon.area <= inner.polygon.area:
                raise GsdmError("template contours must be strictly increasing and nested")


@dataclass(frozen=True, slots=True)
class Placement:
    """Anchor in an explicit CRS or the parent input CRS, with clockwise grid rotation.

    Geographic anchors use degrees and a local equal-area frame with north at
    the anchor. Projected anchors use the CRS axis units and grid orientation.
    """

    x: float
    y: float
    clockwise_deg: float
    evidence: str
    crs: str | None = None

    def __post_init__(self) -> None:
        finite_number(self.x, "placement x")
        finite_number(self.y, "placement y")
        if not 0 <= finite_number(self.clockwise_deg, "placement angle") < 360:
            raise GsdmError("placement rotation must be in [0, 360) degrees")
        _evidence(self.evidence)
        if self.crs is not None:
            validated_crs(self.crs)


def _input_crs(parent: ResolvedCatchment) -> CRS:
    if parent.source_crs_wkt is None:
        raise GsdmError("spatial rainfall requires a known input CRS")
    return validated_crs(parent.source_crs_wkt)


@dataclass(frozen=True, slots=True)
class EllipseFit:
    ellipse: TemplateEllipse
    polygon: Polygonal
    enclosed_area_km2: float
    uncovered_area_km2: float
    completely_filled: bool
    encloses_catchment: bool

    @property
    def frame_polygon(self) -> Polygonal:
        """The placed polygon in the calculation CRS."""
        return self.polygon


@dataclass(frozen=True, slots=True)
class TemplateFit:
    placement: Placement
    ellipses: tuple[EllipseFit, ...]
    outer_index: int | None
    placement_crs_wkt: str
    frame_crs_wkt: str
    orientation_reference: Literal["grid", "true_north_at_anchor"]
    catchment_polygon: Polygonal
    km2_per_square_unit: float

    @property
    def area_crs_wkt(self) -> str:
        """The area and placement frames are the same."""
        return self.frame_crs_wkt

    @property
    def area_km2(self) -> float:
        return self.catchment_polygon.area * self.km2_per_square_unit


def fit_template(parent: ResolvedCatchment, template: SpatialTemplate, placement: Placement) -> TemplateFit:
    """Place contours and intersect the catchment in one projected coordinate frame."""
    input_crs = _input_crs(parent)
    source = input_crs if placement.crs is None else validated_crs(placement.crs)
    orientation: Literal["grid", "true_north_at_anchor"] = "grid"
    if source.is_geographic:
        frame = local_equal_area_crs(Point(placement.x, placement.y), source)
        x, y = 0.0, 0.0
        orientation = "true_north_at_anchor"
    else:
        frame = source
        x, y = placement.x, placement.y
    metres_per_unit = frame.axis_info[0].unit_conversion_factor
    km2_per_square_unit = metres_per_unit**2 / _M2_PER_KM2
    polygon = reproject_polygon(require_real_polygon(parent), input_crs, frame, densify=True)
    fits: list[EllipseFit] = []
    outer_index: int | None = None
    for index, ellipse in enumerate(template.ellipses):
        rotated = rotate(ellipse.polygon, -placement.clockwise_deg, origin=(0, 0))
        if metres_per_unit != 1:
            rotated = scale(rotated, xfact=1 / metres_per_unit, yfact=1 / metres_per_unit, origin=(0, 0))
        in_frame = validate_polygon(translate(rotated, xoff=x, yoff=y))
        require_closure(
            in_frame.area * metres_per_unit**2 / _M2_PER_KM2,
            ellipse.polygon.area / _M2_PER_KM2,
            "placed template grid area",
        )
        placed = in_frame
        if fits and not placed.covers(fits[-1].polygon):
            raise GsdmError("placed contours are no longer nested")
        encloses = placed.covers(polygon)
        fits.append(
            EllipseFit(
                ellipse,
                placed,
                (polygon.area if encloses else polygon.intersection(placed).area) * km2_per_square_unit,
                polygon.difference(placed).area * km2_per_square_unit,
                polygon.covers(placed),
                encloses,
            )
        )
        if encloses and outer_index is None:
            outer_index = index
    return TemplateFit(
        placement,
        tuple(fits),
        outer_index,
        source.to_wkt(),
        frame.to_wkt(),
        orientation,
        polygon,
        km2_per_square_unit,
    )


@dataclass(frozen=True, slots=True)
class Table2Row:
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
        _evidence(self.evidence)
        if len({row.ellipse_id for row in self.rows}) != len(self.rows):
            raise GsdmError("duplicate Table 2 ellipse")
        for row in self.rows:
            _evidence(row.ellipse_id)
            if not row.components or len({item.component for item in row.components}) != len(row.components):
                raise GsdmError("Table 2 requires unique depth components")
            for item in row.components:
                positive_number(item.depth_mm, "Table 2 depth")

    def components_for(self, identifier: str) -> tuple[RawDepth, ...]:
        for row in self.rows:
            if row.ellipse_id == identifier:
                return row.components
        raise GsdmError(f"missing Table 2 depths for fully filled ellipse {identifier}")


@dataclass(frozen=True, slots=True)
class RingInput:
    ellipse_id: str
    area_km2: float
    initial_mean_mm: float | None
    source: DepthSource


@dataclass(frozen=True, slots=True)
class RingDepth:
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
    """Section 6 arithmetic, independent of geographic geometry and worksheet rounding."""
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
        _evidence(item.ellipse_id)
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
            _evidence(self.adoption_evidence)
        elif self.adoption_evidence is not None:
            raise GsdmError("adoption evidence requires an adopted target")
        positive_number(self.climate_factor, "climate factor")
        if self.climate_evidence is not None:
            _evidence(self.climate_evidence)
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
        """Planar catchment area in the selected spatial calculation CRS."""
        return self.fit.area_km2

    @property
    def physical_ring_areas_km2(self) -> tuple[float, ...]:
        return tuple(geometry.area * self.fit.km2_per_square_unit for geometry in self.ring_geometries)

    @property
    def physical_ring_depths_mm(self) -> tuple[float | None, ...]:
        """Equivalent depths on the actual polygons, preserving prescribed annular volume."""
        return tuple(
            None if area == 0 else ring.volume_mm_km2 / area
            for area, ring in zip(self.physical_ring_areas_km2, self.rings, strict=True)
        )

    @property
    def raw_volume_mm_km2(self) -> float:
        return self.rings[-1].enclosed_volume_mm_km2

    @property
    def raw_depth_mm(self) -> float:
        return self.raw_volume_mm_km2 / self.area_km2

    @property
    def raw_minus_adjusted_mm(self) -> float:
        adjusted = self.estimate.depth.adjusted_mm
        if adjusted is None:
            raise GsdmError("missing adjusted catchment depth")
        return self.raw_depth_mm - adjusted

    @property
    def normalised_volume_mm_km2(self) -> float:
        return self.raw_volume_mm_km2 * self.normalisation_factor

    @property
    def gross_volume_mm_km2(self) -> float:
        return self.normalised_volume_mm_km2 * self.scaling.climate_factor

    @property
    def gross_depth_mm(self) -> float:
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
    """Compute volumes in the placement CRS; return polygons in the requested CRS."""
    target = _input_crs(parent) if output_crs is None else validated_crs(output_crs)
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
            ellipse.polygon.area / _M2_PER_KM2, target_area, rel_tol=SPATIAL_REL_TOL, abs_tol=SPATIAL_ABS_TOL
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
    """Integrate a source-validated partition without independently projecting shared edges."""
    frame = validated_crs(result.fit.frame_crs_wkt)
    source = _input_crs(result.parent)
    if all(_input_crs(child) == source for _, child in children):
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
            (identifier, reproject_polygon(require_real_polygon(child), _input_crs(child), frame, densify=True))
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
