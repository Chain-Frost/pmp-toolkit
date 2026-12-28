"""Editable Word output for the reporting projections. Import python-docx only on demand."""

import hashlib
import io
import json
from dataclasses import asdict
from decimal import Decimal
from typing import TYPE_CHECKING, cast
from zipfile import BadZipFile, ZipFile

if TYPE_CHECKING:
    from docx.document import Document as WordDocument

    from pmp_toolkit.reporting import ReportAppendix, ReportData, ReportFigure, ReportSection, TemporalReportData

_PAGE_WIDTH_MM = 210
_PAGE_HEIGHT_MM = 297
_HORIZONTAL_MARGIN_MM = 25
_CONTENT_WIDTH_MM = _PAGE_WIDTH_MM - 2 * _HORIZONTAL_MARGIN_MM


def _cell(value: object) -> str:
    return "Not recorded" if value is None else str(value)


def _mapping(value: object) -> dict[str, object]:
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def _items(value: object) -> tuple[object, ...] | list[object]:
    return cast(tuple[object, ...] | list[object], value) if isinstance(value, (tuple, list)) else ()


def _record_kind(record: dict[str, object]) -> str | None:
    """Identify receipt shapes in the JSON projection, never by a dataset ID or factor value alone."""
    if {"manifest_sha256", "pack_version", "profile"} <= record.keys():
        return "Pack"
    if {"resource_id", "pack", "sha256"} <= record.keys():
        return "Dataset"
    if {"area_km2", "mode", "area_method"} <= record.keys() or record.get("kind") in (
        "vector",
        "geometry",
        "point_area",
        "manual",
    ):
        return "Catchment"
    if {"geometry_wkb_sha256", "centre_count"} <= record.keys():
        return "Sampling"
    if {"parameter_id", "unit", "value", "evidence_id"} <= record.keys():
        return "Input"
    if (
        {"raw_factor", "evidence"} <= record.keys()
        or {"smooth", "rough", "evidence"} <= record.keys()
        or {"taf", "taf_evidence"} <= record.keys()
    ):
        return "Factor"
    return None


class _Evidence:
    """Document-local references to exact records, including each nested source identity."""

    def __init__(self, full_worksheet: bool, qualification: object) -> None:
        self.full_worksheet = full_worksheet
        self.records: dict[str, dict[str, dict[str, object]]] = {}
        self.qualification = qualification if isinstance(qualification, str) and qualification else None
        self._labels: dict[str, str] = {}

    def project(self, value: object, references: set[str]) -> object:
        if self.full_worksheet:
            return value
        if isinstance(value, (list, tuple)):
            sequence = cast(tuple[object, ...] | list[object], value)
            return [self.project(item, references) for item in sequence]
        if not isinstance(value, dict):
            return value
        record = cast(dict[str, object], value)
        projected: dict[str, object] = {}
        for key, item in sorted(record.items()):
            if (
                self.qualification is not None
                and key in ("qualification_reference", "duration_limit_evidence", "evidence_id", "message")
                and item == self.qualification
            ):
                projected[key] = "Rule qualification"
                references.add("Rule qualification")
            else:
                projected[key] = self.project(item, references)
        kind = _record_kind(record)
        if kind is None:
            return projected
        # Key the original JSON record before display formatting, including exact
        # unrounded numbers, notice paths and any optional source metadata.
        identity = json.dumps(record, sort_keys=True, allow_nan=False)
        if identity not in self._labels:
            group = self.records.setdefault(kind, {})
            label = f"{kind} {len(group) + 1}"
            self._labels[identity] = label
            group[label] = projected
        label = self._labels[identity]
        if kind != "Pack":
            references.add(label)
        return label

    def append_to(self, document: "WordDocument") -> None:
        if self.qualification is not None and not self.full_worksheet:
            _evidence_table(document, "Rule qualification", {"qualification_reference": self.qualification}, full=False)
        for kind, group in self.records.items():
            if kind in ("Sampling", "Catchment"):
                for label, entry in group.items():
                    _evidence_table(document, label, entry, full=False)
                continue
            # Keep the primary identifier in its own editable cell. Include all
            # other nonempty fields, even if a report supplies extra metadata.
            identifier = {"Dataset": "resource_id", "Pack": "profile", "Input": "parameter_id"}.get(kind)
            rows: list[tuple[object, ...]] = []
            for label, record in group.items():
                details = "\n".join(
                    f"{name} — {_cell(value)}" for name, value in _fields(record, full=False) if name != identifier
                )
                rows.append((label, record[identifier], details) if identifier else (label, details))
            _word_table(
                document,
                ("Reference", "Identifier", "Evidence") if identifier else ("Reference", "Evidence"),
                rows,
                (29, 45, 86) if identifier else (29, 131),
                caption=f"{kind} references",
            )


