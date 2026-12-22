"""Independent synthetic historical comparison controls for #98."""

import csv
import io
import json
from dataclasses import replace
from math import inf, nextafter

import pytest

from pmp_toolkit.core.codec import result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    DepthEstimate,
    ManualCatchment,
    Method,
    MethodCaseResult,
    RawDepth,
    ReviewStatus,
    Season,
    SeasonKind,
)
from pmp_toolkit.historical import ComparisonReport, HistoricalDepth, compare_history, read_history

_HEADER = (
    "schema,study_id,edition,locator,catchment_id,geometry_reference,area_km2,case_id,method,season,"
    "duration_s,climate_basis,stage,component,adoption,depth,unit,resolution\n"
)
_LINE = (
    'pmp-history/1,S,2001,"p2, T1",A,polygon-1,20,east,gtsmr,annual,'
    "86400,historical,adjusted,,not_adopted,12.30,cm,0.01\n"
)
_BASE = read_history(_HEADER + _LINE)[0]
_CASE = MethodCaseResult(
    "east",
    Method.GTSMR,
    Season(SeasonKind.ANNUAL),
    Applicability.APPLICABLE,
    Availability.READY,
    CalculationStatus.COMPUTED,
    ReviewStatus.ADOPTED,
    zone_id="E",
    depths=(
        DepthEstimate(86400, (RawDepth("core", 120), RawDepth("outer", 128)), 124, 120, 125, 130),
        DepthEstimate(172800, adjusted_mm=180),
    ),
    adoption_reference="adoption-1",
)
_RESULT = AssessmentResult(AssessmentRequest(ManualCatchment(20.0)), (_CASE,), "fixture")


def _compare(*rows: HistoricalDepth, result: AssessmentResult = _RESULT) -> ComparisonReport:
    return compare_history(result, rows, catchment_id="A", geometry_reference="polygon-1", area_km2=20)


def test_source_precision_signed_difference_and_offline_order() -> None:
    before = result_to_json(_RESULT)
    zero = replace(_BASE, locator="zero", depth="0")
    high = replace(_BASE, locator="high", depth="0.125", unit="m", resolution="0.002")
    report = _compare(_BASE, high, zero)
    reversed_report = _compare(zero, high, _BASE)
    assert result_to_json(_RESULT) == before
    assert report.to_json() == reversed_report.to_json()
    assert report.to_csv() == reversed_report.to_csv()
    matched = {row.source.locator: row for row in report.rows}
    row = matched["p2, T1"]
    assert row.status == "matched" and row.difference_mm == 1
    assert row.relative_difference == pytest.approx(1 / 123)
    assert row.within_half_step is False and row.source.half_step_mm == 0.05
    assert matched["high"].difference_mm == -1 and matched["high"].within_half_step is True
    assert matched["zero"].relative_difference is None and matched["zero"].difference_mm == 124
    assert any(d.duration_s == 172800 for d in report.unpaired)
    assert json.loads(report.to_json())["schema"] == "pmp-comparison/1"
    records = list(csv.DictReader(io.StringIO(report.to_csv())))
    assert records[1]["depth"] == "12.30" and records[1]["reference_mm"] == "123.0"
    assert records[-1]["relative_difference"] == ""


@pytest.mark.parametrize(
    ("stage", "component", "adoption", "expected"),
    [
        ("raw", "core", "not_adopted", 120),
        ("raw", "outer", "not_adopted", 128),
        ("preliminary_rounded", "", "not_adopted", 120),
        ("candidate", "", "not_adopted", 125),
        ("adopted", "", "adopted", 130),
    ],
)
def test_specific_stage(stage: str, component: str, adoption: str, expected: int) -> None:
    row = replace(_BASE, stage=stage, component=component, adoption=adoption)
    assert _compare(row).rows[0].toolkit_mm == expected


