"""Auditable spatial reports and optional GIS output; no rainfall calculation."""

import json
import shutil
import tempfile
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path

from pmp_toolkit.rainfall.gtsmr_spatial import GTSMRSpatialResult, NativeTAFDistribution, NativeTAFReceipt
from pmp_toolkit.reporting import ReportAppendix, ReportCell, ReportTable, report_csv


@dataclass(frozen=True, slots=True)
class GtsmrSpatialReport:
    """Original spatial result plus its document appendix and precision-preserving exports."""

    result: GTSMRSpatialResult | NativeTAFDistribution
    appendix: ReportAppendix
    manifest_json: str
    subareas_csv: str


def _native_evidence(receipt: NativeTAFReceipt) -> dict[str, object]:
    geometry = receipt.geometry
    native_mean = asdict(receipt.native_mean)
    nodata = receipt.native_mean.nodata
    if nodata is not None and not isfinite(nodata):
        native_mean["nodata"] = str(nodata)
    return {
        "geometry": {
            "source_kind": geometry.source_kind,
            "area_km2": geometry.area_km2,
            "area_method": geometry.area_method,
            "geometry_sha256": geometry.geometry_sha256,
            "source_geometry_sha256": geometry.source_geometry_sha256,
            "source_crs_wkt": geometry.source_crs_wkt,
            "working_geometry_crs": "EPSG:9473",
            "source_files": [asdict(item) for item in geometry.source_files],
            "layer": geometry.layer,
            "id_field": geometry.id_field,
            "feature_ids": geometry.feature_ids,
            "gis_versions": geometry.gis_versions,
        },
        "native_mean": native_mean,
    }


