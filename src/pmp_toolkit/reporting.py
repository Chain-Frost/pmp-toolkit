"""Deterministic engineering worksheets from canonical results; no rainfall calculations."""

import csv
import io
import json
from dataclasses import asdict, dataclass
from html import escape
from typing import cast

from pmp_toolkit.core.codec import result_to_json
from pmp_toolkit.core.models import AssessmentResult, DepthEstimate
from pmp_toolkit.rainfall.envelope import AdoptedEnvelope, EnvelopeResult, ScenarioEnvelope


@dataclass(frozen=True, slots=True)
class ReportBundle:
    """UTF-8 report contents. The caller controls the output directory and sharing."""

    manifest_json: str
    depths_csv: str
    worksheet_html: str


@dataclass(frozen=True, slots=True)
class _Row:
    record_id: str
    calculation: str
    review: str
    duration_s: int | None
    stage: str
    component: str | None
    depth_mm: float | None


@dataclass(frozen=True, slots=True)
class _Section:
    name: str
    evidence: object
    rows: tuple[_Row, ...]


_COLUMNS = ("record_id", "calculation", "review", "duration_s", "stage", "component", "depth_mm")


def _rows(
    record_id: str,
    calculation: str,
    review: str,
    depths: tuple[DepthEstimate, ...],
    requested: tuple[int, ...] | None = None,
    rounded: dict[int, float] | None = None,
) -> tuple[_Row, ...]:
    result: list[_Row] = []
    by_duration = {depth.duration_s: depth for depth in depths}
    if len(by_duration) != len(depths):
        raise ValueError("duplicate report duration")
    durations = sorted(set(by_duration) | set(requested or ()))
    if rounded is not None and set(rounded) != set(by_duration):
        raise ValueError("rounded candidate durations do not match canonical depths")
    for duration in durations:
        depth = by_duration.get(duration)
        if depth is None:
            result.append(_Row(record_id, calculation, review, duration, "no_estimate", None, None))
            continue
        for raw in depth.raw_depths:
            result.append(_Row(record_id, calculation, review, duration, "raw", raw.component, raw.depth_mm))
        for stage, value in (
            ("adjusted", depth.adjusted_mm),
            ("preliminary_rounded", depth.preliminary_rounded_mm),
            ("candidate", depth.candidate_mm),
            ("adopted", depth.adopted_mm),
        ):
            result.append(_Row(record_id, calculation, review, duration, stage, None, value))
        if rounded is not None:
            result.append(_Row(record_id, calculation, review, duration, "candidate_rounded", None, rounded[duration]))
    if not durations:
        result.append(_Row(record_id, calculation, review, None, "no_estimate", None, None))
    return tuple(result)


def _values(row: _Row) -> tuple[str | int | float | None, ...]:
    return (row.record_id, row.calculation, row.review, row.duration_s, row.stage, row.component, row.depth_mm)