def test_preserve_every_incompatible_row() -> None:
    rows = (
        replace(_BASE, geometry_reference="other"),
        replace(_BASE, area_km2=20.0001),
        replace(_BASE, catchment_id="B"),
        replace(_BASE, season="monthly-03"),
        replace(_BASE, climate_basis=""),
        replace(_BASE, climate_basis="2050"),
        replace(_BASE, method="wctas"),
        replace(_BASE, stage="adopted"),
        replace(_BASE, stage="raw"),
        replace(_BASE, stage="candidate_rounded"),
    )
    report = _compare(*rows)
    assert len(report.rows) == len(rows)
    assert all(r.status == "incompatible" and r.reason and r.toolkit_mm is None for r in report.rows)
    with pytest.raises(ValueError, match="Area"):
        compare_history(_RESULT, rows, catchment_id="A", geometry_reference="polygon-1", area_km2=30)


def test_duplicate_conflict_and_case_mapping() -> None:
    result = replace(_RESULT, cases=(_CASE, replace(_CASE, case_id="west", zone_id="W")))
    ambiguous = replace(_BASE, case_id="")
    assert _compare(ambiguous, result=result).rows[0].status == "ambiguous"
    assert _compare(_BASE, result=result).rows[0].case_id == "east"
    for duplicate in (_BASE, replace(_BASE, depth="99"), replace(_BASE, case_id="", depth="9999")):
        assert [r.status for r in _compare(_BASE, duplicate).rows] == ["ambiguous", "ambiguous"]


def test_case_blocked_partial_or_absent() -> None:
    partial = replace(
        _CASE,
        calculation=CalculationStatus.PARTIAL,
        review=ReviewStatus.REVIEW_REQUIRED,
        depths=(DepthEstimate(86400, adjusted_mm=200),),
        adoption_reference=None,
    )
    blocked = replace(partial, calculation=CalculationStatus.BLOCKED, depths=())
    missing = replace(_BASE, duration_s=172800)
    compared = _compare(_BASE, missing, result=replace(_RESULT, cases=(partial,)))
    assert [r.status for r in compared.rows] == ["matched", "unmatched"]
    assert compared.rows[0].calculation == "partial"
    assert _compare(_BASE, result=replace(_RESULT, cases=(blocked,))).rows[0].calculation == "blocked"
    assert _compare(replace(_BASE, case_id="unknown")).rows[0].status == "unmatched"


@pytest.mark.parametrize(
    "document",
    [
        "",
        _HEADER,
        _HEADER + _LINE.replace("/1", "/2"),
        _HEADER + _LINE.replace("86400", "1.2"),
        _HEADER + _LINE.replace("12.30", "NaN"),
        _HEADER + _LINE.replace("cm", "ft"),
        _HEADER + _LINE + "invalid\n",
        _HEADER + _LINE.replace("0.01", "0"),
        _HEADER + _LINE.replace("12.30", "-1"),
    ],
)
def test_malformed_csv_fails_whole_import(document: str) -> None:
    with pytest.raises(ValueError, match="History"):
        read_history(document)


def test_review_table_preserves_json_and_escapes_formula_labels() -> None:
    report = _compare(replace(_BASE, study_id="=S", unit="in", depth="5"))
    assert report.rows[0].source.depth_mm == 127
    assert json.loads(report.to_json())["rows"][0]["source"]["study_id"] == "=S"
    assert list(csv.DictReader(io.StringIO(report.to_csv())))[0]["study_id"] == "'=S"


@pytest.mark.parametrize(
    ("unit", "depth", "low", "high"), [("cm", "10.06", 100.55, 100.65), ("mm", "16.01", 16.005, 16.015)]
)
def test_printed_half_step_boundaries(unit: str, depth: str, low: float, high: float) -> None:
    row = replace(_BASE, unit=unit, depth=depth)
    for number, expected in ((low, True), (high, True), (nextafter(low, -inf), False), (nextafter(high, inf), False)):
        case = replace(_CASE, depths=(DepthEstimate(86400, adjusted_mm=number, adopted_mm=120),))
        assert _compare(row, result=replace(_RESULT, cases=(case,))).rows[0].within_half_step is expected
