"""Read local catchment vector files; never read original BoM reference assets."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from hashlib import file_digest
from numbers import Integral
from pathlib import Path
from warnings import catch_warnings, simplefilter

import pyogrio
import shapely
from pyogrio.raw import read

from pmp_toolkit.core.models import VectorCatchment
from pmp_toolkit.gis.catchments import (
    FileIdentity,
    Polygonal,
    ResolvedCatchment,
    resolve_selected_polygons,
    validate_polygon,
)

_VECTOR_DRIVERS = {
    ".gpkg": "GPKG",
    ".shp": "ESRI Shapefile",
    ".geojson": "GeoJSON",
    ".json": "GeoJSON",
}
_SHAPE_REQUIRED = {".shp", ".shx", ".dbf", ".prj"}
_SHAPE_OPTIONAL = {".cpg", ".qix", ".sbn", ".sbx", ".idm", ".ind", ".ain", ".aih", ".shp.xml"}


def _identities(path: Path) -> tuple[FileIdentity, ...]:
    if path.suffix.lower() == ".shp":
        members: dict[str, Path] = {}
        for candidate in path.parent.iterdir():
            if not candidate.name.lower().startswith(path.stem.lower() + "."):
                continue
            extension = candidate.name[len(path.stem) :].lower()
            if extension in _SHAPE_REQUIRED | _SHAPE_OPTIONAL:
                if extension in members:
                    raise ValueError("ambiguous case-insensitive Shapefile sidecars")
                members[extension] = candidate
        if not _SHAPE_REQUIRED <= members.keys():
            raise ValueError("Shapefile requires SHP, SHX, DBF and PRJ files")
        paths = list(members.values())
    else:
        if path.suffix.lower() == ".gpkg" and any(
            path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")
        ):
            raise ValueError("GeoPackage must be a closed, stable snapshot without SQLite sidecars")
        paths = [path]
    identities: list[FileIdentity] = []
    for member in sorted(paths, key=lambda item: item.name):
        if not member.is_file() or member.is_symlink():
            raise ValueError("vector source components must be regular local files")
        with member.open("rb") as stream:
            identities.append(FileIdentity(member.name, file_digest(stream, "sha256").hexdigest()))
    return tuple(identities)


def _feature_id(value: object) -> str:
    if isinstance(value, str) and value.strip():
        return value
    if isinstance(value, bool):
        raise ValueError("boolean feature IDs are not supported")
    if isinstance(value, Integral):
        return str(value)
    raise ValueError("feature IDs must be nonblank text or integers")


def resolve_vector(request: VectorCatchment) -> ResolvedCatchment:
    path = Path(request.path)
    if path.suffix.lower() not in _VECTOR_DRIVERS or not path.is_file():
        raise ValueError("expected a local GeoPackage, Shapefile or GeoJSON file")
    before = _identities(path)
    # Treat driver warnings (e.g. unsupported measured geometry) as input failures,
    # not silent geometry normalization.
    with catch_warnings():
        simplefilter("error")
        layers = [str(row[0]) for row in pyogrio.list_layers(path)]
        layer = request.layer
        if layer is None:
            if len(layers) != 1:
                raise ValueError("an explicit layer is required for multi-layer sources")
            layer = layers[0]
        if layer not in layers:
            raise ValueError("requested vector layer does not exist")
        info = pyogrio.read_info(path, layer=layer)
        if info["driver"] != _VECTOR_DRIVERS[path.suffix.lower()]:
            raise ValueError("vector driver does not match the supplied format")
        accepted_types = {"Polygon", "MultiPolygon"}
        if info["driver"] == "GeoJSON":
            accepted_types.add("Unknown")  # GeoJSON can mix Polygon and MultiPolygon; validate each feature.
        if info["geometry_type"] not in accepted_types:
            raise ValueError("vector layer must declare a two-dimensional polygonal geometry type")
        if request.id_field is not None and request.id_field not in info["fields"]:
            raise ValueError("requested feature ID field does not exist")
        columns = [] if request.id_field is None else [request.id_field]
        meta, fids, geometries, fields = read(path, layer=layer, columns=columns, force_2d=False, return_fids=True)
    crs = meta["crs"]
    if not isinstance(crs, str) or not crs:
        raise ValueError("vector source must have a known CRS")
    if geometries is None or fids is None or len(geometries) == 0:
        raise ValueError("vector layer contains no catchment geometries")
    if request.id_field is None:
        ids = tuple(str(fid) for fid in fids)
    else:
        ids = tuple(_feature_id(value) for value in fields[0])
    if len(set(ids)) != len(ids):
        raise ValueError("feature ID field contains duplicates")
    if request.feature_ids:
        if not set(request.feature_ids) <= set(ids):
            raise ValueError("one or more requested feature IDs do not exist")
        selected = request.feature_ids
    else:
        if len(ids) != 1:
            raise ValueError("multiple features require explicit feature IDs")
        selected = ids
    by_id = dict(zip(ids, geometries, strict=True))
    polygons: list[Polygonal] = []
    for identifier in selected:
        wkb = by_id[identifier]
        if not isinstance(wkb, bytes):
            raise ValueError("selected feature has no polygon geometry")
        polygons.append(validate_polygon(shapely.from_wkb(wkb)))
    if _identities(path) != before:
        raise ValueError("vector source changed during resolution")
    return resolve_selected_polygons(
        tuple(polygons),
        crs,
        source_files=before,
        layer=layer,
        id_field=request.id_field,
        feature_ids=selected,
    )
