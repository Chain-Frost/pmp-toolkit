"""Report-only checks against the existing model export objects and actual payloads."""

import csv
import io
import json
from dataclasses import asdict, replace
from hashlib import sha256

import pytest
from docx import Document

from pmp_toolkit.core.models import (
    AssessmentRequest,
    AssessmentResult,
    ManualCatchment,
    PackReference,
    ResourceReference,
)
from pmp_toolkit.model_reporting import model_export_report_data
from pmp_toolkit.rainfall.model_exports import GrossStorm, SubareaRainfall, render_rorb_stm, render_tuflow_csv
from pmp_toolkit.reporting import assessment_report_data, render_docx


def _storm() -> GrossStorm:
    return GrossStorm(
        "synthetic scenario",
        "scenario",
        "upstream scenario receipt",
        (0, 450, 900, 1350),
        (
            SubareaRainfall("B", 3.0, 12.0, (3.0, 0.0, 9.0)),
            SubareaRainfall("A", 2.0, 4.0, (1.0, 0.0, 3.0)),
        ),
    )


def test_model_report_preserves_export_payloads_identity_and_decimal_precision() -> None:
    storm = _storm()
    rorb = render_rorb_stm(storm, ("A", "B"), 200, title="SYNTHETIC")
    tuflow = render_tuflow_csv(storm, (("B", "rain_B"), ("A", "rain_A")))
    resource = ResourceReference(
        PackReference("synthetic", "reports", "a" * 64),
        "synthetic-pattern",
        "1",
        "pattern-v1",
        "b" * 64,
        ("source table reference",),
        ("NOTICE.txt",),
    )
    report = model_export_report_data(storm, rorb=rorb, tuflow=tuflow, source_references=(resource,))
    assert report.storm is storm
    assert report.rorb is rorb and report.tuflow is tuflow
    assert report.intervals_csv == storm.to_csv()
    record = json.loads(report.manifest_json)
    assert record["storm"] == json.loads(json.dumps(asdict(storm)))
    evidence = record["evidence"]
    assert evidence["source_references"] == json.loads(json.dumps([asdict(resource)]))
    assert evidence["total_volume_m3"] == storm.total_volume_m3
    assert evidence["interval_volumes_m3"] == list(storm.interval_volumes_m3)
    assert evidence["review"] == "review_required"
    assert evidence["parent_target_verification"] == "not_recorded"
    assert evidence["use"] == "diagnostic_only"
    rorb_record = evidence["exports"]["rorb"]
    assert rorb_record["payload_sha256"] == sha256(rorb.payload).hexdigest()
    assert rorb_record["subarea_depths_mm"] == [str(value) for value in rorb.inputs.subarea_depths_mm]
    assert rorb_record["timestep_hours"] == str(rorb.inputs.timestep_hours)
    tuflow_record = evidence["exports"]["tuflow"]
    assert tuflow_record["payload_sha256"] == sha256(tuflow.to_csv().encode()).hexdigest()
    assert tuflow_record["totals_mm"] == [str(value) for value in tuflow.boundary.totals_mm]
    assert tuflow_record["trailing_zero_added"] is True
    assert tuflow_record["time_edges_seconds"] == list(storm.time_edges_seconds)
    assert "physical storm" in tuflow_record["boundary_note"]
    mappings = list(csv.DictReader(io.StringIO(report.mappings_csv)))
    assert [(row["model"], row["source_subarea_id"], row["model_identifier"]) for row in mappings] == [
        ("RORB", "A", "area_1"),
        ("RORB", "B", "area_2"),
        ("TUFLOW", "B", "rain_B"),
        ("TUFLOW", "A", "rain_A"),
    ]
    parent = assessment_report_data(AssessmentResult(AssessmentRequest(ManualCatchment(5.0)), (), "synthetic"))
    document = Document(io.BytesIO(render_docx(parent, appendices=(report.appendix,))))
    text = "\n".join(cell.text for table in document.tables for row in table.rows for cell in row.cells)
    assert storm.depth_reference in text
    assert "Not recorded by the export receipt" in text
    assert sha256(rorb.payload).hexdigest() in text
    assert str(rorb.inputs.timestep_hours) in text


def test_model_report_keeps_missing_export_and_short_final_interval() -> None:
    storm = replace(_storm(), depth_kind="historical", time_edges_seconds=(0, 450, 900, 1000))
    report = model_export_report_data(storm)
    assert report.rorb is None and report.tuflow is None
    evidence = json.loads(report.manifest_json)["evidence"]
    assert evidence["exports"] == {"rorb": None, "tuflow": None}
    assert evidence["uniform_timestep_seconds"] is None
    assert list(csv.DictReader(io.StringIO(report.intervals_csv)))[-1]["end_seconds"] == "1000"
    assert list(csv.DictReader(io.StringIO(report.mappings_csv))) == []
    assert report.manifest_json == model_export_report_data(storm).manifest_json


def test_model_report_refuses_unrelated_export_receipts() -> None:
    storm = _storm()
    other = replace(storm, event_id="another event")
    with pytest.raises(ValueError, match="RORB.*differ"):
        model_export_report_data(storm, rorb=render_rorb_stm(other, ("A", "B"), 200, title="SYNTHETIC"))
    with pytest.raises(ValueError, match="TUFLOW.*differ"):
        model_export_report_data(storm, tuflow=render_tuflow_csv(other, (("A", "A"), ("B", "B"))))