def _fields(value: object, path: str = "", *, full: bool) -> list[tuple[object, ...]]:
    """Keep indexed paths and every missing field in the optional expanded worksheet."""
    if isinstance(value, dict):
        rows: list[tuple[object, ...]] = []
        record = cast(dict[str, object], value)
        for key, item in sorted(record.items()):
            rows.extend(_fields(item, f"{path}.{key}" if path else key, full=full))
        return rows or ([(path, "None recorded")] if full else [])
    if isinstance(value, (list, tuple)):
        sequence = cast(tuple[object, ...] | list[object], value)
        if not sequence:
            return [(path, "None recorded")] if full else []
        if not full and all(not isinstance(item, (dict, list, tuple)) for item in sequence):
            return [(path, "\n".join(map(_cell, sequence)))]
        return [row for index, item in enumerate(sequence, 1) for row in _fields(item, f"{path}[{index}]", full=full)]
    return [(path, value)]


def _evidence_table(document: "WordDocument", caption: str, evidence: object, *, full: bool) -> None:
    rows = _fields(evidence, full=full)
    if rows:
        _word_table(document, ("Field", "Recorded value"), rows, (72, 108), caption=caption)


def _catchment_summary(
    document: "WordDocument", evidence: dict[str, object], sections: tuple["ReportSection", ...]
) -> None:
    request = _mapping(evidence.get("request"))
    if not request and sections:
        # Candidate and envelope reports keep the common receipt at the top
        # level and the original request with each preliminary calculation.
        request = _mapping(_mapping(sections[0].evidence).get("request"))
    source = _mapping(request.get("catchment"))
    receipt = _mapping(evidence.get("catchment_receipt") or evidence.get("catchment"))
    if not (source or receipt):
        return
    mode = receipt.get("mode", source.get("kind", "unspecified"))
    screening = mode == "screening" or source.get("kind") == "point_area"
    parts = [f"Catchment — {'Point-area screening only' if screening else mode}"]
    if (area := receipt.get("area_km2", source.get("area_km2"))) is not None:
        parts.append(f"{area} km²")
    if source.get("path"):
        parts.append(str(source["path"]))
    if layer := receipt.get("layer") or source.get("layer"):
        parts.append(f"Layer {layer}")
    if ids := _items(receipt.get("feature_ids") or source.get("feature_ids")):
        parts.append("Features " + ", ".join(map(str, ids)))
    digest = receipt.get("source_geometry_sha256")
    if source.get("kind") == "geometry" and isinstance(digest, str):
        parts.append(f"Source geometry SHA-256 {digest[:12]}…")
    if screening and "x" in source and "y" in source:
        parts.append(f"({source['x']}, {source['y']})")
    if source.get("crs"):
        parts.append(str(source["crs"]))
    document.add_paragraph(" · ".join(parts), style="Body Text")


def _warnings(document: "WordDocument", record: dict[str, object]) -> None:
    for item in _items(record.get("diagnostics")):
        diagnostic = _mapping(item)
        if diagnostic.get("severity") in ("warning", "error") and "message" in diagnostic and "code" in diagnostic:
            paragraph = document.add_paragraph(style="Body Text")
            paragraph.add_run(f"{str(diagnostic['severity']).title()} · {diagnostic['code']} — ", style="Strong")
            paragraph.add_run(str(diagnostic["message"]))


