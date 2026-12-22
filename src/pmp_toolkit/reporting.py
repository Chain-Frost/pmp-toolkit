"""Deterministic engineering worksheets from canonical results; no rainfall calculations."""

import csv
import io
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from decimal import Decimal
from math import isfinite
from pathlib import Path
from typing import TYPE_CHECKING, cast

from pmp_toolkit._publication import staged_outputs
from pmp_toolkit.core.codec import result_to_json, result_to_record
from pmp_toolkit.core.models import AssessmentResult, DepthEstimate
from pmp_toolkit.rainfall.envelope import AdoptedEnvelope, EnvelopeResult, ScenarioEnvelope
from pmp_toolkit.rainfall.temporal import RainfallSeries
from pmp_toolkit.workflow import CandidateRun, EnvelopeRun, RuleAssessmentRun, StormRun

if TYPE_CHECKING:
    from docx.document import Document as WordDocument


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

_PAGE_WIDTH_MM = 210
_PAGE_HEIGHT_MM = 297
_HORIZONTAL_MARGIN_MM = 25
_CONTENT_WIDTH_MM = _PAGE_WIDTH_MM - 2 * _HORIZONTAL_MARGIN_MM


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


def _cell(value: object) -> str:
    return "Not recorded" if value is None else str(value)


def _fields(value: object, path: str = "") -> list[tuple[object, ...]]:
    """Display the actual evidence record, including nested fields and nulls."""
    if isinstance(value, dict):
        mapping = cast(dict[str, object], value)
        if not mapping:
            return [(path, "None recorded")]
        return [row for key, item in sorted(mapping.items()) for row in _fields(item, f"{path}.{key}" if path else key)]
    if isinstance(value, (list, tuple)):
        sequence = cast(tuple[object, ...] | list[object], value)
        if not sequence:
            return [(path, "None recorded")]
        return [row for index, item in enumerate(sequence, 1) for row in _fields(item, f"{path}[{index}]")]
    return [(path, value)]


