"""Deterministic engineering worksheets from canonical results; no rainfall calculations."""

import csv
import io
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from math import isfinite
from pathlib import Path
from typing import cast

from pmp_toolkit._publication import staged_outputs
from pmp_toolkit._word import render_docx as render_docx
from pmp_toolkit.core.codec import result_to_json, result_to_record
from pmp_toolkit.core.models import AssessmentResult, DepthEstimate
from pmp_toolkit.rainfall.envelope import AdoptedEnvelope, EnvelopeResult, ScenarioEnvelope
from pmp_toolkit.rainfall.temporal import RainfallSeries
from pmp_toolkit.workflow import CandidateRun, EnvelopeRun, RuleAssessmentRun, StormRun


@dataclass(frozen=True, slots=True)
class ReportDepthRow:
    """One numerical depth stage, accessible without document generation."""

    record_id: str
    calculation: str
    review: str
    duration_s: int | None
    stage: str
    component: str | None
    depth_mm: float | None


@dataclass(frozen=True, slots=True)
class ReportSection:
    """One case or envelope section with recorded evidence and depth rows."""

    name: str
    evidence: object
    rows: tuple[ReportDepthRow, ...]
    applicability: str | None = None
    availability: str | None = None


@dataclass(frozen=True, slots=True)
class ReportData:
    """Canonical report projection; usable directly with plotting libraries."""

    title: str
    manifest_json: str
    depths_csv: str
    evidence: object
    sections: tuple[ReportSection, ...]

    @property
    def depth_rows(self) -> tuple[ReportDepthRow, ...]:
        """Depth stages with explicit units and missing values, not rounded display strings."""
        return tuple(row for section in self.sections for row in section.rows)


@dataclass(frozen=True, slots=True)
class TemporalReportData:
    """Canonical temporal series and its independently exportable audit records."""

    event_reference: str
    depth_reference: str
    series: RainfallSeries
    manifest_json: str
    intervals_csv: str
    workflow: StormRun | None = None


@dataclass(frozen=True, slots=True)
class ReportFigure:
    """A caller-generated PNG figure, with an explicit caption."""

    caption: str
    png: bytes

    def __post_init__(self) -> None:
        if not self.caption.strip():
            raise ValueError("Figure caption must be nonblank")
        if not self.png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Report figure must be a PNG image")


ReportCell = str | int | float | None


@dataclass(frozen=True, slots=True)
class ReportTable:
    """A labelled table of existing values with preferred, proportionally fitted column widths."""

    title: str
    headers: tuple[str, ...]
    rows: tuple[tuple[ReportCell, ...], ...]
    widths_mm: tuple[int, ...]

    def __post_init__(self) -> None:
        if not self.title.strip() or not self.headers or any(not header.strip() for header in self.headers):
            raise ValueError("Table requires a title and nonblank headers")
        if len(self.widths_mm) != len(self.headers) or any(width <= 0 for width in self.widths_mm):
            raise ValueError("Every column requires a positive width")
        if sum(self.widths_mm) > 180:
            raise ValueError("Table exceeds the report page width")
        if any(len(row) != len(self.headers) for row in self.rows):
            raise ValueError("Table row does not match headers")
        if any(isinstance(value, float) and not isfinite(value) for row in self.rows for value in row):
            raise ValueError("Table values must be finite or explicitly missing")


@dataclass(frozen=True, slots=True)
class ReportAppendix:
    """Method-specific evidence and tables, not an additional calculation path."""

    title: str
    evidence: object
    tables: tuple[ReportTable, ...]

    def __post_init__(self) -> None:
        if not self.title.strip() or not self.tables:
            raise ValueError("Appendix requires a title and at least one table")


_COLUMNS = ("record_id", "calculation", "review", "duration_s", "stage", "component", "depth_mm")


