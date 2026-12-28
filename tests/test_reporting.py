"""Synthetic reporting checks: canonical precision, missing stages and provenance."""

import csv
import io
import json
from collections.abc import Iterable
from dataclasses import asdict, replace
from math import isnan
from typing import Protocol, cast
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest
from docx import Document
from docx.shared import Mm, Pt, Twips
from docx.styles.style import ParagraphStyle
from docx.text.paragraph import Paragraph

from pmp_toolkit.core.codec import result_from_json, result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    DepthEstimate,
    Diagnostic,
    GeometryCatchment,
    ManualCatchment,
    Method,
    MethodCaseResult,
    PackReference,
    ParameterValue,
    PointAreaCatchment,
    RawDepth,
    ResourceReference,
    ReviewStatus,
    Season,
    SeasonKind,
    Severity,
    VectorCatchment,
)
from pmp_toolkit.plotting import depth_duration_figure
from pmp_toolkit.rainfall.envelope import adopt_envelope, check_scenario_envelope, fit_duration_envelope
from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, TAFSubarea, distribute_taf
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern, rainfall_series
from pmp_toolkit.reporting import (
    ReportAppendix,
    ReportFigure,
    ReportTable,
    assessment_report_data,
    candidate_report_data,
    envelope_report_data,
    render_docx,
    report_csv,
    temporal_report_data,
)
from pmp_toolkit.spatial_reporting import gtsmr_spatial_report_data
from pmp_toolkit.workflow import CandidateOptions, CandidateRun, CatchmentReceipt, FactorRoute


def _assessment() -> AssessmentResult:
    season = Season(SeasonKind.ANNUAL)
    pack = PackReference("synthetic", "test", "a" * 64)
    request = AssessmentRequest(
        ManualCatchment(12.345678901234567),
        methods=(Method.GSDM, Method.GTSMR),
        seasons=(season,),
        durations_s=(3600, 7200),
        packs=(pack,),
    )
    resource = ResourceReference(pack, "test-resource", "1", "test-schema", "b" * 64, ("source-1",), ("NOTICE",))
    partial = MethodCaseResult(
        "synthetic<&>",
        Method.GSDM,
        season,
        Applicability.APPLICABLE,
        Availability.READY,
        CalculationStatus.PARTIAL,
        ReviewStatus.REVIEW_REQUIRED,
        parameters=(ParameterValue("factor", 1.2345678901234567, "1", "manual evidence"),),
        depths=(DepthEstimate(3600, (RawDepth("rough", 42.123456789012345),), adjusted_mm=45.123456789012345),),
        resources=(resource,),
        diagnostics=(Diagnostic("test", Severity.WARNING, "Missing duration <script>alert(1)</script>"),),
    )
    blocked = MethodCaseResult(
        "blocked",
        Method.GTSMR,
        season,
        Applicability.UNCERTAIN,
        Availability.MISSING,
        CalculationStatus.BLOCKED,
        diagnostics=(Diagnostic("missing", Severity.ERROR, "Missing resource"),),
    )
    return AssessmentResult(request, (partial, blocked), "synthetic-version")


def _csv(document: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(document)))


def _manifest(document: str) -> dict[str, object]:
    return cast(dict[str, object], json.loads(document))


def test_report_csv_preserves_wire_conventions() -> None:
    rows = (('comma,quote"', None, 1.2345678901234567), ("line\nbreak", "", 0))
    expected = 'name,missing,depth\n"comma,quote""",,1.2345678901234567\n"line\nbreak",,0\n'
    assert report_csv(("name", "missing", "depth"), iter(rows)) == expected