def _word_table(
    document: "WordDocument",
    headers: tuple[str, ...],
    rows: list[tuple[object, ...]],
    widths_mm: tuple[int, ...],
    *,
    caption: str,
) -> None:
    from docx.oxml import OxmlElement  # pyright: ignore[reportUnknownVariableType]
    from docx.shared import Mm, Twips

    # Word stores table grid and cell widths as whole twips. Floor each scaled
    # width so accumulated rounding never extends past the text area.
    scale = min(1.0, _CONTENT_WIDTH_MM / sum(widths_mm))
    widths = tuple(Twips(Mm(width * scale) // Twips(1)) for width in widths_mm)
    document.add_paragraph(caption, style="Caption Table")
    table = document.add_table(rows=1, cols=len(headers), style="Table Grid")
    table.autofit = False
    for column, width in zip(table.columns, widths, strict=True):
        column.width = width
    header = table.rows[0]
    for index, values in enumerate([headers, *rows]):
        row = header if index == 0 else table.add_row()
        # Keep each field and its value together across page breaks.
        properties = row._tr.get_or_add_trPr()  # pyright: ignore[reportPrivateUsage]
        properties.append(OxmlElement("w:cantSplit"))  # pyright: ignore[reportUnknownMemberType]
        if index == 0:
            properties.append(OxmlElement("w:tblHeader"))  # pyright: ignore[reportUnknownMemberType]
        for cell, value, width in zip(row.cells, values, widths, strict=True):
            cell.width = width
            paragraph = cell.paragraphs[0]
            paragraph.style = "Normal"
            if index == 0 and rows:
                paragraph.paragraph_format.keep_with_next = True
            text = _cell(value)
            # Normal's digits occupy roughly 6 pt each. Table Grid has 5.4 pt
            # padding on each side. Fit only tight cells because Word can also
            # stretch digits to fill unused space.
            if isinstance(value, (float, Decimal)) and 6 * len(text) + 10.8 > width.pt:
                cell._tc.get_or_add_tcPr().append(OxmlElement("w:tcFitText"))  # pyright: ignore[reportPrivateUsage, reportUnknownMemberType]
            paragraph.add_run(text, style="Strong" if index == 0 else None)


def render_docx(
    report: ReportData,
    *,
    temporal: tuple[TemporalReportData, ...] = (),
    appendices: tuple[ReportAppendix, ...] = (),
    figures: tuple[ReportFigure, ...] = (),
) -> bytes:
    """Generate an editable Word worksheet using standard, unmodified Word styles."""
    try:
        from docx import Document
        from docx.enum.style import WD_STYLE_TYPE
        from docx.shared import Emu, Mm
        from docx.styles.style import ParagraphStyle
    except ImportError as error:
        raise RuntimeError("Install pmp-toolkit[reports] to generate Word documents") from error

    document = Document()
    page = document.sections[0]
    page.page_width = Mm(_PAGE_WIDTH_MM)
    page.page_height = Mm(_PAGE_HEIGHT_MM)
    page.top_margin = page.bottom_margin = Mm(15)
    page.left_margin = page.right_margin = Mm(_HORIZONTAL_MARGIN_MM)
    # Only the caption variants are custom. Leave Word's built-in styles unchanged.
    for name in ("Caption Table", "Caption Figure"):
        caption_style = cast(
            ParagraphStyle,
            document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH),  # pyright: ignore[reportUnknownMemberType]
        )
        caption_style.base_style = document.styles["Caption"]
        caption_style.paragraph_format.keep_with_next = name == "Caption Table"
    document.core_properties.title = report.title
    document.core_properties.author = "PMP Toolkit"
    document.add_heading(report.title, 0)
    document.add_paragraph(
        "Engineering review required unless explicitly recorded as adopted. "
        "A calculated or rounded candidate is not an adopted design value. "
        "Not recorded means unavailable or not supplied, never zero. "
        "Dataset identifiers and notice references do not establish permission to redistribute. "
        "Check source notices and the complete engineering record before use.",
        style="Body Text",
    )
    document.add_heading("Assessment evidence", 1)
    _word_table(
        document,
        ("Field", "Recorded value"),
        _fields(report.evidence),
        (72, 108),
        caption="Assessment inputs and provenance",
    )
    if not report.sections:
        document.add_paragraph("No method cases recorded; no depth estimates available.", style="Body Text")
    for section in report.sections:
        first = section.rows[0]
        document.add_heading(section.name, 1)
        status_text = f"Calculation: {first.calculation}; review: {first.review}"
        if section.applicability is not None:
            status_text += f"; applicability: {section.applicability}"
        if section.availability is not None:
            status_text += f"; resources: {section.availability}"
        status = document.add_paragraph(status_text, style="Body Text")
        status.paragraph_format.keep_with_next = True
        document.add_heading("Depth estimates", 2)
        rows: list[tuple[object, ...]] = [
            (row.duration_s, row.stage, row.component, row.depth_mm) for row in section.rows
        ]
        _word_table(
            document,
            ("Duration (s)", "Stage", "Component", "Depth (mm)"),
            rows,
            (28, 52, 48, 52),
            caption=f"Calculated rainfall depths — {section.name}",
        )
        document.add_heading("Method and provenance evidence", 2)
        _word_table(
            document,
            ("Field", "Recorded value"),
            _fields(section.evidence),
            (72, 108),
            caption=f"Method evidence — {section.name}",
        )
    for appendix in temporal:
        series = appendix.series
        document.add_heading(f"Temporal rainfall: {appendix.event_reference}", 1)
        document.add_paragraph(
            "Gross rainfall only. The selected depth reference is caller-supplied; "
            "this appendix does not establish adoption or verify a link to another report section.",
            style="Body Text",
        )
        evidence: dict[str, object] = {
            "event_reference": appendix.event_reference,
            "depth_reference": appendix.depth_reference,
            "gross_depth_mm": series.gross_depth_mm,
            "selection": asdict(series.selection),
        }
        if appendix.workflow is not None:
            workflow_evidence = asdict(appendix.workflow)
            del workflow_evidence["series"]
            evidence["workflow_receipt"] = report_json_record(workflow_evidence)
        _word_table(
            document,
            ("Field", "Recorded value"),
            _fields(evidence),
            (72, 108),
            caption=f"Temporal selection and provenance — {appendix.event_reference}",
        )
        document.add_heading("Rainfall intervals", 2)
        interval_rows: list[tuple[object, ...]] = [
            (row.start_seconds, row.end_seconds, row.fraction, row.depth_mm, row.cumulative_depth_mm)
            for row in series.intervals
        ]
        _word_table(
            document,
            ("Start (s)", "End (s)", "Fraction", "Depth (mm)", "Cumulative (mm)"),
            interval_rows,
            (28, 28, 40, 42, 42),
            caption=f"Rainfall interval depths — {appendix.event_reference}",
        )
    for extra in appendices:
        document.add_heading(extra.title, 1)
        _word_table(
            document,
            ("Field", "Recorded value"),
            _fields(extra.evidence),
            (72, 108),
            caption=f"Appendix evidence — {extra.title}",
        )
        for table in extra.tables:
            table_rows: list[tuple[object, ...]] = list(table.rows)
            _word_table(document, table.headers, table_rows, table.widths_mm, caption=table.title)
    if figures:
        document.add_heading("Figures", 1)
        for figure in figures:
            picture = document.add_picture(io.BytesIO(figure.png), width=Mm(_CONTENT_WIDTH_MM))
            document.paragraphs[-1].paragraph_format.keep_with_next = True
            if picture.height > Mm(205):
                width = cast(int, picture.width)  # pyright: ignore[reportUnknownMemberType]
                picture.width = Emu(round(width * Mm(205) / picture.height))
                picture.height = Mm(205)
            document.add_paragraph(figure.caption, style="Caption Figure")
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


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
) -> dict[str, object]:
    """Publish requested files together and return the complete audit record."""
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
                document = render_docx(rule_assessment_report_data(run))
            except RuntimeError as error:
                raise ValueError(str(error)) from error
            staged[report_docx.expanduser()].write_bytes(document)
        if result_json is not None:
            staged[result_json.expanduser()].write_text(result_to_json(run.result), encoding="utf-8")
        if run_json is not None:
            with staged[run_json.expanduser()].open("x", encoding="utf-8") as output:
                json.dump(record, output, sort_keys=True, indent=2, allow_nan=False)
    return record