def _csv(sections: tuple[_Section, ...]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(_COLUMNS)
    for section in sections:
        writer.writerows(_values(row) for row in section.rows)
    return stream.getvalue()


def _cell(value: object) -> str:
    return escape("Not recorded" if value is None else str(value))


def _table(headers: tuple[str, ...], rows: list[tuple[object, ...]]) -> str:
    head = "".join(f'<th scope="col">{escape(label)}</th>' for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{_cell(value)}</td>" for value in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _fields(value: object, path: str = "") -> list[tuple[object, ...]]:
    """Display the actual evidence record, including nested fields and nulls."""
    if isinstance(value, dict):
        mapping = cast(dict[str, object], value)
        if not mapping:
            return [(path, "None recorded")]
        return [
            row for key, item in sorted(mapping.items()) for row in _fields(item, f"{path}.{key}" if path else key)
        ]
    if isinstance(value, (list, tuple)):
        sequence = cast(tuple[object, ...] | list[object], value)
        if not sequence:
            return [(path, "None recorded")]
        return [row for index, item in enumerate(sequence, 1) for row in _fields(item, f"{path}[{index}]")]
    return [(path, value)]


_STYLE = """
@page { size: A4; margin: 15mm; }
* { box-sizing: border-box; }
body { font: 11pt/1.4 Arial, sans-serif; color: #17222d; max-width: 1100px; margin: 24px auto; padding: 0 12px; }
h1 { font-size: 23pt; margin: 0 0 8px; }
h2 { font-size: 16pt; border-bottom: 2px solid #365b73; padding-bottom: 4px; }
h3 { font-size: 12pt; }
h2, h3 { break-after: avoid; }
p { margin: 8px 0; }
.notice { border: 1px solid #566b7b; border-left: 5px solid #365b73; padding: 10px; }
table { border-collapse: collapse; width: 100%; table-layout: fixed; margin: 8px 0 16px; font-size: 9pt; }
th, td { border: 1px solid #aab3ba; text-align: left; padding: 5px; vertical-align: top; overflow-wrap: anywhere; }
th { background: #eaf0f4; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
.evidence th:first-child { width: 40%; }
.depths th:nth-child(1) { width: 14%; }
.depths th:nth-child(2) { width: 28%; }
.depths th:nth-child(4) { width: 28%; }
@media print { body { margin: 0; padding: 0; max-width: none; } .record { break-before: page; } }
"""


def _html(title: str, evidence: object, sections: tuple[_Section, ...]) -> str:
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        f"<title>{escape(title)}</title><style>{_STYLE}</style></head><body>",
        f"<h1>{escape(title)}</h1>",
        '<p class="notice">Engineering review required unless explicitly recorded as adopted. '
        "A calculated or rounded candidate is not an adopted design value. "
        "Not recorded means unavailable or not supplied, never zero. "
        "Dataset identifiers and notice references do not establish permission to redistribute. "
        "Check source notices and the complete engineering record before use.</p>",
        '<h2>Assessment evidence</h2><div class="evidence">',
        _table(("Field", "Recorded value"), _fields(evidence)),
        "</div>",
    ]
    if not sections:
        parts.append("<p>No method cases recorded; no depth estimates available.</p>")
    for section in sections:
        depth_rows: list[tuple[object, ...]] = [
            (row.duration_s, row.stage, row.component, row.depth_mm) for row in section.rows
        ]
        first = section.rows[0]
        parts.extend(
            [
                '<section class="record">',
                f"<h2>{escape(section.name)}</h2>",
                f"<p>Calculation: <strong>{escape(first.calculation)}</strong>; "
                f"review: <strong>{escape(first.review)}</strong></p>",
                '<h3>Depth estimates</h3><div class="depths">',
                _table(("Duration (s)", "Stage", "Component", "Depth (mm)"), depth_rows),
                '</div><h3>Method and provenance evidence</h3><div class="evidence">',
                _table(("Field", "Recorded value"), _fields(section.evidence)),
                "</div></section>",
            ]
        )
    parts.append("</body></html>\n")
    return "\n".join(parts)


def _bundle(title: str, kind: str, canonical: object, evidence: object, sections: tuple[_Section, ...]) -> ReportBundle:
    manifest = json.dumps(
        {"schema_version": 1, "kind": "assessment_report", "source_kind": kind, "record": canonical},
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return ReportBundle(manifest + "\n", _csv(sections), _html(title, evidence, sections))


def render_assessment(result: AssessmentResult) -> ReportBundle:
    """Render common results, retaining every case and explicitly requested missing duration.

    The JSON embeds the unmodified versioned common result. No resolved geometry,
    source pages, adoption or other evidence is inferred from the input request.
    """
    canonical: object = json.loads(result_to_json(result))
    evidence = asdict(result)
    del evidence["cases"]
    sections: list[_Section] = []
    for case in result.cases:
        case_evidence = asdict(case)
        del case_evidence["depths"]
        sections.append(
            _Section(
                case.case_id,
                case_evidence,
                _rows(case.case_id, case.calculation, case.review, case.depths, result.request.durations_s),
            )
        )
    return _bundle("PMP assessment worksheet", "assessment_result", canonical, evidence, tuple(sections))


def _historical_section(result: EnvelopeResult | AdoptedEnvelope) -> _Section:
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
    return _Section(
        "Historical envelope",
        evidence,
        _rows("historical", "computed", review, result.depths, rounded=rounded),
    )


def render_envelope(result: EnvelopeResult | AdoptedEnvelope | ScenarioEnvelope) -> ReportBundle:
    """Render a canonical envelope, keeping historical, adopted and scenario stages distinct.

    Render this separately from common results until a workflow receipt binds
    the exact source cases and catchment identity. No scenario factors are inferred.
    """
    sections: tuple[_Section, ...]
    if isinstance(result, ScenarioEnvelope):
        historical = result.historical
        if not result.depths_mm or len({duration for duration, _ in result.depths_mm}) != len(result.depths_mm):
            raise ValueError("missing or duplicate scenario duration")
        evidence = {
            "scenario_reference": result.scenario_reference,
            "diagnostics": tuple(asdict(item) for item in result.diagnostics),
        }
        scenario = _Section(
            "Climate scenario (not adopted)",
            evidence,
            tuple(
                _Row("scenario", "computed", "review_required", duration, "scenario", None, depth)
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
