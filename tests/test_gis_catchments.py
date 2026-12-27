"""Synthetic geometry, CRS, identity and catchment-adapter cases."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
import csv
from dataclasses import replace
from hashlib import sha256
from io import StringIO
from pathlib import Path

import numpy as np
import pytest
import shapely
from pyogrio.raw import write
from pyproj import CRS, Geod, Transformer
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

from pmp_toolkit.core.models import Footprint, GeometryCatchment, ManualCatchment, PointAreaCatchment, VectorCatchment
from pmp_toolkit.core.units import Quantity
from pmp_toolkit.gis.batch import read_catchment_batch, read_point_batch
from pmp_toolkit.gis.catchments import (
    AREA_CRS,
    resolve_catchment,
    resolve_geometry,
    resolve_point_area,
    validate_partition,
)
from pmp_toolkit.gis.vector import VectorBatch

X, Y = 1_147_000, -4_213_000


def test_equal_area_hole_multipart_and_digest() -> None:
    outer = box(X, Y, X + 2000, Y + 1000)
    hole = box(X + 500, Y + 200, X + 1000, Y + 700)
    polygon = Polygon(outer.exterior.coords, [hole.exterior.coords])
    second = box(X + 3000, Y, X + 3500, Y + 1000)
    combined = MultiPolygon([polygon, second])
    result = resolve_geometry(combined, AREA_CRS)
    assert result.area_km2 == pytest.approx(2.25)
    assert result.footprint_area_km2 == pytest.approx(2.25)
    assert result.geometry is not None
    assert result.geometry.equals(combined)
    assert result.geometry_sha256 == resolve_geometry(MultiPolygon([second, polygon]), AREA_CRS).geometry_sha256
    assert result.geometry_sha256 != resolve_geometry(outer, AREA_CRS).geometry_sha256
    assert result.source_crs_wkt
    assert not result.screening


def test_geographic_area_against_independent_geodesic_boundary() -> None:
    polygon = box(145.0, -38.0, 145.02, -37.98)
    result = resolve_geometry(polygon, "EPSG:7844")
    # Independent geodesic area on densely sampled straight longitude/latitude edges.
    dense = shapely.segmentize(polygon, 0.0001)
    reference, _ = Geod(ellps="GRS80").geometry_area_perimeter(dense)
    assert result.area_km2 == pytest.approx(abs(reference) / 1_000_000, rel=2e-6)
    from_wkt = resolve_catchment(GeometryCatchment(polygon.wkt, "EPSG:7844"))
    assert result.geometry_sha256 == from_wkt.geometry_sha256


@pytest.mark.parametrize(
    ("crs", "x", "y"),
    [
        ("EPSG:7844", 145.0, -38.0),
        ("EPSG:7855", 324396.629207, 5792297.632638),
        ("EPSG:9473", 1147633.143149, -4212901.007179),
    ],
)
@pytest.mark.parametrize(("value", "unit"), [(2500, "ha"), (25, "km²"), (25_000_000, "m2")])
def test_quantity_area_across_crs(crs: str, x: float, y: float, value: int, unit: str) -> None:
    """Same GDA2020 point in lon/lat, MGA zone 55 and Australian Albers."""
    request = PointAreaCatchment.from_quantity(x, y, crs, Quantity(value, unit), footprint=Footprint.CIRCLE)
    result = resolve_point_area(request)
    assert result.screening
    assert result.area_km2 == 25
    assert result.footprint_area_km2 == pytest.approx(25, rel=1e-5)
    assert result.sample_point is not None
    # Fixed projected control, with 1 mm allowance for same-datum projection roundoff.
    assert result.sample_point.x == pytest.approx(1147633.143149, abs=0.001)
    assert result.sample_point.y == pytest.approx(-4212901.007179, abs=0.001)


def test_crs_axis_and_units() -> None:
    x, y = Transformer.from_crs(4283, 28355, always_xy=True).transform(145, -38)
    result = resolve_point_area(PointAreaCatchment(x, y, "EPSG:28355", 10))
    reference = resolve_point_area(PointAreaCatchment(145, -38, "EPSG:4283", 10))
    assert result.sample_point is not None
    assert reference.sample_point is not None
    # Datum-transform accuracy is not asserted below the metre scale.
    assert result.sample_point.distance(reference.sample_point) < 5


@pytest.mark.parametrize(
    "wkt",
    [
        "POLYGON EMPTY",
        "POINT (145 -38)",
        "POLYGON ((145 -38, 145.01 -37.99, 145.01 -38, 145 -37.99, 145 -38))",
        "POLYGON Z ((145 -38 0, 145.01 -38 0, 145.01 -37.99 0, 145 -38 0))",
        "POLYGON M ((145 -38 0, 145.01 -38 0, 145.01 -37.99 0, 145 -38 0))",
    ],
)
def test_invalid_geometry_rejected(wkt: str) -> None:
    with pytest.raises(ValueError):
        resolve_catchment(GeometryCatchment(wkt, "EPSG:7844"))


@pytest.mark.parametrize("crs", ["EPSG:4978", "EPSG:4979", "EPSG:5703"])
def test_unsupported_crs_rejected(crs: str) -> None:
    with pytest.raises(ValueError):
        resolve_geometry(box(145, -38, 145.01, -37.99), crs)


@pytest.mark.parametrize("x,y", [(-38, 145), (505, -38), (0, 0)])
def test_bad_coordinate_domain(x: float, y: float) -> None:
    with pytest.raises(ValueError):
        resolve_point_area(PointAreaCatchment(x, y, "EPSG:7844", 1))


def test_point_and_manual_not_polygon() -> None:
    point = resolve_point_area(PointAreaCatchment(145, -38, "EPSG:7844", 0))
    assert point.screening and point.geometry is None and point.sample_point is not None
    assert point.area_km2 == 0
    manual = resolve_catchment(ManualCatchment(10), manual_evidence_id="declared")
    assert manual.geometry is None and manual.sample_point is None
    assert manual.area_method == "declared_manual"
    assert manual.manual_evidence_id == "declared"


@pytest.mark.parametrize(
    "point_input",
    [
        PointAreaCatchment(145, -38, "EPSG:7844", 100, footprint=Footprint.CIRCLE),
        PointAreaCatchment(145, -38, "EPSG:7844", 100, footprint=Footprint.ELLIPSE, aspect_ratio=4, orientation_deg=30),
    ],
    ids=["circle", "ellipse"],
)
def test_explicit_approximate_footprints(point_input: PointAreaCatchment) -> None:
    result = resolve_point_area(point_input)
    assert result.screening and result.representative == point_input
    assert result.geometry is not None
    assert result.footprint_area_km2 == pytest.approx(100, rel=1e-5)
    assert result.geometry_sha256
    assert result.area_method == "declared_screening"


def test_partition_requires_identity_containment_and_no_overlap() -> None:
    parent = resolve_geometry(box(X, Y, X + 2000, Y + 1000), AREA_CRS)
    left = resolve_geometry(box(X, Y, X + 1000, Y + 1000), AREA_CRS)
    right = resolve_geometry(box(X + 1000, Y, X + 2000, Y + 1000), AREA_CRS)
    validate_partition(parent, (("left", left), ("right", right)))
    with pytest.raises(ValueError, match="identifiers"):
        validate_partition(parent, (("left", left), ("left", right)))
    with pytest.raises(ValueError, match="overlap"):
        validate_partition(parent, (("left", left), ("parent", parent)))
    with pytest.raises(ValueError, match="cover the parent"):
        validate_partition(parent, (("left", left),))
    validate_partition(parent, (("left", left),), complete=False)


def _write_vector(
    path: Path, driver: str, polygons: list[BaseGeometry], ids: list[str], layer: str | None = None
) -> None:
    write(
        path,
        np.array([shapely.to_wkb(polygon) for polygon in polygons], dtype=object),
        [np.array(ids, dtype=object)],
        ["cid"],
        layer=layer,
        driver=driver,
        geometry_type="Polygon",
        crs="EPSG:9473" if driver != "GeoJSON" else "EPSG:4326",
    )


@pytest.mark.parametrize("extension,driver", [("gpkg", "GPKG"), ("shp", "ESRI Shapefile"), ("geojson", "GeoJSON")])
def test_vector_file_identity_and_explicit_selection(tmp_path: Path, extension: str, driver: str) -> None:
    path = tmp_path / f"catchments.{extension}"
    if extension == "geojson":
        polygons: list[BaseGeometry] = [box(145, -38, 145.01, -37.99), box(145.02, -38, 145.03, -37.99)]
    else:
        polygons = [box(X, Y, X + 1000, Y + 1000), box(X + 2000, Y, X + 3000, Y + 1000)]
    _write_vector(path, driver, polygons, ["A", "B"])
    with pytest.raises(ValueError, match="explicit feature IDs"):
        resolve_catchment(VectorCatchment(str(path)))
    result = resolve_catchment(VectorCatchment(str(path), id_field="cid", feature_ids=("B", "A")))
    assert result.feature_ids == ("B", "A")
    assert result.layer == "catchments"
    assert result.id_field == "cid"
    assert result.geometry is not None and result.geometry.geom_type == "MultiPolygon"
    assert len(result.source_files) >= (4 if extension == "shp" else 1)
    assert all(len(item.sha256) == 64 for item in result.source_files)
    with pytest.raises(ValueError, match="do not exist"):
        resolve_catchment(VectorCatchment(str(path), id_field="cid", feature_ids=("missing",)))
    if extension != "geojson":
        assert result.area_km2 == pytest.approx(2.0)


def test_vector_batch_preserves_isolation_and_rejects_changed_sidecar(tmp_path: Path) -> None:
    path = tmp_path / "sites.shp"
    invalid = Polygon([(X, Y), (X + 100, Y + 100), (X + 100, Y), (X, Y + 100), (X, Y)])
    _write_vector(path, "ESRI Shapefile", [invalid, box(X, Y, X + 100, Y + 100)], ["bad", "001"])
    source = VectorCatchment(str(path), id_field="cid")
    batch = VectorBatch(source)
    with pytest.raises(ValueError):
        batch.resolve(replace(source, feature_ids=("bad",)))
    with pytest.raises(ValueError, match="prepared source"):
        batch.resolve(replace(source, layer="another"))
    selected = replace(source, feature_ids=("001",))
    assert batch.resolve(selected) == resolve_catchment(selected)
    path.with_suffix(".cpg").write_text("changed", encoding="ascii")
    with pytest.raises(ValueError, match="changed during resolution"):
        batch.verify()


def test_vector_multilayer_and_missing_crs(tmp_path: Path) -> None:
    path = tmp_path / "layers.gpkg"
    polygon = box(X, Y, X + 1000, Y + 1000)
    _write_vector(path, "GPKG", [polygon], ["A"], "first")
    _write_vector(path, "GPKG", [polygon], ["B"], "second")
    with pytest.raises(ValueError, match="explicit layer"):
        resolve_catchment(VectorCatchment(str(path)))
    assert resolve_catchment(VectorCatchment(str(path), layer="second", id_field="cid")).feature_ids == ("B",)
    shape = tmp_path / "missing.shp"
    _write_vector(shape, "ESRI Shapefile", [polygon], ["A"])
    shape.with_suffix(".prj").unlink()
    with pytest.raises(ValueError, match="PRJ"):
        resolve_catchment(VectorCatchment(str(shape)))


def test_vector_duplicate_ids(tmp_path: Path) -> None:
    path = tmp_path / "duplicate.gpkg"
    _write_vector(path, "GPKG", [box(X, Y, X + 100, Y + 100), box(X + 200, Y, X + 300, Y + 100)], ["A", "A"])
    with pytest.raises(ValueError, match="duplicates"):
        resolve_catchment(VectorCatchment(str(path), id_field="cid", feature_ids=("A",)))


def test_point_batch() -> None:
    rows = ["id,x,y,crs,area_km2", "A,145,-38,EPSG:7844,10", "B,144,-37,EPSG:7844,0"]
    batch = read_point_batch(rows)
    assert tuple(identifier for identifier, _ in batch) == ("A", "B")
    assert resolve_point_area(batch[0][1]).screening
    with pytest.raises(ValueError, match="duplicate"):
        read_point_batch([*rows, rows[1]])
    with pytest.raises(ValueError, match="invalid screening input"):
        read_point_batch([rows[0], "C,145,-38,EPSG:7844,nan"])


def test_mixed_catchment_batch() -> None:
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["id", "kind", "path", "id_field", "feature_ids", "wkt", "crs", "x", "y", "area_km2"])
    writer.writerow(["a", "vector", "catch.gpkg", "cid", '["A","B"]', "", "", "", "", ""])
    writer.writerow(
        ["b", "geometry", "", "", "", "POLYGON ((145 -38,145.01 -38,145.01 -37.99,145 -38))", "EPSG:7844", "", "", ""]
    )
    writer.writerow(["c", "point_area", "", "", "", "", "EPSG:7844", "145", "-38", "10"])
    writer.writerow(["d", "manual", "", "", "", "", "", "", "", "1"])
    stream.seek(0)
    result = read_catchment_batch(stream)
    assert tuple(item.identifier for item in result) == ("a", "b", "c", "d")
    assert result[0].catchment == VectorCatchment("catch.gpkg", id_field="cid", feature_ids=("A", "B"))
    assert resolve_catchment(result[1].catchment).geometry is not None
    assert resolve_catchment(result[2].catchment).screening
    assert resolve_catchment(result[3].catchment).area_km2 == 1
    with pytest.raises(ValueError, match="different catchment kind"):
        read_catchment_batch(["id,kind,path,area_km2", "a,manual,catch.gpkg,1"])
    with pytest.raises(ValueError, match="unique known headers"):
        read_catchment_batch(["id,kind,id", "a,manual,a"])


def test_thin_polygon_area() -> None:
    strip = box(X, Y, X + 2000, Y + 0.01)
    assert resolve_geometry(strip, AREA_CRS).area_km2 == pytest.approx(0.00002, rel=1e-7)


@pytest.mark.parametrize("crs", [4283, 7844, 28355, 7855, 3577, 9473])
def test_small_footprint_contains_resolved_sample_across_datums(crs: int) -> None:
    source = CRS.from_epsg(crs)
    x, y = Transformer.from_crs(7844, source, always_xy=True, allow_ballpark=False).transform(145, -38, errcheck=True)
    request = PointAreaCatchment(x, y, f"EPSG:{crs}", 0.000001, footprint=Footprint.CIRCLE)
    result = resolve_point_area(request)
    assert result.geometry is not None
    assert result.sample_point is not None
    assert result.geometry.covers(result.sample_point)
    assert result.footprint_area_km2 == pytest.approx(request.area_km2, rel=1e-5)


@pytest.mark.parametrize("crs", ["EPSG:4202", "EPSG:4203", "EPSG:20250", "EPSG:4269"])
def test_unsupported_input_datum_rejected_without_conversion(crs: str) -> None:
    with pytest.raises(ValueError, match="unsupported input datum"):
        resolve_point_area(PointAreaCatchment(145, -38, crs, 1))
    with pytest.raises(ValueError, match="unsupported input datum"):
        resolve_geometry(box(145, -38, 145.01, -37.99), crs)


@pytest.mark.parametrize("epsg", [4283, 7844, 28355, 7855, 3577, 9473])
def test_supported_crs_wkt_not_dependent_on_epsg_string(epsg: int) -> None:
    source = CRS.from_epsg(epsg)
    x, y = Transformer.from_crs(7844, source, always_xy=True, allow_ballpark=False).transform(145, -38, errcheck=True)
    explicit = resolve_point_area(PointAreaCatchment(x, y, f"EPSG:{epsg}", 1))
    wkt = resolve_point_area(PointAreaCatchment(x, y, source.to_wkt(), 1))
    assert explicit.sample_point is not None
    assert wkt.sample_point is not None
    assert explicit.sample_point.distance(wkt.sample_point) < 1e-6


def test_shapefile_sidecar_identity_tracks_encoding_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "catchments.shp"
    _write_vector(path, "ESRI Shapefile", [box(X, Y, X + 1000, Y + 1000)], ["A"])
    request = VectorCatchment(str(path), id_field="cid")
    before = resolve_catchment(request)
    expected = {member.name: sha256(member.read_bytes()).hexdigest() for member in tmp_path.iterdir()}
    assert {item.name: item.sha256 for item in before.source_files} == expected
    # Change an encoding sidecar without changing this ASCII feature ID or geometry.
    path.with_suffix(".cpg").write_text("CP1252", encoding="ascii")
    after = resolve_catchment(request)
    assert after.source_files != before.source_files
    assert after.geometry_sha256 == before.geometry_sha256
    assert after.source_geometry_sha256 == before.source_geometry_sha256
    assert after.feature_ids == before.feature_ids == ("A",)
    changed = {item.name: item.sha256 for item in after.source_files}
    assert {name for name in expected if expected[name] != changed[name]} == {"catchments.cpg"}


def test_regional_geographic_segmentization_against_dense_geodesic_area() -> None:
    polygon = box(116, -24, 120, -21)
    dense = shapely.segmentize(polygon, 0.001)
    reference, _ = Geod(ellps="GRS80").geometry_area_perimeter(dense)
    resolved = resolve_geometry(polygon, "EPSG:7844")
    # Regression bound for this synthetic geometry, not a general area guarantee.
    assert resolved.area_km2 == pytest.approx(abs(reference) / 1_000_000, rel=5e-8)