def test_assessment_roundtrip_precision_and_determinism() -> None:
    result = _assessment()
    bundle = assessment_report_data(result)
    assert bundle == assessment_report_data(result)
    record = _manifest(bundle.manifest_json)["record"]
    assert result_from_json(json.dumps(record)) == result
    assert json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) == result_to_json(result)
    rows = _csv(bundle.depths_csv)
    raw = next(row for row in rows if row["stage"] == "raw")
    assert raw["component"] == "rough"
    assert float(raw["depth_mm"]) == result.cases[0].depths[0].raw_depths[0].depth_mm
    adjusted = next(row for row in rows if row["stage"] == "adjusted")
    assert float(adjusted["depth_mm"]) == result.cases[0].depths[0].adjusted_mm
    assert all(row["depth_mm"] == "" for row in rows if row["stage"] == "adopted")
    missing = [(row["record_id"], row["duration_s"]) for row in rows if row["stage"] == "no_estimate"]
    assert missing == [("synthetic<&>", "7200"), ("blocked", "3600"), ("blocked", "7200")]


def _docx_text(contents: bytes) -> str:
    document = Document(io.BytesIO(contents))
    return "\n".join(
        [paragraph.text for paragraph in document.paragraphs]
        + [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    )


def test_word_worksheet_evidence_and_literal_text() -> None:
    report = assessment_report_data(_assessment())
    contents = render_docx(report)
    text = _docx_text(contents)
    for expected in (
        "synthetic<&>",
        "Missing duration <script>alert(1)</script>",
        "review_required",
        "partial",
        "blocked",
        "test-resource",
        "source-1",
        "NOTICE",
        "manual evidence",
        "Not recorded",
        str(42.123456789012345),
    ):
        assert expected in text
    assert "not an adopted design value" in text


def test_plot_data_is_numerical_and_matches_canonical_record() -> None:
    result = _assessment()
    report = assessment_report_data(result)
    rows = [row for row in report.depth_rows if row.record_id == "synthetic<&>" and row.stage == "raw"]
    assert [(row.duration_s, row.depth_mm) for row in rows] == [
        (3600, result.cases[0].depths[0].raw_depths[0].depth_mm)
    ]
    assert any(row.depth_mm is None for row in report.depth_rows if row.stage == "no_estimate")


def _paragraph_style(paragraph: Paragraph) -> str | None:
    style = paragraph.style
    return None if style is None else style.name


def test_results_and_refusals_precede_evidence_in_both_word_views() -> None:
    result = _assessment()
    report = assessment_report_data(result)
    for full in (False, True):
        contents = render_docx(report, full_worksheet=full)
        document = Document(io.BytesIO(contents))
        paragraphs = [p.text for p in document.paragraphs]
        split = paragraphs.index("Full evidence worksheet" if full else "Evidence and provenance")
        opening = "\n".join(paragraphs[:split])
        assert "Catchment — manual · 12.345678901234567 km²" in opening
        assert "GSDM · annual" in opening and "GTSMR · annual" in opening
        assert "No adopted depth recorded" in opening
        assert "Missing duration" in opening and "Missing resource" in opening
        assert "Calculation: blocked" in opening and "Applicability uncertain" in opening
        assert [p.text for p in document.paragraphs[:split] if _paragraph_style(p) == "Caption Table"] == [
            "Rainfall depths — synthetic<&>",
            "Rainfall depths — blocked",
        ]
        for table, section in zip(document.tables[:2], report.sections, strict=True):
            assert [tuple(cell.text for cell in row.cells) for row in table.rows[1:]] == [
                (
                    str(row.duration_s),
                    row.stage,
                    row.component or "Not recorded",
                    "Not recorded" if row.depth_mm is None else str(row.depth_mm),
                )
                for row in section.rows
            ]
        text = _docx_text(contents)
        assert ("resources[1].pack.manifest_sha256" in text) is full
        assert text.count("a" * 64) == (2 if full else 1)
        assert report == assessment_report_data(result)


@pytest.mark.parametrize(
    ("source", "receipt", "identity"),
    [
        (
            PointAreaCatchment(140, -30, "EPSG:4283", 1),
            CatchmentReceipt(1, "declared", "screening"),
            "Point-area screening only · 1 km² · (140, -30) · EPSG:4283",
        ),
        (
            VectorCatchment("sites.gpkg", "basins", "id", ("001",)),
            CatchmentReceipt(1, "equal_area", "polygon", layer="basins", feature_ids=("001",)),
            "sites.gpkg · Layer basins · Features 001",
        ),
        (
            GeometryCatchment("POLYGON ((140 -30,141 -30,141 -31,140 -30))", "EPSG:4283"),
            CatchmentReceipt(1, "equal_area", "polygon", source_geometry_sha256="c" * 64),
            "Source geometry SHA-256 cccccccccccc… · EPSG:4283",
        ),
    ],
)
def test_word_candidate_identifies_source_and_season_before_depths(
    source: PointAreaCatchment | VectorCatchment | GeometryCatchment, receipt: CatchmentReceipt, identity: str
) -> None:
    screening = isinstance(source, PointAreaCatchment)
    method, season = (Method.GSDM, SeasonKind.ANNUAL) if screening else (Method.GTSMR, SeasonKind.WINTER)
    options = (
        CandidateOptions(FactorRoute.POINT_EPW, "screening")
        if screening
        else CandidateOptions(FactorRoute.NATIVE, "survey", zone="swwa")
    )
    run = CandidateRun(
        AssessmentRequest(source, (method,), (Season(season),), (3600 if screening else 86400,)),
        options,
        receipt,
        (),
        "synthetic",
        Applicability.UNCERTAIN if screening else Applicability.NOT_ASSESSED,
        CalculationStatus.BLOCKED,
        Availability.MISSING,
        (Diagnostic("missing", Severity.ERROR, "Missing resource"),),
    )
    report = candidate_report_data(run)
    for full in (False, True):
        document = Document(io.BytesIO(render_docx(report, full_worksheet=full)))
        paragraphs = [p.text for p in document.paragraphs]
        opening = "\n".join(paragraphs[: paragraphs.index("Depth estimates")])
        assert identity in opening
        assert ("Point-area screening only" in opening) == screening
        assert ("GSDM · annual" if screening else "GTSMR · winter · Zone swwa") in opening
        assert "Missing resource" in opening
    assert report == candidate_report_data(run)


def test_word_references_distinguish_complete_receipts_and_share_identical_ones() -> None:
    result = _assessment()
    partial, blocked = result.cases
    resource = partial.resources[0]
    other_pack = replace(resource.pack, profile="another-profile", manifest_sha256="f" * 64)
    other = replace(resource, pack=other_pack, notice_paths=("OTHER-NOTICE",))
    blocked = replace(blocked, resources=(resource, other), parameters=partial.parameters)
    request = replace(result.request, packs=(resource.pack, other_pack))
    report = assessment_report_data(replace(result, request=request, cases=(partial, blocked)))
    appendix = ReportAppendix(
        "Another use",
        {"resource": asdict(resource)},
        (ReportTable("Source", ("Method",), (("GSDM",),), (90,)),),
    )
    contents = render_docx(report, appendices=(appendix,))
    document = Document(io.BytesIO(contents))
    references = [p.text for p in document.paragraphs if p.text.startswith("Evidence — ")]
    assert references == [
        "Evidence — Catchment 1, Dataset 1, Input 1",
        "Evidence — Catchment 1, Dataset 1, Dataset 2, Input 1",
    ]
    text = _docx_text(contents)
    assert text.count("a" * 64) == text.count("f" * 64) == 1
    assert text.count("manual evidence") == 1
    assert text.count(resource.resource_id) == 2
    assert "OTHER-NOTICE" in text and "source-1" in text
    assert document.tables[-2].rows[1].cells[1].text == "Dataset 1"


def test_word_indexes_geometry_and_factors_by_evidence_not_point_values() -> None:
    report = assessment_report_data(_assessment())
    geometry = {"mode": "polygon", "area_km2": 3.5, "area_method": "fixture", "geometry_sha256": "c" * 64}
    factor = {"raw_factor": 1.0, "evidence": "original factor receipt"}
    receipt = {"catchment": geometry, "elevation": factor}
    other = {
        "catchment": dict(geometry, geometry_sha256="d" * 64),
        "elevation": dict(factor, evidence="separate factor receipt"),
    }
    section = replace(report.sections[0], evidence={"traces": [receipt, receipt, other]})
    contents = render_docx(replace(report, evidence={"catchment_receipt": geometry}, sections=(section,)))
    text = _docx_text(contents)
    assert "Evidence — Catchment 1, Catchment 2, Factor 1, Factor 2" in text
    assert text.count("c" * 64) == text.count("d" * 64) == 1
    assert text.count("original factor receipt") == text.count("separate factor receipt") == 1


def test_docx_uses_named_styles_without_direct_font_formatting() -> None:
    contents = render_docx(assessment_report_data(_assessment()))
    document = Document(io.BytesIO(contents))
    template = io.BytesIO()
    Document().save(template)
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(io.BytesIO(contents)) as actual, ZipFile(template) as default:
        original_styles = ET.fromstring(default.read("word/styles.xml"))
        actual_styles = ET.fromstring(actual.read("word/styles.xml"))
        original = {style.get(namespace + "styleId"): ET.tostring(style) for style in original_styles}
        emitted = {style.get(namespace + "styleId"): ET.tostring(style) for style in actual_styles}
        assert all(emitted[key] == value for key, value in original.items())
        assert set(emitted) - set(original) == {"CaptionTable", "CaptionFigure"}
        xml = ET.fromstring(actual.read("word/document.xml"))
        for property_name in ("rFonts", "sz", "szCs", "color", "b", "i"):
            assert xml.find(f".//{namespace}rPr/{namespace}{property_name}") is None

    assert _paragraph_style(document.paragraphs[0]) == "Title"
    styles = {_paragraph_style(paragraph) for paragraph in document.paragraphs}
    assert {"Heading 1", "Heading 2", "Body Text", "Caption Table"} <= styles
    captions = [paragraph for paragraph in document.paragraphs if _paragraph_style(paragraph) == "Caption Table"]
    assert len(captions) == len(document.tables)
    for table in document.tables:
        table_style = table.style
        assert table_style is not None and table_style.name == "Table Grid"
        for index, row in enumerate(table.rows):
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    assert _paragraph_style(paragraph) == "Normal"
                    assert paragraph.paragraph_format.space_after is None  # pyright: ignore[reportUnknownMemberType]
                    for run in paragraph.runs:
                        assert run.bold is None and run.font.size is None
                        if index == 0:
                            assert run.style.name == "Strong"
    table_style = cast(ParagraphStyle, document.styles["Caption Table"])
    figure_style = cast(ParagraphStyle, document.styles["Caption Figure"])
    assert table_style.base_style is not None and table_style.base_style.name == "Caption"
    assert figure_style.base_style is not None and figure_style.base_style.name == "Caption"
    table_style.font.size = Pt(8)
    figure_style.font.size = Pt(12)
    assert table_style.font.size != figure_style.font.size
    stream = io.BytesIO()
    document.save(stream)
    restyled = Document(stream)
    restyled_table = cast(ParagraphStyle, restyled.styles["Caption Table"])
    restyled_figure = cast(ParagraphStyle, restyled.styles["Caption Figure"])
    assert restyled_table.font.size == Pt(8)
    assert restyled_figure.font.size == Pt(12)
    assert _docx_text(stream.getvalue()) == _docx_text(contents)


def test_empty_assessment_has_visible_absence() -> None:
    result = AssessmentResult(AssessmentRequest(ManualCatchment(1.0)), (), "synthetic")
    bundle = assessment_report_data(result)
    assert _csv(bundle.depths_csv) == []
    assert "No method cases recorded" in _docx_text(render_docx(bundle))


def test_envelope_preserves_candidate_rounded_adopted_and_scenario() -> None:
    candidate = fit_duration_envelope(
        (),
        (DepthEstimate(86400, preliminary_rounded_mm=100), DepthEstimate(172800, preliminary_rounded_mm=130)),
        case_reference="synthetic-case",
        eligibility_reference="synthetic-eligibility",
    )
    bundle = envelope_report_data(candidate)
    assert bundle == envelope_report_data(candidate)
    rows = _csv(bundle.depths_csv)
    assert all(row["depth_mm"] == "" for row in rows if row["stage"] == "adopted")
    assert [float(row["depth_mm"]) for row in rows if row["stage"] == "candidate_rounded"] == list(
        candidate.rounded_candidate_mm
    )
    assert "synthetic-eligibility" in _docx_text(render_docx(bundle))
    adopted = adopt_envelope(candidate, {86400: 110, 172800: 140}, adoption_reference="synthetic-signoff")
    scenario = check_scenario_envelope(adopted, {86400: 111.12345678901234, 172800: 150}, scenario_reference="test")
    bundle = envelope_report_data(scenario)
    rows = _csv(bundle.depths_csv)
    assert [float(row["depth_mm"]) for row in rows if row["stage"] == "candidate"] == [100, 130]
    assert [float(row["depth_mm"]) for row in rows if row["stage"] == "adopted"] == [110, 140]
    assert [float(row["depth_mm"]) for row in rows if row["stage"] == "scenario"] == [111.12345678901234, 150]
    assert all(row["review"] == "review_required" for row in rows if row["record_id"] == "scenario")
    assert "synthetic-signoff" in _docx_text(render_docx(bundle))
    assert "Climate scenario (not adopted)" in _docx_text(render_docx(bundle))
    record = _manifest(bundle.manifest_json)["record"]
    assert record == json.loads(json.dumps({"historical_kind": "adopted", "envelope": asdict(scenario)}))


def test_temporal_appendix_retains_native_interval_values() -> None:
    pattern = TemporalPattern(
        "p1", "gsdm", None, None, "synthetic source", (0, 0.25, 0.5, 0.75, 1), (0, 0.25, 0.25, 0.75, 1)
    )
    selection = SelectedPattern(Method.GSDM, None, None, 1200, 3, pattern)
    for step in (300, 500):
        series = rainfall_series(selection, 100, step)
        appendix = temporal_report_data(series, event_reference="test event", depth_reference="selected depth")
        assert appendix.series is series
        assert appendix == temporal_report_data(series, event_reference="test event", depth_reference="selected depth")
        manifest = _manifest(appendix.manifest_json)
        assert manifest["series"] == json.loads(json.dumps(asdict(series)))
        rows = _csv(appendix.intervals_csv)
        assert [
            (
                int(row["start_seconds"]),
                int(row["end_seconds"]),
                float(row["fraction"]),
                float(row["depth_mm"]),
                float(row["cumulative_depth_mm"]),
            )
            for row in rows
        ] == [
            (row.start_seconds, row.end_seconds, row.fraction, row.depth_mm, row.cumulative_depth_mm)
            for row in series.intervals
        ]
        contents = render_docx(assessment_report_data(_assessment()), temporal=(appendix,))
        document = Document(io.BytesIO(contents))
        last = document.tables[-1]
        assert [[cell.text for cell in row.cells] for row in last.rows[1:]] == [
            [
                str(row.start_seconds),
                str(row.end_seconds),
                str(row.fraction),
                str(row.depth_mm),
                str(row.cumulative_depth_mm),
            ]
            for row in series.intervals
        ]
        assert "selected depth" in _docx_text(contents)
        assert "does not establish adoption" in _docx_text(contents)
    with pytest.raises(ValueError, match="nonblank"):
        temporal_report_data(series, event_reference="", depth_reference="selected depth")


class _PlotData(Protocol):
    def get_xdata(self) -> Iterable[float]: ...
    def get_ydata(self) -> Iterable[float]: ...


def test_default_figure_preserves_gap_and_allows_customisation() -> None:
    report = assessment_report_data(_assessment())
    figure = depth_duration_figure(report, record_id="synthetic<&>", stage="adjusted")
    axes = figure.axes[0]
    line = cast(_PlotData, axes.lines[0])
    assert list(line.get_xdata()) == [1, 2]
    depths = list(line.get_ydata())
    assert depths[0] == _assessment().cases[0].depths[0].adjusted_mm
    assert isnan(depths[1])
    axes.set_title("Custom engineering figure")  # pyright: ignore[reportUnknownMemberType]
    svg = io.BytesIO()
    figure.savefig(svg, format="svg")  # pyright: ignore[reportUnknownMemberType]
    assert b"<svg" in svg.getvalue()
    png = io.BytesIO()
    figure.savefig(png, format="png")  # pyright: ignore[reportUnknownMemberType]
    contents = render_docx(report, figures=(ReportFigure("Selected case depth-duration", png.getvalue()),))
    document = Document(io.BytesIO(contents))
    assert len(document.inline_shapes) == 1
    assert cast(int, document.inline_shapes[0].width) <= Mm(160)  # pyright: ignore[reportUnknownMemberType]
    assert "Selected case depth-duration" in _docx_text(contents)
    captions = [p for p in document.paragraphs if _paragraph_style(p) == "Caption Figure"]
    assert [p.text for p in captions] == ["Selected case depth-duration"]
    assert sum(_paragraph_style(p) == "Caption Table" for p in document.paragraphs) == len(document.tables)
    with pytest.raises(ValueError, match="No recorded values"):
        depth_duration_figure(report, record_id="synthetic<&>", stage="adopted")
    with pytest.raises(ValueError, match="PNG"):
        ReportFigure("invalid", b"not a PNG")


def test_a4_margins_and_table_widths() -> None:
    report = assessment_report_data(_assessment())
    table = ReportTable("Wide", ("A", "B", "C"), ((1, 2, 3),), (30, 60, 90))
    appendix = ReportAppendix("Layout test", {}, (table,))
    contents = render_docx(report, appendices=(appendix,))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(io.BytesIO(contents)) as archive:
        xml = ET.fromstring(archive.read("word/document.xml"))
    size = xml.find(f".//{w}sectPr/{w}pgSz")
    margins = xml.find(f".//{w}sectPr/{w}pgMar")
    assert size is not None and margins is not None
    assert size.get(w + "w") == str(Mm(210).twips)
    assert size.get(w + "h") == str(Mm(297).twips)
    assert margins.get(w + "left") == margins.get(w + "right") == str(Mm(25).twips)
    assert margins.get(w + "top") == margins.get(w + "bottom") == str(Mm(15).twips)
    limit = Mm(160).twips
    for grid in xml.findall(f".//{w}tblGrid"):
        widths = [int(column.get(w + "w", "0")) for column in grid]
        assert all(width > 0 for width in widths)
        assert sum(widths) <= limit
    for row in xml.findall(f".//{w}tr"):
        widths = [int(cell.get(w + "w", "0")) for cell in row.findall(f"{w}tc/{w}tcPr/{w}tcW")]
        assert all(width > 0 for width in widths)
        assert sum(widths) <= limit
    final_grid = xml.findall(f".//{w}tblGrid")[-1]
    assert [int(column.get(w + "w", "0")) for column in final_grid] == [
        Mm(width * (160 / 180)) // Twips(1) for width in (30, 60, 90)
    ]


def test_word_tables_keep_headings_and_data_rows_together() -> None:
    table = ReportTable("Exact values", ("Depth (mm)",), ((218.23727822598897,), (0.0,)), (30,))
    empty = ReportTable("Empty", ("Depth (mm)",), (), (30,))
    appendix = ReportAppendix("Pagination", {}, (empty, table))
    contents = render_docx(assessment_report_data(_assessment()), appendices=(appendix,))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(io.BytesIO(contents)) as archive:
        xml = ET.fromstring(archive.read("word/document.xml"))
    for table_xml in xml.findall(f".//{w}tbl"):
        header, *data = table_xml.findall(w + "tr")
        assert header.find(f"{w}trPr/{w}tblHeader") is not None
        assert all(row.find(f"{w}trPr/{w}cantSplit") is not None for row in (header, *data))
        paragraphs = header.findall(f"{w}tc/{w}p")
        assert paragraphs
        assert all((p.find(f"{w}pPr/{w}keepNext") is not None) == bool(data) for p in paragraphs)
        assert all(row.find(f".//{w}keepNext") is None for row in data)
    exact, short = xml.findall(f".//{w}tbl")[-1].findall(f"{w}tr/{w}tc")[1:]
    assert exact.find(f"{w}tcPr/{w}tcFitText") is not None
    assert exact.findtext(f".//{w}t") == "218.23727822598897"
    assert short.find(f"{w}tcPr/{w}tcFitText") is None


def test_caption_order_and_tall_figure_fit() -> None:
    from matplotlib.figure import Figure

    figure = Figure(figsize=(1, 6))
    image = io.BytesIO()
    figure.savefig(image, format="png")  # pyright: ignore[reportUnknownMemberType]
    contents = render_docx(
        assessment_report_data(_assessment()),
        figures=(ReportFigure("Caller supplied tall figure", image.getvalue()),),
    )
    document = Document(io.BytesIO(contents))
    branded = Document(
        io.BytesIO(
            render_docx(
                assessment_report_data(_assessment()),
                template=_template(),
                figures=(ReportFigure("Caller supplied tall figure", image.getvalue()),),
            )
        )
    )
    assert any(p.text == "Figure 1. Caller supplied tall figure" for p in branded.paragraphs)
    picture = document.inline_shapes[0]
    width = cast(int, picture.width)  # pyright: ignore[reportUnknownMemberType]
    assert width <= Mm(160)
    assert picture.height <= Mm(205)
    assert picture.height / width == pytest.approx(6.0, rel=1e-6)
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(io.BytesIO(contents)) as archive:
        xml = ET.fromstring(archive.read("word/document.xml"))
    body = xml.find(w + "body")
    assert body is not None
    children = list(body)
    for index, element in enumerate(children):
        if element.tag == w + "tbl":
            style = children[index - 1].find(f"{w}pPr/{w}pStyle")
            assert style is not None and style.get(w + "val") == "CaptionTable"
        if element.find(f".//{w}drawing") is not None:
            style = children[index + 1].find(f"{w}pPr/{w}pStyle")
            assert style is not None and style.get(w + "val") == "CaptionFigure"
            assert element.find(f"{w}pPr/{w}keepNext") is not None


def test_method_appendices_preserve_multiple_durations_and_missing_values() -> None:
    report = assessment_report_data(_assessment())
    tables = tuple(
        ReportTable(
            f"Rings at {duration} s",
            ("Ring", "Area (km²)", "Depth (mm)"),
            (("inner", 0.0, None), ("outer", 1.2345678901234567, depth)),
            (60, 60, 60),
        )
        for duration, depth in ((3600, 120.12345678901234), (7200, 220.12345678901234))
    )
    appendix = ReportAppendix("Synthetic spatial appendix", {"review": "review_required"}, tables)
    contents = render_docx(report, appendices=(appendix,))
    document = Document(io.BytesIO(contents))
    for table, actual in zip(tables, document.tables[-2:], strict=True):
        assert tuple(cell.text for cell in actual.rows[0].cells) == table.headers
        assert [tuple(cell.text for cell in row.cells) for row in actual.rows[1:]] == [
            tuple("Not recorded" if value is None else str(value) for value in row) for row in table.rows
        ]
    assert "Synthetic spatial appendix" in _docx_text(contents)
    with pytest.raises(ValueError, match="page width"):
        ReportTable("too wide", ("a", "b"), (), (100, 100))
    with pytest.raises(ValueError, match="match headers"):
        ReportTable("wrong shape", ("a",), ((1, 2),), (100,))
    with pytest.raises(ValueError, match="finite"):
        ReportTable("nonfinite", ("a",), ((float("nan"),),), (100,))


@pytest.mark.parametrize("normalize", [False, True])
def test_gtsmr_spatial_report_preserves_selected_scenario(normalize: bool) -> None:
    result = distribute_taf(
        SelectedGrossDepth(86400, 125, "historical depth", "explicit scenario"),
        3,
        1.25,
        (TAFSubarea("north", 1, 1), TAFSubarea("south", 2, 1.5)),
        normalization_reference="explicit comparison" if normalize else None,
    )
    report = gtsmr_spatial_report_data(result, event_reference="synthetic storm")
    assert report.result is result
    assert report == gtsmr_spatial_report_data(result, event_reference="synthetic storm")
    record = json.loads(report.manifest_json)
    assert record["distribution"] == json.loads(json.dumps(asdict(result)))
    assert record["native"] is None
    rows = _csv(report.subareas_csv)
    for row, canonical in zip(rows, result.subareas, strict=True):
        assert row["scenario_reference"] == "explicit scenario"
        assert float(row["raw_depth_mm"]) == canonical.raw_depth_mm
        assert float(row["raw_volume_m3"]) == canonical.raw_volume_m3
        if canonical.normalized_depth_mm is None:
            assert row["normalized_depth_mm"] == row["normalized_volume_m3"] == ""
        else:
            assert float(row["normalized_depth_mm"]) == canonical.normalized_depth_mm
            assert float(row["normalized_volume_m3"]) == canonical.normalized_volume_m3
    contents = render_docx(assessment_report_data(_assessment()), appendices=(report.appendix,))
    text = _docx_text(contents)
    assert "explicit scenario" in text
    assert "No further climate scaling" in text
    assert str(result.raw_volume_imbalance_m3) in text
    assert "review_required" in text
    with pytest.raises(ValueError, match="nonblank"):
        gtsmr_spatial_report_data(result, event_reference="")


def _template(*, missing: bool = False, nonempty: bool = False) -> bytes:
    from docx.enum.style import WD_STYLE_TYPE

    template = Document()
    template.sections[0].gutter = Mm(10)
    template.sections[0].header.paragraphs[0].text = "Synthetic Engineering"
    template.sections[0].footer.paragraphs[0].text = "For review"
    for name in ("Caption Table", "Caption Figure"):
        if missing and name == "Caption Figure":
            continue
        template.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)  # pyright: ignore[reportUnknownMemberType]
    if nonempty:
        template.add_paragraph("Unrelated content")
    buffer = io.BytesIO()
    template.save(buffer)
    return buffer.getvalue()