def _rows(
    record_id: str,
    calculation: str,
    review: str,
    depths: tuple[DepthEstimate, ...],
    requested: tuple[int, ...] | None = None,
    rounded: dict[int, float] | None = None,
) -> tuple[ReportDepthRow, ...]:
    result: list[ReportDepthRow] = []
    by_duration = {depth.duration_s: depth for depth in depths}
    if len(by_duration) != len(depths):
        raise ValueError("duplicate report duration")
    durations = sorted(set(by_duration) | set(requested or ()))
    if rounded is not None and set(rounded) != set(by_duration):
        raise ValueError("rounded candidate durations do not match canonical depths")
    for duration in durations:
        depth = by_duration.get(duration)
        if depth is None:
            result.append(ReportDepthRow(record_id, calculation, review, duration, "no_estimate", None, None))
            continue
        for raw in depth.raw_depths:
            result.append(ReportDepthRow(record_id, calculation, review, duration, "raw", raw.component, raw.depth_mm))
        for stage, value in (
            ("adjusted", depth.adjusted_mm),
            ("preliminary_rounded", depth.preliminary_rounded_mm),
            ("candidate", depth.candidate_mm),
            ("adopted", depth.adopted_mm),
        ):
            result.append(ReportDepthRow(record_id, calculation, review, duration, stage, None, value))
        if rounded is not None:
            result.append(
                ReportDepthRow(record_id, calculation, review, duration, "candidate_rounded", None, rounded[duration])
            )
    if not durations:
        result.append(ReportDepthRow(record_id, calculation, review, None, "no_estimate", None, None))
    return tuple(result)


def _values(row: ReportDepthRow) -> tuple[str | int | float | None, ...]:
    return (row.record_id, row.calculation, row.review, row.duration_s, row.stage, row.component, row.depth_mm)


def report_csv(headers: tuple[str, ...], rows: Iterable[tuple[ReportCell, ...]]) -> str:
    """Encode report rows with the common CSV newline and quoting conventions."""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue()


