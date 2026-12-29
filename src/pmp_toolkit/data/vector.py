"""Read a verified prepared GeoPackage layer using GDAL in read-only mode."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
from dataclasses import dataclass
from math import isfinite
from warnings import catch_warnings, simplefilter

from pmp_toolkit.core.models import ResourceReference

from .contract import PackError
from .registry import Registry

Attribute = str | int | float | bool


@dataclass(frozen=True, slots=True)
class VectorFeature:
    """Geometry and properties of a prepared vector feature."""

    fid: int
    wkb: bytes
    attributes: tuple[Attribute, ...]


@dataclass(frozen=True, slots=True)
class VectorLayer:
    """Decoded features and coordinate reference information for a vector layer."""

    resource: ResourceReference
    layer: str
    crs: str
    fields: tuple[str, ...]
    features: tuple[VectorFeature, ...]


def read_vector(registry: Registry, resource_id: str, schema: str, *, fields: tuple[str, ...] = ()) -> VectorLayer:
    """Read only the named prepared layer, with explicit requested attributes.

    Return WKB and field values. Reject missing/nonfinite or implicitly
    promoted requested attributes; nullable fields require a qualified decoder.
    """
    try:
        import numpy as np
        import pyogrio
        import shapely
        from pyogrio.raw import read
        from pyproj import CRS
    except ImportError as exc:
        raise PackError("Install pmp-toolkit[gis] to access prepared vectors") from exc

    if len(set(fields)) != len(fields):
        raise PackError("Requested vector fields must be unique")
    with registry.spatial_resource(resource_id, schema, "gpkg") as (path, item), catch_warnings():
        simplefilter("error")
        layer = item.get("layer")
        native_crs = item.get("crs")
        if layer is None or native_crs is None:
            raise PackError("GeoPackage manifest must declare layer and CRS")
        info = pyogrio.read_info(path, layer=layer)
        if info["driver"] != "GPKG" or not info["crs"]:
            raise PackError("Expected a georeferenced GeoPackage layer")
        if CRS.from_user_input(info["crs"]) != CRS.from_user_input(native_crs):
            raise PackError("GeoPackage CRS does not agree with manifest")
        if not set(fields) <= set(info["fields"]):
            raise PackError("Requested field is not present in the GeoPackage layer")
        selected = list(fields)
        meta, fids, geometries, columns = read(path, layer=layer, columns=selected, force_2d=False, return_fids=True)
        if fids is None or geometries is None or not len(fids) or len(fids) != len(geometries):
            raise PackError("Prepared vector layer contains no complete features")
        returned = tuple(str(field) for field in meta["fields"])
        if set(returned) != set(fields) or len(returned) != len(fields):
            raise PackError("Returned vector fields differ from the request")
        # GDAL can promote nullable integer attributes to floats. Refuse rather
        # than silently lose integer precision or invent missing values.
        dtypes = dict(zip(info["fields"], info["dtypes"], strict=True))
        for name, values in zip(returned, columns, strict=True):
            if np.dtype(dtypes[name]).kind in "iu" and values.dtype.kind not in "iu":
                raise PackError(f"Integer field was implicitly promoted: {name}")
        by_name = dict(zip(returned, columns, strict=True))
        result: list[VectorFeature] = []
        seen: set[int] = set()
        for row, (fid, wkb) in enumerate(zip(fids, geometries, strict=True)):
            feature_id = int(fid)
            if feature_id in seen or not isinstance(wkb, bytes):
                raise PackError("Duplicate feature ID or missing geometry")
            seen.add(feature_id)
            geometry = shapely.from_wkb(wkb)
            if (
                geometry.is_empty
                or not geometry.is_valid
                or geometry.has_z
                or geometry.has_m
                or not np.isfinite(shapely.get_coordinates(geometry)).all()
            ):
                raise PackError("Prepared vector contains an invalid or unsupported geometry")
            attributes: list[Attribute] = []
            for name in fields:
                value = by_name[name][row]
                if isinstance(value, np.generic):
                    value = value.item()
                if not isinstance(value, (str, int, float, bool)) or (isinstance(value, float) and not isfinite(value)):
                    raise PackError(f"Unsupported or missing value in vector field: {name}")
                attributes.append(value)
            result.append(VectorFeature(feature_id, wkb, tuple(attributes)))
        return VectorLayer(
            registry.reference(resource_id), layer, str(info["crs"]), fields, tuple(sorted(result, key=lambda f: f.fid))
        )
