"""Report canonical gross storms and model export receipts without changing rainfall."""

import json
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import pairwise

from pmp_toolkit.core.models import ResourceReference
from pmp_toolkit.rainfall.consistency import StormConsistency
from pmp_toolkit.rainfall.design import DesignStorm
from pmp_toolkit.rainfall.model_exports import GrossStorm, RorbStormExport, TuflowStormExport
from pmp_toolkit.reporting import ReportAppendix, ReportCell, ReportTable, report_csv


@dataclass(frozen=True, slots=True)
class ModelExportReport:
    """Original storm and exports, editable appendix and full-precision interchange."""

    storm: GrossStorm
    rorb: RorbStormExport | None
    tuflow: TuflowStormExport | None
    appendix: ReportAppendix
    manifest_json: str
    intervals_csv: str
    mappings_csv: str
    consistency: StormConsistency | None = None


def _check_tables(result: StormConsistency) -> tuple[ReportTable, ...]:
    """Retain exact event times even when the rolling peak occurs before the end."""
    if not result.checks:
        return ()
    return (
        ReportTable(
            "Longer-duration PMP limits",
            ("Duration (s)", "Limit (mm)", "Peak (mm)", "Margin (mm)", "Status", "Limit reference"),
            tuple(
                (
                    row.duration_seconds,
                    row.limit.gross_depth_mm if row.limit is not None else None,
                    row.peak.depth_mm,
                    row.margin_mm,
                    row.status,
                    row.limit.depth_reference if row.limit is not None else None,
                )
                for row in result.checks
            ),
            (22, 21, 21, 21, 35, 40),
        ),
        ReportTable(
            "Observed rainfall windows from the complete storm origin",
            ("Duration (s)", "Window", "Start (s)", "End (s)", "Depth (mm)", "Full window"),
            tuple(
                (
                    row.duration_seconds,
                    name,
                    window.start_seconds,
                    window.end_seconds,
                    window.depth_mm,
                    "Yes" if row.fully_observed else "No",
                )
                for row in result.checks
                for name, window in (("Ending", row.ending), ("Peak", row.peak))
            ),
            (25, 22, 25, 25, 33, 30),
        ),
    )


