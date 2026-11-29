"""Resolve catchment identity and area without inferring a surveyed boundary."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass, replace
from hashlib import sha256
from math import cos, isclose, isfinite, pi, radians, sin, sqrt
from typing import Literal

import numpy as np
import pyproj
import shapely
from numpy.typing import NDArray
from pyproj import CRS, Transformer
from pyproj.crs import ProjectedCRS
from pyproj.crs.coordinate_operation import LambertAzimuthalEqualAreaConversion
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry

from pmp_toolkit.core.models import (
    CatchmentInput,
    Footprint,
    GeometryCatchment,
    ManualCatchment,
    PointAreaCatchment,
    VectorCatchment,
)

AREA_CRS = CRS.from_epsg(9473)
_GEOGRAPHIC_CRS = CRS.from_epsg(4326)
_GDA2020_CRS = CRS.from_epsg(7844)
_GDA94_CRS = CRS.from_epsg(4283)
_SUPPORTED_GEODETIC_CRS = (_GDA94_CRS, _GDA2020_CRS, _GEOGRAPHIC_CRS)
_MAX_COORDINATES = 2_000_000
_FOOTPRINT_VERTICES = 256

Polygonal = Polygon | MultiPolygon
AreaMethod = Literal["equal_area_9473_segmentized_v1", "declared_screening", "declared_manual"]


@dataclass(frozen=True, slots=True)
class FileIdentity:
    name: str
    sha256: str


@dataclass(frozen=True, slots=True)
class ResolvedCatchment:
    """Provisional in-memory receipt; never a dataset admission or a wire schema."""

    source_kind: Literal["vector", "geometry", "point_area", "manual"]
    area_km2: float
    area_method: AreaMethod
    geometry: Polygonal | None = None
    geometry_sha256: str | None = None
    source_geometry_sha256: str | None = None
    source_crs_wkt: str | None = None
    sample_point: Point | None = None
    representative: PointAreaCatchment | None = None
    source_files: tuple[FileIdentity, ...] = ()
    layer: str | None = None
    id_field: str | None = None
    feature_ids: tuple[str, ...] = ()
    manual_evidence_id: str | None = None
    gis_versions: tuple[tuple[str, str], ...] = (
        ("shapely", shapely.__version__),
        ("GEOS", shapely.geos_version_string),
        ("pyproj", pyproj.__version__),
        ("PROJ", pyproj.proj_version_str),
    )
    source_geometry: Polygonal | None = None

    def __post_init__(self) -> None:
        if isinstance(self.area_km2, bool) or not isfinite(self.area_km2) or self.area_km2 < 0:
            raise ValueError("resolved area must be finite and nonnegative")
        if self.geometry is not None:
            polygon = validate_polygon(self.geometry)
            if self.geometry_sha256 != _geometry_digest(polygon, "EPSG:9473"):
                raise ValueError("working geometry digest mismatch")
        elif self.geometry_sha256 is not None:
            raise ValueError("a geometry digest requires polygon geometry")
        if self.source_geometry is not None:
            if self.source_kind not in ("geometry", "vector") or not self.source_crs_wkt:
                raise ValueError("source polygon requires a real catchment and source CRS")
            polygon = validate_polygon(self.source_geometry)
            if self.source_geometry_sha256 != _geometry_digest(polygon, self.source_crs_wkt):
                raise ValueError("source geometry digest mismatch")
        if self.source_kind in ("geometry", "vector"):
            if (
                self.geometry is None
                or self.area_method != "equal_area_9473_segmentized_v1"
                or self.area_km2 != self.footprint_area_km2
                or not self.source_crs_wkt
                or not self.source_geometry_sha256
                or self.sample_point is not None
                or self.representative is not None
            ):
                raise ValueError("inconsistent resolved polygon receipt")
        elif self.source_kind == "point_area":
            if (
                self.representative is None
                or self.sample_point is None
                or self.area_method != "declared_screening"
                or self.area_km2 != self.representative.area_km2
                or (self.geometry is None) != (self.representative.footprint is Footprint.POINT_SAMPLE)
            ):
                raise ValueError("inconsistent resolved point-area receipt")
        elif self.source_kind == "manual":
            if (
                self.geometry is not None
                or self.sample_point is not None
                or self.representative is not None
                or self.area_method != "declared_manual"
            ):
                raise ValueError("inconsistent resolved manual receipt")
        else:
            raise ValueError("unknown resolved catchment kind")

    @property
    def screening(self) -> bool:
        return self.source_kind == "point_area"

    @property
    def footprint_area_km2(self) -> float | None:
        return None if self.geometry is None else float(self.geometry.area) / 1_000_000


def validated_crs(crs: str | CRS) -> CRS:
    """Validate horizontal inputs; leave projection and datum operations to PROJ."""
    value = CRS.from_user_input(crs)
    axes = value.axis_info
    if len(axes) != 2 or not (value.is_projected or value.is_geographic):
        raise ValueError("CRS must be a two-dimensional projected or geographic CRS")
    geodetic = value.geodetic_crs
    if geodetic is None or not any(
        geodetic.equals(allowed, ignore_axis_order=True) for allowed in _SUPPORTED_GEODETIC_CRS
    ):
        raise ValueError("unsupported input datum: use GDA94, GDA2020 or WGS84 interchange")
    factors = [axis.unit_conversion_factor for axis in axes]
    if not all(isfinite(factor) and factor > 0 for factor in factors):
        raise ValueError("CRS must have known horizontal axis units")
    if not isclose(factors[0], factors[1], rel_tol=1e-12):
        raise ValueError("mixed horizontal axis units are unsupported")
    if value.is_geographic and not isclose(factors[0], pi / 180, rel_tol=1e-12):
        raise ValueError("geographic CRS must use degrees")
    return value


def validate_polygon(geometry: BaseGeometry) -> Polygonal:
    """Reject empty, nonpolygonal, nonfinite, invalid and non-2D geometry."""
    if not isinstance(geometry, (Polygon, MultiPolygon)):
        raise ValueError("catchment must be a Polygon or MultiPolygon")
    if geometry.is_empty or geometry.has_z or geometry.has_m:
        raise ValueError("catchment must be nonempty and strictly two-dimensional")
    if shapely.get_num_coordinates(geometry) > _MAX_COORDINATES:
        raise ValueError("catchment exceeds the supported coordinate budget")
    if not np.isfinite(shapely.get_coordinates(geometry)).all():
        raise ValueError("catchment coordinates must be finite")
    if not geometry.is_valid:
        raise ValueError(f"invalid catchment topology: {shapely.is_valid_reason(geometry)}")
    if not isfinite(geometry.area) or geometry.area <= 0:
        raise ValueError("catchment must have finite positive area")
    return geometry


def _apply_transform(geometry: BaseGeometry, transformer: Transformer) -> BaseGeometry:
    if isinstance(geometry, Point):
        x, y = transformer.transform(float(geometry.x), float(geometry.y), errcheck=True)
        return Point(x, y)

    def project(coords: NDArray[np.float64]) -> NDArray[np.float64]:
        x, y = transformer.transform(coords[:, 0], coords[:, 1], errcheck=True)
        return np.asarray(np.column_stack((x, y)), dtype=np.float64)

    return shapely.transform(geometry, project)


def _transform(geometry: BaseGeometry, source: CRS, target: CRS) -> BaseGeometry:
    if source == target:
        return geometry
    transformer = Transformer.from_crs(source, target, always_xy=True, allow_ballpark=False)
    return _apply_transform(geometry, transformer)


def _check_australian_domain(geometry: BaseGeometry, source: CRS) -> None:
    if source.is_geographic:
        original = shapely.get_coordinates(geometry)
        if (np.abs(original[:, 0]) > 180).any() or (np.abs(original[:, 1]) > 90).any():
            raise ValueError("geographic coordinates must be in longitude/latitude bounds")
    lonlat = _transform(geometry, source, _GEOGRAPHIC_CRS)
    coords = shapely.get_coordinates(lonlat)
    bounds = AREA_CRS.area_of_use
    if bounds is None:
        raise ValueError("area CRS has no known area of use")
    west, south, east, north = bounds.bounds
    if (
        not np.isfinite(coords).all()
        or (coords[:, 0] < west).any()
        or (coords[:, 0] > east).any()
        or (coords[:, 1] < south).any()
        or (coords[:, 1] > north).any()
    ):
        raise ValueError("geometry lies outside the supported Australian Albers geographic bounds")


def _segmentized(geometry: Polygonal, source: CRS) -> Polygonal:
    # Preserve source-CRS straight edges to a declared sampling resolution.
    step = 0.01 if source.is_geographic else 1_000 / source.axis_info[0].unit_conversion_factor
    if shapely.get_num_coordinates(geometry) + geometry.length / step > _MAX_COORDINATES:
        raise ValueError("catchment exceeds the supported segmentization budget")
    return validate_polygon(shapely.segmentize(geometry, step))


def reproject_polygon(geometry: Polygonal, source: str | CRS, target: str | CRS, *, densify: bool = False) -> Polygonal:
    """Project via PROJ; optionally apply the existing source-edge segmentization."""
    source_crs, target_crs = validated_crs(source), validated_crs(target)
    polygon = validate_polygon(geometry)
    if source_crs == target_crs:
        return polygon
    if densify:
        polygon = _segmentized(polygon, source_crs)
    return validate_polygon(_transform(polygon, source_crs, target_crs))


def local_equal_area_crs(origin: Point, geographic_crs: str | CRS) -> CRS:
    """A local metre-based LAEA frame on the supplied geographic datum."""
    source = validated_crs(geographic_crs)
    if not source.is_geographic:
        raise ValueError("local equal-area origin requires a geographic CRS")
    if origin.is_empty or origin.has_z or origin.has_m or not isfinite(origin.x) or not isfinite(origin.y):
        raise ValueError("local equal-area origin must be a finite 2D point")
    _check_australian_domain(origin, source)
    return ProjectedCRS(
        name=f"Local {source.name} LAEA",
        conversion=LambertAzimuthalEqualAreaConversion(
            latitude_natural_origin=origin.y, longitude_natural_origin=origin.x
        ),
        geodetic_crs=source,
    )


def to_area_polygon(geometry: BaseGeometry, crs: str | CRS) -> Polygonal:
    """Return validated geometry in EPSG:9473 using an explicit edge convention."""
    source = validated_crs(crs)
    polygon = validate_polygon(geometry)
    _check_australian_domain(polygon, source)
    if source == AREA_CRS:
        return polygon
    dense = _segmentized(polygon, source)
    _check_australian_domain(dense, source)
    return validate_polygon(_transform(dense, source, AREA_CRS))


def _geometry_digest(geometry: BaseGeometry, crs_identity: str) -> str:
    encoded = shapely.to_wkb(shapely.normalize(geometry), byte_order=1, output_dimension=2)
    return sha256(b"pmp-geometry-v1\0" + crs_identity.encode("utf-8") + b"\0" + encoded).hexdigest()


def resolve_geometry(geometry: BaseGeometry, crs: str | CRS) -> ResolvedCatchment:
    """Accept a Shapely polygon directly; source geometry is not repaired or simplified."""
    source = validated_crs(crs)
    polygon = validate_polygon(geometry)
    projected = to_area_polygon(polygon, source)
    source_wkt = source.to_wkt()
    return ResolvedCatchment(
        source_kind="geometry",
        area_km2=float(projected.area) / 1_000_000,
        area_method="equal_area_9473_segmentized_v1",
        geometry=projected,
        geometry_sha256=_geometry_digest(projected, "EPSG:9473"),
        source_geometry_sha256=_geometry_digest(polygon, source_wkt),
        source_crs_wkt=source_wkt,
        source_geometry=polygon,
    )


def _footprint(request: PointAreaCatchment, lonlat: Point) -> Polygonal:
    # Use the same GDA2020 datum as the resolved sample and working polygon.
    # A separate source-to-WGS84 path can shift the origin by metres.
    local_crs = local_equal_area_crs(lonlat, _GDA2020_CRS)
    ratio = request.aspect_ratio if request.aspect_ratio is not None else 1.0
    angle = radians(request.orientation_deg if request.orientation_deg is not None else 0.0)
    n = _FOOTPRINT_VERTICES
    # Correct for the area of the inscribed n-gon rather than using the ideal ellipse area.
    product = request.area_km2 * 1_000_000 / (n * sin(2 * pi / n) / 2)
    a = sqrt(product) * sqrt(ratio)
    b = sqrt(product) / sqrt(ratio)
    if not isfinite(a) or not isfinite(b) or b <= 0:
        raise ValueError("screening footprint dimensions are outside the numeric domain")
    vertices: list[tuple[float, float]] = []
    for i in range(n):
        t = 2 * pi * i / n
        major, minor = a * cos(t), b * sin(t)
        vertices.append((major * sin(angle) + minor * cos(angle), major * cos(angle) - minor * sin(angle)))
    return to_area_polygon(Polygon(vertices), local_crs)


def resolve_point_area(request: PointAreaCatchment) -> ResolvedCatchment:
    source = validated_crs(request.crs)
    point = Point(request.x, request.y)
    _check_australian_domain(point, source)
    sample = _transform(point, source, AREA_CRS)
    if not isinstance(sample, Point):
        raise ValueError("coordinate transformation did not return a point")
    if sample.is_empty or not isfinite(sample.x) or not isfinite(sample.y):
        raise ValueError("coordinate transformation returned an invalid point")
    geometry = None
    if request.footprint is not Footprint.POINT_SAMPLE:
        lonlat = _transform(sample, AREA_CRS, _GDA2020_CRS)
        if not isinstance(lonlat, Point):
            raise ValueError("coordinate transformation did not return a point")
        geometry = _footprint(request, lonlat)
        if not geometry.covers(sample):
            raise ValueError("screening footprint does not contain its representative point")
    return ResolvedCatchment(
        source_kind="point_area",
        area_km2=request.area_km2,
        area_method="declared_screening",
        geometry=geometry,
        geometry_sha256=None if geometry is None else _geometry_digest(geometry, "EPSG:9473"),
        source_crs_wkt=source.to_wkt(),
        sample_point=sample,
        representative=request,
    )


def resolve_catchment(request: CatchmentInput, *, manual_evidence_id: str | None = None) -> ResolvedCatchment:
    """Resolve WP02 inputs without altering their submitted representation."""
    if manual_evidence_id is not None and not isinstance(request, ManualCatchment):
        raise ValueError("manual_evidence_id is only valid for manual area")
    if isinstance(request, GeometryCatchment):
        return resolve_geometry(shapely.from_wkt(request.wkt), request.crs)
    if isinstance(request, PointAreaCatchment):
        return resolve_point_area(request)
    if isinstance(request, ManualCatchment):
        if manual_evidence_id is not None and not manual_evidence_id.strip():
            raise ValueError("manual evidence ID must be nonblank")
        return ResolvedCatchment(
            source_kind="manual",
            area_km2=request.area_km2,
            area_method="declared_manual",
            manual_evidence_id=manual_evidence_id,
        )
    _require_vector(request)
    from pmp_toolkit.gis.vector import resolve_vector

    return resolve_vector(request)


def _require_vector(request: object) -> None:
    if type(request) is not VectorCatchment:
        raise ValueError("unsupported catchment input")


def validate_partition(
    parent: ResolvedCatchment,
    children: tuple[tuple[str, ResolvedCatchment], ...],
    *,
    complete: bool = True,
) -> None:
    """Require unique IDs, covered non-overlapping interiors and optionally full coverage."""
    if parent.screening or parent.geometry is None or not children:
        raise ValueError("a partition requires a real parent polygon and at least one child")
    polygons: list[tuple[str, Polygonal]] = []
    for identifier, child in children:
        if child.screening or child.geometry is None:
            raise ValueError("each real child polygon must be covered by the parent")
        polygons.append((identifier, child.geometry))
    validate_polygon_partition(parent.geometry, tuple(polygons), complete=complete)


def validate_polygon_partition(
    parent: Polygonal,
    children: tuple[tuple[str, Polygonal], ...],
    *,
    complete: bool = True,
) -> None:
    """Validate a partition in one explicit common coordinate space."""
    parent = validate_polygon(parent)
    if not children:
        raise ValueError("a partition requires a real parent polygon and at least one child")
    ids: set[str] = set()
    polygons: list[Polygonal] = []
    for identifier, child in children:
        if not identifier.strip() or identifier in ids:
            raise ValueError("partition identifiers must be unique and nonblank")
        ids.add(identifier)
        child = validate_polygon(child)
        if not parent.covers(child):
            raise ValueError("each real child polygon must be covered by the parent")
        if any(existing.intersection(child).area > 0 for existing in polygons):
            raise ValueError("partition child interiors overlap")
        polygons.append(child)
    if complete and not parent.equals(shapely.union_all(polygons)):
        raise ValueError("partition does not cover the parent exactly")


def resolve_selected_polygons(
    polygons: tuple[Polygonal, ...],
    crs: str | CRS,
    *,
    source_files: tuple[FileIdentity, ...],
    layer: str,
    id_field: str | None,
    feature_ids: tuple[str, ...],
) -> ResolvedCatchment:
    """Combine explicitly selected, nonoverlapping features and retain their identity."""
    if not polygons:
        raise ValueError("no catchment features selected")
    for i, polygon in enumerate(polygons):
        validate_polygon(polygon)
        if any(other.intersection(polygon).area > 0 for other in polygons[:i]):
            raise ValueError("selected catchment feature interiors overlap")
    first, *rest = polygons
    merged = validate_polygon(shapely.union_all(polygons)) if rest else first
    return replace(
        resolve_geometry(merged, crs),
        source_kind="vector",
        source_files=source_files,
        layer=layer,
        id_field=id_field,
        feature_ids=feature_ids,
    )
