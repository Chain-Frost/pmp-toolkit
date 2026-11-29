"""Synthetic reporting checks: canonical precision, missing stages and provenance."""

import csv
import io
import json
from dataclasses import asdict
from typing import cast

from pmp_toolkit.core.codec import result_from_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    DepthEstimate,
    Diagnostic,
    ManualCatchment,
    Method,
    MethodCaseResult,
    PackReference,
    ParameterValue,
    RawDepth,
    ResourceReference,
    ReviewStatus,
    Season,
    SeasonKind,
    Severity,
)
from pmp_toolkit.rainfall.envelope import adopt_envelope, check_scenario_envelope, fit_duration_envelope
from pmp_toolkit.reporting import render_assessment, render_envelope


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


def test_assessment_roundtrip_precision_and_determinism() -> None:
    result = _assessment()
    bundle = render_assessment(result)
    assert bundle == render_assessment(result)
    record = _manifest(bundle.manifest_json)["record"]
    assert result_from_json(json.dumps(record)) == result
    rows = _csv(bundle.depths_csv)
    raw = next(row for row in rows if row["stage"] == "raw")
    assert raw["component"] == "rough"
    assert float(raw["depth_mm"]) == result.cases[0].depths[0].raw_depths[0].depth_mm
    adjusted = next(row for row in rows if row["stage"] == "adjusted")
    assert float(adjusted["depth_mm"]) == result.cases[0].depths[0].adjusted_mm
    assert all(row["depth_mm"] == "" for row in rows if row["stage"] == "adopted")
    missing = [(row["record_id"], row["duration_s"]) for row in rows if row["stage"] == "no_estimate"]
    assert missing == [("synthetic<&>", "7200"), ("blocked", "3600"), ("blocked", "7200")]


def test_worksheet_evidence_and_escaping() -> None:
    html = render_assessment(_assessment()).worksheet_html
    for expected in (
        "synthetic&lt;&amp;&gt;",
        "Missing duration &lt;script&gt;alert(1)&lt;/script&gt;",
        "review_required",
        "partial",
        "blocked",
        "test-resource",
        "source-1",
        "NOTICE",
        "manual evidence",
        "Not recorded",
        "@page",
        str(42.123456789012345),
    ):
        assert expected in html
    assert "<script>" not in html
    assert "not an adopted design value" in html


def test_empty_assessment_has_visible_absence() -> None:
    result = AssessmentResult(AssessmentRequest(ManualCatchment(1.0)), (), "synthetic")
    bundle = render_assessment(result)
    assert _csv(bundle.depths_csv) == []
    assert "No method cases recorded" in bundle.worksheet_html


def test_envelope_preserves_candidate_rounded_adopted_and_scenario() -> None:
    candidate = fit_duration_envelope(
        (),
        (DepthEstimate(86400, preliminary_rounded_mm=100), DepthEstimate(172800, preliminary_rounded_mm=130)),
        case_reference="synthetic-case",
        eligibility_reference="synthetic-eligibility",
    )
    bundle = render_envelope(candidate)
    assert bundle == render_envelope(candidate)
    rows = _csv(bundle.depths_csv)
    assert all(row["depth_mm"] == "" for row in rows if row["stage"] == "adopted")
    assert [float(row["depth_mm"]) for row in rows if row["stage"] == "candidate_rounded"] == list(
        candidate.rounded_candidate_mm
    )
    assert "synthetic-eligibility" in bundle.worksheet_html
    adopted = adopt_envelope(candidate, {86400: 110, 172800: 140}, adoption_reference="synthetic-signoff")
    scenario = check_scenario_envelope(adopted, {86400: 111.12345678901234, 172800: 150}, scenario_reference="test")
    bundle = render_envelope(scenario)
    rows = _csv(bundle.depths_csv)
    assert [float(row["depth_mm"]) for row in rows if row["stage"] == "candidate"] == [100, 130]
    assert [float(row["depth_mm"]) for row in rows if row["stage"] == "adopted"] == [110, 140]
    assert [float(row["depth_mm"]) for row in rows if row["stage"] == "scenario"] == [111.12345678901234, 150]
    assert all(row["review"] == "review_required" for row in rows if row["record_id"] == "scenario")
    assert "synthetic-signoff" in bundle.worksheet_html
    assert "Climate scenario (not adopted)" in bundle.worksheet_html
    record = _manifest(bundle.manifest_json)["record"]
    assert record == json.loads(json.dumps({"historical_kind": "adopted", "envelope": asdict(scenario)}))
