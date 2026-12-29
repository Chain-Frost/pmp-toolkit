"""Validate and fit GSDM ellipses in the selected metric frame."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass
from math import cos, isclose, pi, radians, sin, sqrt
from typing import Literal

from pyproj import CRS
from shapely.affinity import rotate, scale, translate
from shapely.geometry import Point, Polygon

from pmp_toolkit.core.models import ResourceReference
from pmp_toolkit.gis.catchments import (
    Polygonal,
    ResolvedCatchment,
    local_equal_area_crs,
    reproject_polygon,
    validate_polygon,
    validated_crs,
)

from .dda import GsdmError, finite_number, positive_number

_ELLIPSE_VERTICES = 2048
M2_PER_KM2 = 1_000_000
SPATIAL_REL_TOL = 1e-9
SPATIAL_ABS_TOL = 1e-12


def require_spatial_evidence(value: str) -> None:
    """Require a nonblank locator for spatial input evidence."""
    if not value.strip():
        raise GsdmError("explicit spatial evidence is required")


def require_closure(actual: float, expected: float, name: str) -> None:
    """Require spatial area or volume closure at the provisional numerical tolerance."""
    if not isclose(actual, expected, rel_tol=SPATIAL_REL_TOL, abs_tol=SPATIAL_ABS_TOL):
        raise GsdmError(f"{name} does not close: {actual!r} versus {expected!r}")


def require_real_polygon(catchment: ResolvedCatchment) -> Polygonal:
    """Return the original catchment polygon and refuse screening geometry."""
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
        """Return the continuous fitted ellipse area in square kilometres."""
        return pi * self.fitted_semi_major_m * self.fitted_semi_minor_m / M2_PER_KM2

    def axes(self, nominal_area_km2: float | None) -> tuple[float, float]:
        """Return semi-axes in metres, retaining aspect ratio when a nominal area is supplied."""
        if nominal_area_km2 is None:
            return self.fitted_semi_major_m, self.fitted_semi_minor_m
        factor = sqrt(positive_number(nominal_area_km2, "nominal area") / self.fitted_area_km2)
        return (
            positive_number(self.fitted_semi_major_m * factor, "calibrated semi-major axis"),
            positive_number(self.fitted_semi_minor_m * factor, "calibrated semi-minor axis"),
        )

    def polygon(self, nominal_area_km2: float | None) -> Polygon:
        """Tessellate the ellipse with an area correction for the polygon approximation."""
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
        require_closure(polygon.area / M2_PER_KM2, pi * a * b / M2_PER_KM2, "ellipse tessellation area")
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
        """Construct a contour from fitted parameters and optional nominal area in square kilometres."""
        return cls(identifier, parameters.polygon(nominal_area_km2), nominal_area_km2, parameters)

    @property
    def target_area_km2(self) -> float | None:
        """Return the prescribed area or fitted area in square kilometres, if available."""
        if self.nominal_area_km2 is not None:
            return self.nominal_area_km2
        return None if self.parameters is None else self.parameters.fitted_area_km2

    def __post_init__(self) -> None:
        require_spatial_evidence(self.identifier)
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
        require_spatial_evidence(self.evidence)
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
        require_spatial_evidence(self.evidence)
        if self.crs is not None:
            validated_crs(self.crs)


def catchment_crs(parent: ResolvedCatchment) -> CRS:
    """Return the validated original CRS for a resolved polygon catchment."""
    if parent.source_crs_wkt is None:
        raise GsdmError("spatial rainfall requires a known input CRS")
    return validated_crs(parent.source_crs_wkt)


@dataclass(frozen=True, slots=True)
class EllipseFit:
    """Retain one placed contour and the area it encloses within the catchment."""

    ellipse: TemplateEllipse
    polygon: Polygonal
    enclosed_area_km2: float
    uncovered_area_km2: float
    completely_filled: bool
    encloses_catchment: bool

    @property
    def frame_polygon(self) -> Polygonal:
        """Return the placed contour polygon in the calculation CRS."""
        return self.polygon


@dataclass(frozen=True, slots=True)
class TemplateFit:
    """Retain the placed storm and original catchment projected to its calculation frame."""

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
        """Return the WKT of the shared area and placement CRS."""
        return self.frame_crs_wkt

    @property
    def area_km2(self) -> float:
        """Return the placed catchment area in square kilometres."""
        return self.catchment_polygon.area * self.km2_per_square_unit


def fit_template(parent: ResolvedCatchment, template: SpatialTemplate, placement: Placement) -> TemplateFit:
    """Place GSDM contours and intersect them with the catchment.

    Parameters
    ----------
    parent : ResolvedCatchment
        Resolved catchment with its original polygon and CRS.
    template : SpatialTemplate
        Nested GSDM storm contours in local metres.
    placement : Placement
        Anchor coordinates, CRS and clockwise rotation in degrees.

    Returns
    -------
    TemplateFit
        Placed contours, intersection areas and the outer covering ellipse index.

    Notes
    -----
    Projected anchors use grid orientation and the native axis units.
    Geographic anchors use a local Lambert azimuthal equal-area frame.
    """
    input_crs = catchment_crs(parent)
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
    km2_per_square_unit = metres_per_unit**2 / M2_PER_KM2
    polygon = reproject_polygon(require_real_polygon(parent), input_crs, frame, densify=True)
    fits: list[EllipseFit] = []
    outer_index: int | None = None
    for index, ellipse in enumerate(template.ellipses):
        rotated = rotate(ellipse.polygon, -placement.clockwise_deg, origin=(0, 0))
        if metres_per_unit != 1:
            rotated = scale(rotated, xfact=1 / metres_per_unit, yfact=1 / metres_per_unit, origin=(0, 0))
        in_frame = validate_polygon(translate(rotated, xoff=x, yoff=y))
        require_closure(
            in_frame.area * metres_per_unit**2 / M2_PER_KM2,
            ellipse.polygon.area / M2_PER_KM2,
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