def test_named_template_preserves_report_and_branding() -> None:
    from hashlib import sha256

    report = assessment_report_data(_assessment())
    template = _template()
    original = Document(io.BytesIO(render_docx(report, full_worksheet=True)))
    result = Document(io.BytesIO(render_docx(report, template=template, full_worksheet=True)))
    assert result.core_properties.identifier == "sha256:" + sha256(template).hexdigest()
    assert result.sections[0].header.paragraphs[0].text == "Synthetic Engineering"
    assert result.sections[0].footer.paragraphs[0].text == "For review"
    assert result.sections[0].left_margin == result.sections[0].right_margin == Twips(Mm(25).twips)
    assert result.sections[0].page_width == Twips(Mm(210).twips)
    assert result.sections[0].page_height == Twips(Mm(297).twips)
    assert result.sections[0].gutter == 0
    assert any(p.text.startswith("Table 1. ") for p in result.paragraphs)
    assert [[c.text for row in t.rows for c in row.cells] for t in original.tables] == [
        [c.text for row in t.rows for c in row.cells] for t in result.tables
    ]
    assert not Document(io.BytesIO(template)).tables
    for invalid in (b"bad", _template(missing=True), _template(nonempty=True)):
        with pytest.raises(ValueError):
            render_docx(report, template=invalid)


@pytest.mark.parametrize("part", ["[Content_Types].xml", "word/styles.xml", "docProps/core.xml"])
def test_unreadable_template_parts(part: str) -> None:
    corrupt = io.BytesIO()
    with ZipFile(io.BytesIO(_template())) as original, ZipFile(corrupt, "w") as output:
        for item in original.namelist():
            output.writestr(item, b"<broken" if item == part else original.read(item))
    with pytest.raises(ValueError, match="Unreadable Word template"):
        render_docx(assessment_report_data(_assessment()), template=corrupt.getvalue())
