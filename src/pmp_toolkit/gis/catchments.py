"""Resolve catchment identity and area without inferring a surveyed boundary."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from bisect import bisect_left
from dataclasses import dataclass, replace
from hashlib import sha256
from math import cos, isclose, isfinite, pi, radians, sin, sqrt
from typing import Literal

import numpy as np
import pyproj
import pyproj.network
import shapely
from numpy.typing import NDArray
from pyproj import CRS, Transformer
from pyproj.crs import ProjectedCRS
from pyproj.crs.coordinate_operation import LambertAzimuthalEqualAreaConversion
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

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
    """File metadata used to detect changes during catchment processing."""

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
        """Whether the geometry represents a screening input."""
        return self.source_kind == "point_area"

    @property
    def footprint_area_km2(self) -> float | None:
        """Area of the represented footprint in square kilometres."""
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


def require_offline() -> None:
    """Refuse a network-enabled projection environment without modifying the caller's settings."""
    if pyproj.network.is_network_enabled():  # pyright: ignore[reportPrivateImportUsage]
        raise ValueError("Disable PROJ network access before offline GIS processing")


def offline_transformer(source: CRS, target: CRS) -> Transformer:
    """Check the current PROJ context before selecting any coordinate operation."""
    require_offline()
    return Transformer.from_crs(source, target, always_xy=True, allow_ballpark=False)


def apply_transform(geometry: BaseGeometry, transformer: Transformer) -> BaseGeometry:
    """Apply the coordinate operation to the supplied geometry."""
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
    transformer = offline_transformer(source, target)
    return apply_transform(geometry, transformer)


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


_Coordinate = tuple[float, float]
_Edge = tuple[_Coordinate, _Coordinate]


def _coordinates(line: BaseGeometry) -> tuple[_Coordinate, ...]:
    return tuple((float(x), float(y)) for x, y in shapely.get_coordinates(line))


def _edge_key(start: _Coordinate, end: _Coordinate) -> _Edge:
    return (start, end) if start < end else (end, start)


def _polygon_rings(polygon: Polygonal) -> tuple[BaseGeometry, ...]:
    parts = (polygon,) if isinstance(polygon, Polygon) else tuple(polygon.geoms)
    return tuple(ring for part in parts for ring in (part.exterior, *part.interiors))


@dataclass(slots=True)
class _PartitionBoundaryEdge:
    """One original parent edge and its canonical projected sampling."""

    line: LineString
    source: tuple[_Coordinate, ...]
    projected: tuple[_Coordinate, ...]
    junctions: set[_Coordinate]

    def parameter(self, point: _Coordinate) -> float:
        start, end = self.source[0], self.source[-1]
        axis = 0 if abs(end[0] - start[0]) >= abs(end[1] - start[1]) else 1
        return (point[axis] - start[axis]) / (end[axis] - start[axis])

    def noded_samples(self) -> tuple[tuple[float, _Coordinate], ...]:
        # Interpolate only on an existing canonical projected chord. Evaluating
        # PROJ again at a new junction would change the parent's curved-edge
        # approximation, and therefore its previously calculated rainfall.
        parameters = tuple(self.parameter(point) for point in self.source)
        samples = dict(zip(parameters, self.projected, strict=True))
        for junction in self.junctions:
            position = self.parameter(junction)
            if position in samples:
                continue
            index = bisect_left(parameters, position)
            if index == 0 or index == len(parameters):
                raise ValueError("partition boundary junction is outside its parent edge")
            fraction = (position - parameters[index - 1]) / (parameters[index] - parameters[index - 1])
            start, end = self.projected[index - 1], self.projected[index]
            samples[position] = (
                start[0] + fraction * (end[0] - start[0]),
                start[1] + fraction * (end[1] - start[1]),
            )
        return tuple(sorted(samples.items()))


def _partition_ring(ring: BaseGeometry, paths: dict[_Edge, tuple[_Coordinate, ...]]) -> tuple[_Coordinate, ...]:
    coordinates = _coordinates(ring)
    result: list[_Coordinate] = []
    for start, end in zip(coordinates, coordinates[1:]):
        if start == end:
            continue
        path = paths[_edge_key(start, end)]
        if start > end:
            path = tuple(reversed(path))
        result.extend(path[:-1])
    if not result:
        raise ValueError("partition ring has no edges")
    return (*result, result[0])


def _partition_polygon(polygon: Polygonal, paths: dict[_Edge, tuple[_Coordinate, ...]]) -> Polygonal:
    parts = (polygon,) if isinstance(polygon, Polygon) else tuple(polygon.geoms)
    projected = tuple(
        Polygon(_partition_ring(part.exterior, paths), [_partition_ring(ring, paths) for ring in part.interiors])
        for part in parts
    )
    return validate_polygon(projected[0] if len(projected) == 1 else MultiPolygon(projected))