def _result(document: "WordDocument", section: "ReportSection", references: set[str]) -> None:
    first = section.rows[0]
    document.add_heading(section.name, 1)
    status = [f"Calculation: {first.calculation}", f"Review {first.review}"]
    if section.applicability is not None:
        status.append(f"Applicability {section.applicability}")
    if section.availability is not None:
        status.append(f"Resources {section.availability}")
    document.add_paragraph(" · ".join(status), style="Body Text").paragraph_format.keep_with_next = True
    record = _mapping(section.evidence)
    request = _mapping(record.get("request"))
    method = record.get("method") or ", ".join(map(str, _items(request.get("methods"))))
    season = _mapping(record.get("season"))
    requested = _items(request.get("seasons"))
    if not season and len(requested) == 1:
        season = _mapping(requested[0])
    details = [str(method).upper()] if method else []
    if "kind" in season:
        details.append(str(season["kind"]))
        if season.get("month") is not None:
            details.append(f"Month {season['month']}")
    if zone := record.get("zone_id") or _mapping(record.get("options")).get("zone"):
        details.append(f"Zone {zone}")
    if not any(row.stage == "adopted" and row.depth_mm is not None for row in section.rows):
        details.append("No adopted depth recorded")
    if details:
        document.add_paragraph(" · ".join(details), style="Body Text")
    _warnings(document, record)
    document.add_heading("Depth estimates", 2)
    _word_table(
        document,
        ("Duration (s)", "Stage", "Component", "Depth (mm)"),
        [(row.duration_s, row.stage, row.component, row.depth_mm) for row in section.rows],
        (28, 52, 48, 52),
        caption=f"Rainfall depths — {section.name}",
    )
    if references:
        document.add_paragraph("Evidence — " + ", ".join(sorted(references)), style="Body Text")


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


def _template_document(payload: bytes) -> "WordDocument":
    """Accept a trusted, empty single-section DOCX with the documented named styles."""
    from xml.etree.ElementTree import ParseError, fromstring

    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml.ns import qn

    try:
        with ZipFile(io.BytesIO(payload)) as package:
            for name in package.namelist():
                if name.endswith(".rels") and any(
                    link.get("TargetMode") == "External" for link in fromstring(package.read(name))
                ):
                    raise ValueError("External template links are unsupported")
                if name.endswith(".bin") or name.startswith(("word/embeddings/", "word/activeX/")):
                    raise ValueError("Embedded objects and macros are unsupported")
            if "word/settings.xml" in package.namelist():
                settings = fromstring(package.read("word/settings.xml"))
                if any(
                    settings.find(qn(f"w:{key}")) is not None
                    for key in ("bookFoldPrinting", "bookFoldRevPrinting", "printTwoOnOne", "mirrorMargins")
                ):
                    raise ValueError("Template requires ordinary single-page layout")
            body = fromstring(package.read("word/document.xml")).find(qn("w:body"))
            if body is None or len(body) != 1 or body[0].tag != qn("w:sectPr"):
                raise ValueError("Template requires an empty body and one section")
            columns = body[0].find(qn("w:cols"))
            if columns is not None and columns.get(qn("w:num"), "1") != "1":
                raise ValueError("Template requires one column")
        document = Document(io.BytesIO(payload))
    except (BadZipFile, KeyError, OSError, ParseError) as exc:
        raise ValueError("Unreadable Word template") from exc
    required: dict[str, WD_STYLE_TYPE] = dict.fromkeys(
        ("Normal", "Title", "Heading 1", "Heading 2", "Body Text", "Caption", "Caption Table", "Caption Figure"),
        WD_STYLE_TYPE.PARAGRAPH,
    )
    required.update({"Strong": WD_STYLE_TYPE.CHARACTER, "Table Grid": WD_STYLE_TYPE.TABLE})
    for name, kind in required.items():
        if name not in document.styles or document.styles[name].type != kind:
            raise ValueError(f"Missing or incompatible template style: {name}")
    document.core_properties.identifier = "sha256:" + hashlib.sha256(payload).hexdigest()
    return document