def model_export_report_data(
    storm: GrossStorm | DesignStorm | StormConsistency,
    *,
    rorb: RorbStormExport | None = None,
    tuflow: TuflowStormExport | None = None,
    source_references: tuple[ResourceReference, ...] = (),
) -> ModelExportReport:
    """Preserve event identity, model mappings, clocks and actual exported payload hashes.

    Supply a DesignStorm or StormConsistency to retain the decision even
    when export is held. A detached complete GrossStorm is diagnostic only.
    Source references are supplied by the caller; this projection does not
    independently bind the storm to a calculation, geometry or resource.
    If present, retain the independent numerical parent-target verification
    already performed by GrossStorm. A model export is a format receipt,
    not native or engineering acceptance.
    Decimal codec values are recorded as exact strings in JSON and CSV.
    """
    consistency: StormConsistency | None = None
    if isinstance(storm, DesignStorm):
        consistency = storm.consistency
        storm = storm.burst if consistency is None else consistency.storm.gross_storm
    elif isinstance(storm, StormConsistency):
        consistency = storm
        storm = consistency.storm.gross_storm
    if rorb is not None and rorb.inputs.storm != storm:
        raise ValueError("RORB export and reported storm differ")
    if tuflow is not None and tuflow.storm != storm:
        raise ValueError("TUFLOW export and reported storm differ")
    evidence: dict[str, object] = {
        "event_id": storm.event_id,
        "depth_kind": storm.depth_kind,
        "depth_reference": storm.depth_reference,
        "rainfall_kind": storm.rainfall_kind,
        "time_edges_seconds": storm.time_edges_seconds,
        "uniform_timestep_seconds": storm.uniform_timestep_seconds,
        "total_area_km2": storm.total_area_km2,
        "total_volume_m3": storm.total_volume_m3,
        "mean_depth_mm": storm.mean_depth_mm,
        "interval_volumes_m3": storm.interval_volumes_m3,
        "source_references": [asdict(reference) for reference in source_references],
        "source_association": "Caller-supplied references; parent calculation and physical mapping not verified here.",
        "review": "review_required",
        "native_acceptance": "Not recorded by the export receipt",
        "parent_target_verification": "not_recorded",
        "longer_duration_verification": "not_recorded",
        "use": "diagnostic_only",
        "parent_target_note": (
            "The export receipt does not establish closure to an independently selected parent depth and volume. "
            "Verify that association upstream before design use; no normalisation is performed by this report."
        ),
        "note": "Gross rainfall only; no additional losses, ARF, climate factors, normalisation or resampling.",
    }
    if storm.parent_target is not None:
        target = storm.parent_target
        evidence.update(
            {
                "parent_target_verification": "verified",
                "use": "diagnostic_only" if storm.is_complete_storm else "design_candidate",
                "parent_target_area_km2": target.area_km2,
                "parent_target_gross_depth_mm": target.gross_depth_mm,
                "parent_target_volume_m3": target.volume_m3,
                "parent_target_volume_residual_m3": storm.total_volume_m3 - target.volume_m3,
                "parent_target_note": (
                    "Storm identity, duration, area, depth and physical volume close to the explicit parent target "
                    "within 1e-12 relative tolerance (exact identity and duration). "
                    "Source association, model mapping and engineering review remain the caller's responsibility."
                ),
            }
        )
    if consistency is not None:
        event = consistency.storm
        evidence.update(
            {
                "use": "design_candidate" if consistency.passed else "held",
                "longer_duration_verification": "passed" if consistency.passed else "held",
                "basis_reference": consistency.basis_reference,
                "required_durations_seconds": consistency.required_durations_seconds,
                "checked_durations_seconds": tuple(row.duration_seconds for row in consistency.checks),
                "declining_durations_seconds": consistency.declining_durations_seconds,
                "equal_depth_durations_seconds": consistency.equal_depth_durations_seconds,
                "burst_start_seconds": event.burst_start_seconds,
                "burst_spatial_depths": [asdict(area) for area in event.burst.spatial_depths],
                "preburst_spatial_depths": [asdict(area) for area in event.preburst.spatial_depths],
            }
        )
    exports: dict[str, object] = {"rorb": None, "tuflow": None}
    mapping_rows: list[tuple[str, str, str, int]] = []
    tables: list[ReportTable] = [
        *(_check_tables(consistency) if consistency is not None else ()),
        ReportTable(
            "Model storm subareas",
            ("Subarea", "Area (km²)", "Selected gross depth (mm)", "Interval total (mm)", "Volume (m³)"),
            tuple(
                (area.subarea_id, area.area_km2, area.gross_depth_mm, area.total_depth_mm, area.volume_m3)
                for area in storm.subareas
            ),
            (32, 27, 36, 32, 33),
        ),
        ReportTable(
            "Gross rainfall intervals",
            ("Subarea", "Start (s)", "End (s)", "Depth (mm)"),
            tuple(
                (area.subarea_id, start, end, depth)
                for area in storm.subareas
                for (start, end), depth in zip(pairwise(storm.time_edges_seconds), area.depths_mm, strict=True)
            ),
            (40, 35, 35, 50),
        ),
    ]
    if rorb is not None:
        inputs = rorb.inputs
        exports["rorb"] = {
            "pyrorb_version": rorb.pyrorb_version,
            "payload_sha256": sha256(rorb.payload).hexdigest(),
            "payload_bytes": len(rorb.payload),
            "format": "RORB DESIGN STM",
            "model_subarea_order": inputs.model_subarea_order,
            "canonical_subarea_ids": inputs.canonical_subarea_ids,
            "timestep_hours": str(inputs.timestep_hours),
            "calculation_increments": inputs.calculation_increments,
            "pattern_basis": inputs.pattern_basis,
            "pattern": tuple(str(value) for value in inputs.pattern),
            "subarea_depths_mm": tuple(str(value) for value in inputs.subarea_depths_mm),
        }
        for index, (source, target) in enumerate(
            zip(inputs.model_subarea_order, inputs.canonical_subarea_ids, strict=True), 1
        ):
            mapping_rows.append(("RORB", source, target, index))
        rows: tuple[tuple[ReportCell, ...], ...] = tuple(
            (source, target, str(depth))
            for source, target, depth in zip(
                inputs.model_subarea_order, inputs.canonical_subarea_ids, inputs.subarea_depths_mm, strict=True
            )
        )
        tables.append(
            ReportTable("RORB model mapping", ("Source subarea", "Model position", "Depth (mm)"), rows, (55, 50, 55))
        )
    if tuflow is not None:
        boundary = tuflow.boundary
        payload = tuflow.to_csv().encode("utf-8")
        exports["tuflow"] = {
            "pyrorb_version": tuflow.pyrorb_version,
            "payload_sha256": sha256(payload).hexdigest(),
            "payload_bytes": len(payload),
            "format": "TUFLOW metric STEPPED gross interval depth",
            "column_mapping": tuflow.column_mapping,
            "columns": boundary.columns,
            "time_edges_seconds": boundary.time_edges_seconds,
            "totals_mm": tuple(str(value) for value in boundary.totals_mm),
            "trailing_zero_added": boundary.trailing_zero_added,
            "boundary_note": "Any appended dry tail belongs to the model boundary, not the physical storm clock.",
        }
        for index, (source, target) in enumerate(tuflow.column_mapping, 1):
            mapping_rows.append(("TUFLOW", source, target, index))
        rows = tuple(
            (source, target, str(depth))
            for (source, target), depth in zip(tuflow.column_mapping, boundary.totals_mm, strict=True)
        )
        tables.append(
            ReportTable("TUFLOW boundary mapping", ("Source subarea", "BC column", "Depth (mm)"), rows, (55, 50, 55))
        )
    evidence["exports"] = exports
    manifest = json.dumps(
        {
            "schema_version": 2,
            "duration_checks": None
            if consistency is None
            else [
                {**asdict(row), "margin_mm": row.margin_mm, "fully_observed": row.fully_observed}
                for row in consistency.checks
            ],
            "kind": "model_export_report",
            "storm": asdict(storm),
            "evidence": evidence,
        },
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    mapping_csv = report_csv(("model", "source_subarea_id", "model_identifier", "model_order"), mapping_rows)
    appendix = ReportAppendix(f"Gross rainfall model exports — {storm.event_id}", evidence, tuple(tables))
    return ModelExportReport(storm, rorb, tuflow, appendix, manifest + "\n", storm.to_csv(), mapping_csv, consistency)