def reproject_polygon_partition(
    parent: Polygonal,
    children: tuple[tuple[str, Polygonal], ...],
    source: str | CRS,
    target: str | CRS,
) -> tuple[tuple[str, Polygonal], ...]:
    """Project an exact source partition through one shared boundary network.

    All input polygons must use the same source CRS. Gaps, overlaps and
    containment errors are refused in that CRS, before any projection.
    Original parent edges retain exactly the sampling used by
    ``reproject_polygon(..., densify=True)``. New child junctions on those
    edges interpolate along the existing projected chords; interior shared
    edges are noded, sampled and projected once, in a canonical direction.

    Target topology is checked exactly against the parent with those same
    junctions inserted. Binary64 insertion on a chord need not pass exact
    collinearity against its unsegmented counterpart, so this helper does
    not replace the canonical parent or use a geometry tolerance. Callers
    retain their original parent calculation and check numerical area and
    volume closure when integrating the returned children.
    """
    source_crs, target_crs = validated_crs(source), validated_crs(target)
    validate_polygon_partition(parent, children)
    if source_crs == target_crs:
        return children
    polygons = (parent, *(child for _, child in children))
    if sum(shapely.get_num_coordinates(polygon) for polygon in polygons) > _MAX_COORDINATES:
        raise ValueError("partition exceeds the supported coordinate budget")
    network = shapely.union_all([polygon.boundary for polygon in polygons])
    step = 0.01 if source_crs.is_geographic else 1_000 / source_crs.axis_info[0].unit_conversion_factor
    if shapely.get_num_coordinates(network) + network.length / step > _MAX_COORDINATES:
        raise ValueError("partition exceeds the supported segmentization budget")
    transformer = offline_transformer(source_crs, target_crs)
    boundaries: list[_PartitionBoundaryEdge] = []
    for ring in _polygon_rings(parent):
        coordinates = _coordinates(ring)
        for start, end in zip(coordinates, coordinates[1:]):
            if start == end:
                continue
            line = LineString((start, end))
            dense = shapely.segmentize(line, step)
            boundaries.append(
                _PartitionBoundaryEdge(
                    line, _coordinates(dense), _coordinates(apply_transform(dense, transformer)), set()
                )
            )
    boundary_index = STRtree([boundary.line for boundary in boundaries])
    atoms: set[_Edge] = set()
    for line in shapely.get_parts(network):
        coordinates = _coordinates(line)
        atoms.update(_edge_key(start, end) for start, end in zip(coordinates, coordinates[1:]) if start != end)
    boundary_atoms: dict[_Edge, int] = {}
    for atom in atoms:
        line = LineString(atom)
        for index in boundary_index.query(line):
            boundary = boundaries[int(index)]
            if boundary.line.covers(line):
                boundary.junctions.update(atom)
                boundary_atoms[atom] = int(index)
                break
    samples = tuple(boundary.noded_samples() for boundary in boundaries)
    boundary_nodes: dict[_Coordinate, _Coordinate] = {}
    parent_paths: dict[_Edge, tuple[_Coordinate, ...]] = {}
    for boundary, sampled in zip(boundaries, samples, strict=True):
        by_parameter = dict(sampled)
        for junction in boundary.junctions:
            projected = by_parameter[boundary.parameter(junction)]
            if junction in boundary_nodes and boundary_nodes[junction] != projected:
                raise ValueError("inconsistent projected parent boundary junction")
            boundary_nodes[junction] = projected
        start, end = boundary.source[0], boundary.source[-1]
        path = tuple(point for _, point in sampled)
        parent_paths[_edge_key(start, end)] = path if start < end else tuple(reversed(path))
    paths: dict[_Edge, tuple[_Coordinate, ...]] = {}
    projected_coordinate_count = 0
    for atom in sorted(atoms):
        start, end = atom
        if atom in boundary_atoms:
            index = boundary_atoms[atom]
            boundary = boundaries[index]
            first, last = boundary.parameter(start), boundary.parameter(end)
            lower, upper = min(first, last), max(first, last)
            path = tuple(point for position, point in samples[index] if lower <= position <= upper)
            paths[atom] = path if first < last else tuple(reversed(path))
        else:
            dense = shapely.segmentize(LineString(atom), step)
            projected = _coordinates(apply_transform(dense, transformer))
            paths[atom] = (
                boundary_nodes.get(start, projected[0]),
                *projected[1:-1],
                boundary_nodes.get(end, projected[-1]),
            )
        projected_coordinate_count += len(paths[atom])
        if projected_coordinate_count > _MAX_COORDINATES:
            raise ValueError("projected partition exceeds the supported coordinate budget")
    target_parent = _partition_polygon(parent, parent_paths)
    owned: list[list[Polygonal]] = [[] for _ in children]
    projected_faces: list[tuple[str, Polygonal]] = []
    for face in shapely.get_parts(shapely.polygonize(shapely.get_parts(network))):
        point = face.representative_point()
        if not parent.covers(point):
            continue
        owners = [index for index, (_, child) in enumerate(children) if child.covers(point)]
        if len(owners) != 1 or not children[owners[0]][1].covers(face):
            raise ValueError("partition face has no unique source child")
        projected_face = _partition_polygon(validate_polygon(face), paths)
        projected_faces.append((str(len(projected_faces)), projected_face))
        owned[owners[0]].append(projected_face)
    # Check every face before unions can erase an overlap between faces owned
    # by the same child. Projection must preserve the whole source topology.
    validate_polygon_partition(target_parent, tuple(projected_faces))
    projected_children = tuple(
        (identifier, validate_polygon(shapely.union_all(parts)))
        for (identifier, _), parts in zip(children, owned, strict=True)
    )
    validate_polygon_partition(target_parent, projected_children)
    return projected_children


def local_equal_area_crs(origin: Point, geographic_crs: str | CRS) -> CRS:
    """Create a local metre-based LAEA frame on the supplied geographic datum."""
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
    """Construct a screening representation from a coordinate and supplied area."""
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