def render_docx(
    report: "ReportData",
    *,
    temporal: tuple["TemporalReportData", ...] = (),
    appendices: tuple["ReportAppendix", ...] = (),
    figures: tuple["ReportFigure", ...] = (),
    full_worksheet: bool = False,
    template: bytes | None = None,
) -> bytes:
    """Generate an editable results-first report, optionally expanding the complete evidence tree."""
    try:
        from docx import Document
        from docx.enum.style import WD_STYLE_TYPE
        from docx.shared import Emu, Mm
        from docx.styles.style import ParagraphStyle
    except ImportError as error:
        raise RuntimeError("Install pmp-toolkit[reports] to generate Word documents") from error

    document = Document() if template is None else _template_document(template)
    page = document.sections[0]
    if template is not None:
        from docx.enum.section import WD_ORIENT

        page.orientation = WD_ORIENT.PORTRAIT
        page.gutter = Mm(0)
    page.page_width = Mm(_PAGE_WIDTH_MM)
    page.page_height = Mm(_PAGE_HEIGHT_MM)
    page.top_margin = page.bottom_margin = Mm(15)
    page.left_margin = page.right_margin = Mm(_HORIZONTAL_MARGIN_MM)
    # Only the caption variants are custom. Leave Word's built-in styles unchanged.
    for name in ("Caption Table", "Caption Figure"):
        if template is not None:
            continue
        caption_style = cast(
            ParagraphStyle,
            document.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH),  # pyright: ignore[reportUnknownMemberType]
        )
        caption_style.base_style = document.styles["Caption"]
        caption_style.paragraph_format.keep_with_next = name == "Caption Table"
    document.core_properties.title = report.title
    document.core_properties.author = "PMP Toolkit"
    document.add_heading(report.title, 0)
    assessment = _mapping(report.evidence)
    baseline = _mapping(assessment.get("historical")) or assessment
    _catchment_summary(document, baseline, report.sections)
    document.add_paragraph(
        "A calculated or rounded candidate is not an adopted design value. "
        "Not recorded means unavailable or not supplied, never zero.",
        style="Body Text",
    )
    _warnings(document, baseline)
    if not report.sections:
        document.add_paragraph("No method cases recorded. No depth estimates available.", style="Body Text")
    register = _Evidence(full_worksheet, baseline.get("qualification_reference"))
    common: set[str] = set()
    inputs = register.project(report.evidence, common)
    methods: list[tuple[str, object]] = []
    for section in report.sections:
        references = {label for label in common if label.startswith("Catchment ")}
        methods.append((section.name, register.project(section.evidence, references)))
        _result(document, section, references)
    selections: list[object] = []
    for appendix in temporal:
        evidence: dict[str, object] = {
            "event_reference": appendix.event_reference,
            "depth_reference": appendix.depth_reference,
            "gross_depth_mm": appendix.series.gross_depth_mm,
            "selection": asdict(appendix.series.selection),
        }
        if appendix.workflow is not None:
            from pmp_toolkit.reporting import report_json_record

            workflow_evidence = asdict(appendix.workflow)
            del workflow_evidence["series"]
            evidence["workflow_receipt"] = report_json_record(workflow_evidence)
        selections.append(register.project(evidence, set()))
    extras = [register.project(extra.evidence, set()) for extra in appendices]
    document.add_heading("Full evidence worksheet" if full_worksheet else "Evidence and provenance", 1)
    document.add_paragraph(
        "Engineering review is required unless adoption is recorded. "
        "Check the source notices before use. Dataset identifiers and notice references "
        "do not establish permission to redistribute.",
        style="Body Text",
    )
    register.append_to(document)
    _evidence_table(document, "Assessment inputs and provenance", inputs, full=full_worksheet)
    for name, entry in methods:
        _evidence_table(document, f"Method evidence — {name}", entry, full=full_worksheet)
    for appendix, selection in zip(temporal, selections, strict=True):
        series = appendix.series
        document.add_heading(f"Temporal rainfall — {appendix.event_reference}", 1)
        document.add_paragraph(
            "Gross rainfall only. The caller supplies the selected depth reference. "
            "This appendix does not establish adoption or verify a link to another report section.",
            style="Body Text",
        )
        _evidence_table(
            document,
            f"Temporal selection and provenance — {appendix.event_reference}",
            selection,
            full=full_worksheet,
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
    for extra, projected in zip(appendices, extras, strict=True):
        document.add_heading(extra.title, 1)
        _evidence_table(document, f"Appendix evidence — {extra.title}", projected, full=full_worksheet)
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
    if template is not None:
        counters = {"Caption Table": 0, "Caption Figure": 0}
        for paragraph in document.paragraphs:
            style = paragraph.style.name or ""  # pyright: ignore[reportOptionalMemberAccess]
            if style in counters:
                counters[style] += 1
                paragraph.text = f"{style.split()[1]} {counters[style]}. {paragraph.text}"
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()