def gtsmr_spatial_report_data(
    result: GTSMRSpatialResult | NativeTAFDistribution, *, event_reference: str
) -> GtsmrSpatialReport:
    """Report existing native TAF arithmetic, preserving scenario identity and optional normalisation.

    The event reference identifies the caller's selected event; it does not
    independently qualify the link to a parent assessment or establish adoption.
    """
    if not event_reference.strip():
        raise ValueError("Event reference must be nonblank")
    native = result if isinstance(result, NativeTAFDistribution) else None
    distribution = result.distribution if isinstance(result, NativeTAFDistribution) else result
    selected = distribution.selected_depth
    geometry_ids: dict[str, str | None] = {}
    native_record: dict[str, object] | None = None
    if native is not None:
        for row, (identifier, receipt) in zip(distribution.subareas, native.subareas, strict=True):
            if identifier != row.identifier or receipt.geometry.area_km2 != row.area_km2:
                raise ValueError("Subarea calculation and geometry receipts differ")
            geometry_ids[identifier] = receipt.geometry.geometry_sha256
        native_record = {
            "catchment": _native_evidence(native.catchment),
            "subareas": [
                {"identifier": identifier, **_native_evidence(receipt)} for identifier, receipt in native.subareas
            ],
            "shared_boundary_centre_excess": native.shared_boundary_centre_excess,
        }
        if native.eligibility_reference is not None:
            native_record["eligibility_reference"] = native.eligibility_reference
    summary = asdict(distribution)
    del summary["subareas"]
    evidence: dict[str, object] = {
        "event_reference": event_reference,
        "review": "review_required",
        "event_kind": "historical" if selected.scenario_reference is None else "scenario",
        "spatial_use": (
            "diagnostic_only"
            if distribution.normalization_reference is None
            else "normalized_candidate_review_required"
        ),
        "raw_depth_use": "diagnostic_only",
        "adoption_status": "not_established_by_report",
        "distribution": summary,
        "native": native_record,
        "note": (
            "Raw TAF depths refer to the selected event and are diagnostic allocations; their subarea volume "
            "can differ from the parent target. Explicitly normalised values retain the canonical factor "
            "and target-volume evidence. A normalised candidate still requires engineering review. "
            "No further climate scaling or adoption is implied."
        ),
    }
    depths: tuple[tuple[ReportCell, ...], ...] = tuple(
        (row.identifier, row.area_km2, row.taf_mean, row.raw_multiplier, row.raw_depth_mm, row.normalized_depth_mm)
        for row in distribution.subareas
    )
    volumes: tuple[tuple[ReportCell, ...], ...] = tuple(
        (row.identifier, row.raw_volume_m3, row.normalized_volume_m3) for row in distribution.subareas
    )
    tables = (
        ReportTable(
            "Subarea depth and TAF factors",
            ("Subarea", "Area (km²)", "TAF mean", "Raw ratio", "Raw depth (mm)", "Normalised depth (mm)"),
            depths,
            (30, 30, 25, 25, 35, 35),
        ),
        ReportTable(
            "Physical rainfall volumes",
            ("Subarea", "Raw volume (m³)", "Normalised volume (m³)"),
            volumes,
            (60, 60, 60),
        ),
    )
    method = "GSAM" if native is not None and native.eligibility_reference is not None else "GTSMR"
    appendix = ReportAppendix(
        f"{method} spatial rainfall: {selected.duration_s} s — {event_reference}", evidence, tables
    )
    manifest = json.dumps(
        {
            "schema_version": 1,
            "kind": "gtsmr_spatial_report",
            "event_reference": event_reference,
            "review": "review_required",
            "spatial_use": evidence["spatial_use"],
            "raw_depth_use": evidence["raw_depth_use"],
            "adoption_status": evidence["adoption_status"],
            "distribution": asdict(distribution),
            "native": native_record,
        },
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    subareas_csv = report_csv(
        (
            "event_reference",
            "duration_s",
            "depth_reference",
            "scenario_reference",
            "geometry_sha256",
            "identifier",
            "area_km2",
            "taf_mean",
            "raw_multiplier",
            "raw_depth_mm",
            "raw_volume_m3",
            "normalized_depth_mm",
            "normalized_volume_m3",
            "normalization_reference",
        ),
        (
            (
                event_reference,
                selected.duration_s,
                selected.depth_reference,
                selected.scenario_reference,
                geometry_ids.get(row.identifier),
                row.identifier,
                row.area_km2,
                row.taf_mean,
                row.raw_multiplier,
                row.raw_depth_mm,
                row.raw_volume_m3,
                row.normalized_depth_mm,
                row.normalized_volume_m3,
                distribution.normalization_reference,
            )
            for row in distribution.subareas
        ),
    )
    return GtsmrSpatialReport(result, appendix, manifest + "\n", subareas_csv)


# GDAL/pyogrio and Shapely have incomplete type information.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownVariableType=false
def write_gtsmr_geopackage(
    result: NativeTAFDistribution,
    destination: Path,
    *,
    event_reference: str,
    output_crs: str | None = None,
) -> Path:
    """Write native TAF subareas in the requested CRS without changing their canonical numerics.

    The input CRS is the default. The authoritative physical areas and depth/volume
    values are attributes, not values recomputed from reprojected output polygons.
    """
    if not isinstance(result, NativeTAFDistribution):  # pyright: ignore[reportUnnecessaryIsInstance]
        raise ValueError("GeoPackage requires a native spatial geometry receipt")
    if not event_reference.strip():
        raise ValueError("Event reference must be nonblank")
    if destination.suffix.lower() != ".gpkg":
        raise ValueError("Expected a .gpkg destination")
    if destination.exists():
        raise FileExistsError(destination)
    if not destination.parent.is_dir():
        raise ValueError("Destination directory must exist")
    try:
        import numpy as np
        import shapely
        from pyogrio.raw import write  # pyright: ignore[reportMissingTypeStubs]
        from shapely.geometry import MultiPolygon, Polygon

        from pmp_toolkit.gis.catchments import AREA_CRS, reproject_polygon, validated_crs
    except ImportError as error:
        raise RuntimeError("Install pmp-toolkit[gis] to export GeoPackage") from error

    source_crs = result.catchment.geometry.source_crs_wkt
    if source_crs is None or result.catchment.geometry.geometry_sha256 is None:
        raise ValueError("Missing catchment geometry provenance")
    target = validated_crs(source_crs if output_crs is None else output_crs)
    distribution = result.distribution
    selected = distribution.selected_depth
    geometries: list[bytes] = []
    identifiers: list[str] = []
    geometry_ids: list[str] = []
    resource_ids: list[str] = []
    resource_hashes: list[str] = []
    for row, (identifier, receipt) in zip(distribution.subareas, result.subareas, strict=True):
        geometry = receipt.geometry
        if (
            identifier != row.identifier
            or geometry.area_km2 != row.area_km2
            or geometry.geometry is None
            or geometry.geometry_sha256 is None
            or geometry.source_crs_wkt != source_crs
        ):
            raise ValueError("Subarea calculation and geometry receipts differ")
        if receipt.native_mean.resource != result.catchment.native_mean.resource:
            raise ValueError("Subarea and catchment TAF resources differ")
        projected = reproject_polygon(geometry.geometry, AREA_CRS, target)
        multi = MultiPolygon([projected]) if isinstance(projected, Polygon) else projected
        geometries.append(shapely.to_wkb(multi))
        identifiers.append(identifier)
        geometry_ids.append(geometry.geometry_sha256)
        resource_ids.append(receipt.native_mean.resource.resource_id)
        resource_hashes.append(receipt.native_mean.resource.sha256)

    rows = distribution.subareas
    count = len(rows)
    if not count:
        raise ValueError("No spatial subareas")
    fields = {
        "identifier": np.array(identifiers, dtype=object),
        "geometry_sha256": np.array(geometry_ids, dtype=object),
        "catchment_geometry_sha256": np.array([result.catchment.geometry.geometry_sha256] * count, dtype=object),
        "event_reference": np.array([event_reference] * count, dtype=object),
        "event_kind": np.array(
            ["historical" if selected.scenario_reference is None else "scenario"] * count, dtype=object
        ),
        "depth_reference": np.array([selected.depth_reference] * count, dtype=object),
        "scenario_reference": np.array([selected.scenario_reference] * count, dtype=object),
        "review_status": np.array(["review_required"] * count, dtype=object),
        "spatial_use": np.array(
            [
                "diagnostic_only"
                if distribution.normalization_reference is None
                else "normalized_candidate_review_required"
            ]
            * count,
            dtype=object,
        ),
        "raw_depth_use": np.array(["diagnostic_only"] * count, dtype=object),
        "duration_s": np.array([selected.duration_s] * count, dtype=np.int64),
        "resource_id": np.array(resource_ids, dtype=object),
        "resource_sha256": np.array(resource_hashes, dtype=object),
        "area_km2": np.array([row.area_km2 for row in rows], dtype=np.float64),
        "taf_mean": np.array([row.taf_mean for row in rows], dtype=np.float64),
        "raw_multiplier": np.array([row.raw_multiplier for row in rows], dtype=np.float64),
        "raw_depth_mm": np.array([row.raw_depth_mm for row in rows], dtype=np.float64),
        "raw_volume_m3": np.array([row.raw_volume_m3 for row in rows], dtype=np.float64),
        "normalized_depth_mm": np.array([row.normalized_depth_mm for row in rows], dtype=np.float64),
        "normalized_volume_m3": np.array([row.normalized_volume_m3 for row in rows], dtype=np.float64),
        "normalization_reference": np.array([distribution.normalization_reference] * count, dtype=object),
        "normalization_factor": np.array([distribution.normalization_factor] * count, dtype=np.float64),
    }
    # Stage a complete GeoPackage before exclusive publication; never truncate an existing destination.
    with tempfile.TemporaryDirectory(prefix="pmp-gpkg-", dir=destination.parent) as directory:
        staged = Path(directory) / "subareas.gpkg"
        write(
            staged,
            np.array(geometries, dtype=object),
            list(fields.values()),
            list(fields),
            layer="gtsmr_subareas",
            driver="GPKG",
            geometry_type="MultiPolygon",
            crs=target.to_wkt(),
        )
        with staged.open("rb") as source:
            with destination.open("xb") as output:
                try:
                    shutil.copyfileobj(source, output)
                except BaseException:
                    output.close()
                    destination.unlink()
                    raise
    return destination