def temporal_report_data(series: RainfallSeries, *, event_reference: str, depth_reference: str) -> TemporalReportData:
    """Preserve prepared rainfall intervals without resampling, scaling or inferring adoption.

    References are supplied by the caller and do not themselves qualify the
    link to a method calculation or establish a historical/scenario depth stage.
    """
    if not event_reference.strip() or not depth_reference.strip():
        raise ValueError("Event and selected gross depth references must be nonblank")
    if not series.intervals:
        raise ValueError("Temporal series has no intervals")
    manifest = json.dumps(
        {
            "schema_version": 1,
            "kind": "temporal_report",
            "event_reference": event_reference,
            "depth_reference": depth_reference,
            "series": asdict(series),
        },
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    intervals_csv = report_csv(
        ("start_seconds", "end_seconds", "fraction", "depth_mm", "cumulative_depth_mm"),
        (
            (row.start_seconds, row.end_seconds, row.fraction, row.depth_mm, row.cumulative_depth_mm)
            for row in series.intervals
        ),
    )
    return TemporalReportData(event_reference, depth_reference, series, manifest + "\n", intervals_csv)


def report_json_record(value: object) -> object:
    """Match WP14 JSON receipt projection; preserve nonfinite native NoData sentinel strings."""
    if isinstance(value, dict):
        return {
            key: str(item)
            if key == "nodata" and isinstance(item, float) and not isfinite(item)
            else report_json_record(item)
            for key, item in cast(dict[str, object], value).items()
        }
    if isinstance(value, (list, tuple)):
        return [report_json_record(item) for item in cast(list[object] | tuple[object, ...], value)]
    return value


def storm_report_data(run: StormRun, *, event_reference: str) -> TemporalReportData:
    """Retain the merged workflow's exact request, gross depth identity and source receipt."""
    appendix = temporal_report_data(
        run.series, event_reference=event_reference, depth_reference=run.request.depth_reference
    )
    manifest = json.dumps(
        {
            "schema_version": 1,
            "kind": "storm_report",
            "event_reference": event_reference,
            "depth_reference": run.request.depth_reference,
            "record": {
                "schema_version": 1,
                "kind": "gross_rainfall_candidate",
                "run": report_json_record(asdict(run)),
            },
        },
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return replace(appendix, manifest_json=manifest + "\n", workflow=run)


def _bundle(
    title: str, kind: str, canonical: object, evidence: object, sections: tuple[ReportSection, ...]
) -> ReportData:
    manifest = json.dumps(
        {"schema_version": 1, "kind": "assessment_report", "source_kind": kind, "record": canonical},
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    depths_csv = report_csv(_COLUMNS, (_values(row) for section in sections for row in section.rows))
    return ReportData(title, manifest + "\n", depths_csv, evidence, sections)


def assessment_report_data(result: AssessmentResult) -> ReportData:
    """Render common results, retaining every case and explicitly requested missing duration.

    The JSON embeds the unmodified versioned common result. No resolved geometry,
    source pages, adoption or other evidence is inferred from the input request.
    """
    canonical = result_to_record(result)
    evidence = cast(dict[str, object], canonical["payload"]).copy()
    del evidence["cases"]
    sections: list[ReportSection] = []
    for case in result.cases:
        case_evidence = asdict(case)
        del case_evidence["depths"]
        sections.append(
            ReportSection(
                case.case_id,
                case_evidence,
                _rows(case.case_id, case.calculation, case.review, case.depths, result.request.durations_s),
                case.applicability,
                case.availability,
            )
        )
    return _bundle("PMP assessment worksheet", "assessment_result", canonical, evidence, tuple(sections))


def _historical_section(result: EnvelopeResult | AdoptedEnvelope) -> ReportSection:
    candidate = result.candidate if isinstance(result, AdoptedEnvelope) else result
    evidence = asdict(candidate)
    del evidence["depths"]
    del evidence["rounded_candidate_mm"]
    if isinstance(result, AdoptedEnvelope):
        evidence["adoption_reference"] = result.adoption_reference
        evidence["adoption_diagnostics"] = tuple(asdict(item) for item in result.diagnostics)
    rounded = {
        row.duration_s: value for row, value in zip(candidate.depths, candidate.rounded_candidate_mm, strict=True)
    }
    review = "adopted" if isinstance(result, AdoptedEnvelope) else "review_required"
    return ReportSection(
        "Historical envelope",
        evidence,
        _rows("historical", "computed", review, result.depths, rounded=rounded),
    )


def envelope_report_data(result: EnvelopeResult | AdoptedEnvelope | ScenarioEnvelope) -> ReportData:
    """Render a canonical envelope, keeping historical, adopted and scenario stages distinct.

    Render this separately from common results until a workflow receipt binds
    the exact source cases and catchment identity. No scenario factors are inferred.
    """
    sections: tuple[ReportSection, ...]
    if isinstance(result, ScenarioEnvelope):
        historical = result.historical
        if not result.depths_mm or len({duration for duration, _ in result.depths_mm}) != len(result.depths_mm):
            raise ValueError("missing or duplicate scenario duration")
        evidence = {
            "scenario_reference": result.scenario_reference,
            "diagnostics": tuple(asdict(item) for item in result.diagnostics),
        }
        scenario = ReportSection(
            "Climate scenario (not adopted)",
            evidence,
            tuple(
                ReportDepthRow("scenario", "computed", "review_required", duration, "scenario", None, depth)
                for duration, depth in sorted(result.depths_mm)
            ),
        )
        sections = (_historical_section(historical), scenario)
        canonical = {
            "historical_kind": "adopted" if isinstance(historical, AdoptedEnvelope) else "candidate",
            "envelope": asdict(result),
        }
        kind = "scenario_envelope"
    else:
        sections = (_historical_section(result),)
        canonical = {"envelope": asdict(result)}
        kind = "adopted_envelope" if isinstance(result, AdoptedEnvelope) else "candidate_envelope"
    return _bundle("PMP duration envelope worksheet", kind, canonical, {"source_kind": kind}, sections)


def _candidate_section(run: CandidateRun, record_id: str, name: str) -> ReportSection:
    return ReportSection(
        name,
        report_json_record(asdict(run)),
        _rows(record_id, run.calculation, run.review, run.depths, run.request.durations_s),
        run.applicability,
        run.availability,
    )


def candidate_report_data(run: CandidateRun) -> ReportData:
    """Project a WP14 preliminary candidate without asserting geographic applicability."""
    record = {
        "schema_version": 1,
        "kind": "preliminary_candidate",
        "run": report_json_record(asdict(run)),
        "depths": [asdict(depth) for depth in run.depths],
    }
    evidence = {
        "toolkit_version": run.toolkit_version,
        "catchment": asdict(run.catchment),
        "options": asdict(run.options),
    }
    return _bundle(
        "Preliminary PMP calculation worksheet",
        "preliminary_candidate",
        record,
        evidence,
        (_candidate_section(run, "preliminary", "Preliminary method calculation"),),
    )


def envelope_run_report_data(run: EnvelopeRun) -> ReportData:
    """Retain both source calculations and the actual provisional fitted envelope."""
    record = {
        "schema_version": 1,
        "kind": "duration_envelope_candidate",
        "run": report_json_record(asdict(run)),
    }
    sections: list[ReportSection] = []
    if run.gsdm is not None:
        sections.append(_candidate_section(run.gsdm, "gsdm_preliminary", "GSDM preliminary calculation"))
    sections.append(_candidate_section(run.gtsmr, "gtsmr_preliminary", "GTSMR preliminary calculation"))
    sections.append(_historical_section(run.envelope))
    evidence = {
        "toolkit_version": run.gtsmr.toolkit_version,
        "catchment": asdict(run.gtsmr.catchment),
        "review": run.review,
        "no_gsdm_reason": run.no_gsdm_reason,
    }
    return _bundle(
        "PMP preliminary and envelope worksheet",
        "duration_envelope_candidate",
        record,
        evidence,
        tuple(sections),
    )


def rule_assessment_report_data(run: RuleAssessmentRun) -> ReportData:
    """Preserve rule decisions, resolved catchment and original candidate traces.

    The rule qualification reference is an input attestation, not a new
    source admission or engineering approval. Display canonical case statuses
    and the original per-duration decisions rather than promoting traces.
    """
    result = run.result
    candidates = dict(run.candidates)
    if len(candidates) != len(run.candidates) or not candidates.keys() <= {case.case_id for case in result.cases}:
        raise ValueError("Rule assessment candidate identities do not match cases")
    evidence = asdict(result)
    del evidence["cases"]
    evidence["catchment_receipt"] = asdict(run.catchment)
    evidence["qualification_reference"] = run.qualification_reference
    evidence["qualification_note"] = "Caller-supplied rule evidence; independent engineering review remains required."
    sections: list[ReportSection] = []
    for case in result.cases:
        case_evidence = asdict(case)
        del case_evidence["depths"]
        decisions = tuple(
            decision
            for decision in run.decisions
            if (decision.method, decision.season, decision.zone_id) == (case.method, case.season, case.zone_id)
        )
        case_evidence["duration_decisions"] = [asdict(decision) for decision in decisions]
        candidate = candidates.get(case.case_id)
        if candidate is not None and (candidate.depths != case.depths or candidate.catchment != run.catchment):
            raise ValueError("Rule assessment candidate trace differs from the canonical case")
        case_evidence["candidate_trace"] = None if candidate is None else report_json_record(asdict(candidate))
        requested = tuple(decision.duration_s for decision in decisions) or result.request.durations_s
        sections.append(
            ReportSection(
                case.case_id,
                case_evidence,
                _rows(case.case_id, case.calculation, case.review, case.depths, requested),
                case.applicability,
                case.availability,
            )
        )
    canonical = asdict(run)
    canonical["result"] = result_to_record(result)
    return _bundle(
        "PMP rule-based assessment worksheet",
        "rule_assessment_run",
        report_json_record(canonical),
        evidence,
        tuple(sections),
    )


def write_assessment(
    run: RuleAssessmentRun,
    *,
    report_docx: Path | None = None,
    result_json: Path | None = None,
    run_json: Path | None = None,
    full_worksheet: bool = False,
    template: bytes | None = None,
) -> dict[str, object]:
    """Return the versioned audit record and publish any requested outputs.

    result_json receives the canonical assessment for replay. run_json
    receives the audit record, including the catchment, decisions and
    candidate traces. report_docx receives the editable Word report.
    Use distinct new destination paths with the corresponding suffixes.
    """
    if template is not None and report_docx is None:
        raise ValueError("A template requires a Word report destination")
    if full_worksheet and report_docx is None:
        raise ValueError("A full worksheet requires a Word report destination")
    record = {"kind": "australian_rule_assessment", "schema_version": 1, "run": report_json_record(asdict(run))}
    if run_json is not None and run_json.suffix.lower() != ".json":
        raise ValueError("Full assessment destination must have a .json suffix")
    if report_docx is not None and report_docx.suffix.lower() != ".docx":
        raise ValueError("Assessment report destination must have a .docx suffix")
    if result_json is not None and result_json.suffix.lower() != ".json":
        raise ValueError("Canonical assessment destination must have a .json suffix")
    destinations = [path.expanduser() for path in (report_docx, result_json, run_json) if path is not None]
    with staged_outputs(*destinations) as staged:
        if report_docx is not None:
            try:
                document = render_docx(
                    rule_assessment_report_data(run), full_worksheet=full_worksheet, template=template
                )
            except RuntimeError as error:
                raise ValueError(str(error)) from error
            staged[report_docx.expanduser()].write_bytes(document)
        if result_json is not None:
            staged[result_json.expanduser()].write_text(result_to_json(run.result), encoding="utf-8")
        if run_json is not None:
            with staged[run_json.expanduser()].open("x", encoding="utf-8") as output:
                json.dump(record, output, sort_keys=True, indent=2, allow_nan=False)
    return record
