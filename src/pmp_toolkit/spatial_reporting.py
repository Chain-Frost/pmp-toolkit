"""Auditable projections of canonical spatial results; no rainfall calculation or GIS import."""

import csv
import io
import json
from dataclasses import asdict, dataclass
from math import isfinite

from pmp_toolkit.rainfall.gtsmr_spatial import GTSMRSpatialResult, NativeTAFDistribution, NativeTAFReceipt
from pmp_toolkit.reporting import ReportAppendix, ReportCell, ReportTable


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
    summary = asdict(distribution)
    del summary["subareas"]
    evidence: dict[str, object] = {
        "event_reference": event_reference,
        "review": "review_required",
        "event_kind": "historical" if selected.scenario_reference is None else "scenario",
        "distribution": summary,
        "native": native_record,
        "note": "Raw TAF depths refer to the selected event. No further climate scaling or adoption is implied.",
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
    appendix = ReportAppendix(f"GTSMR spatial rainfall: {selected.duration_s} s — {event_reference}", evidence, tables)
    manifest = json.dumps(
        {
            "schema_version": 1,
            "kind": "gtsmr_spatial_report",
            "event_reference": event_reference,
            "review": "review_required",
            "distribution": asdict(distribution),
            "native": native_record,
        },
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(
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
        )
    )
    writer.writerows(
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
    )
    return GtsmrSpatialReport(result, appendix, manifest + "\n", stream.getvalue())
