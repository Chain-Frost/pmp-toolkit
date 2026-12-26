"""Synthetic integration of qualified rule decisions and preliminary calculations."""

# Shapely's geometry helpers lack complete type information.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
import io
import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from docx import Document
from shapely.geometry import box

from pmp_toolkit.core.codec import result_from_json, result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    Availability,
    CalculationStatus,
    GeometryCatchment,
    ManualOverride,
    Method,
    ParameterValue,
    PointAreaCatchment,
    ReviewStatus,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import IncompatibleResource, TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.gis.applicability import ZoneRule
from pmp_toolkit.reporting import render_docx, rule_assessment_report_data
from pmp_toolkit.workflow import CandidateOptions, FactorRoute, assess_with_rules
from scripts.synthetic_pack import DATASET, make_pack, stage_synthetic, stage_synthetic_gsdm

X, Y = 1_147_000, -4_213_000
ANNUAL = Season(SeasonKind.ANNUAL)


@pytest.fixture
def prepared(tmp_path: Path) -> tuple[RegistrySet, ZoneRule]:
    root = tmp_path / "installed"
    registries: list[Registry] = []
    for name, stage in (("zones", stage_synthetic), ("gsdm", stage_synthetic_gsdm)):
        directory = tmp_path / name
        directory.mkdir()
        staged = directory / "staged"
        stage(staged, "0.1.0-synthetic.1")
        index, archive = make_pack(staged, directory)
        trusted = TrustedIndex(index, file_digest(index)["sha256"])
        install_pack(trusted, archive, root)
        registries.append(Registry(root, trusted, allow_synthetic=True))
    rule = ZoneRule(
        Method.GSDM,
        ANNUAL,
        "invented",
        box(X, Y, X + 10_000, Y + 10_000),
        box(X - 5_000, Y - 5_000, X + 15_000, Y + 15_000),
        (3600,),
        0,
        100,
        10,
        registries[0].reference(DATASET),
    )
    return RegistrySet(tuple(registries)), rule


def _request() -> AssessmentRequest:
    return AssessmentRequest(
        GeometryCatchment(box(X + 100, Y + 100, X + 1100, Y + 1100).wkt, "EPSG:9473"),
        methods=(Method.GSDM, Method.GSAM),
        seasons=(ANNUAL,),
        durations_s=(3600, 7200),
        overrides=tuple(
            ManualOverride(ParameterValue(name, value, unit, "invented"), "invented", Method.GSDM)
            for name, value, unit in (
                ("maximum_duration_s", 10800, "s"),
                ("eaf", 1, "dimensionless"),
                ("maf", 1, "dimensionless"),
            )
        ),
    )


def test_all_zones_and_partial_applicable_durations(prepared: tuple[RegistrySet, ZoneRule]) -> None:
    registries, rule = prepared
    other = replace(rule, zone_id="overlap")
    external = replace(rule, method=Method.GSAM, zone_id="external")
    options = {
        (Method.GSDM, ANNUAL, zone): CandidateOptions(FactorRoute.MANUAL, "invented")
        for zone in ("invented", "overlap")
    }
    run = assess_with_rules(
        _request(),
        registries,
        (rule, other, external),
        qualification_reference="invented rule evidence",
        case_options=options,
    )
    first, second, third = run.result.cases
    assert first.zone_id == "invented"
    assert second.zone_id == "overlap"
    for case in (first, second):
        assert case.applicability is Applicability.APPLICABLE
        assert case.calculation is CalculationStatus.PARTIAL
        assert case.review is ReviewStatus.REVIEW_REQUIRED
        assert len(case.depths) == 1
        assert case.depths[0].duration_s == 3600
        assert case.depths[0].adjusted_mm == 240
        assert case.depths[0].adopted_mm is None
        assert rule.resource in case.resources
        assert any(item.code == "eligible_subset" for item in case.diagnostics)
    assert third.calculation is CalculationStatus.BLOCKED
    assert third.depths == ()
    assert len(run.decisions) == 6
    assert len(run.candidates) == 2
    assert run.result.request.packs == registries.packs
    assert result_from_json(result_to_json(run.result)) == run.result
    report = rule_assessment_report_data(run)
    assert report == rule_assessment_report_data(run)
    record = json.loads(report.manifest_json)["record"]
    assert result_from_json(json.dumps(record["result"])) == run.result
    assert record["decisions"] == json.loads(json.dumps([asdict(decision) for decision in run.decisions]))
    assert record["candidates"] == json.loads(json.dumps(run.candidates, default=asdict))
    assert record["catchment"] == json.loads(json.dumps(asdict(run.catchment)))
    assert [section.applicability for section in report.sections] == [case.applicability for case in run.result.cases]
    assert sum(row.stage == "no_estimate" for row in report.depth_rows) == 4
    assert all(row.depth_mm is None for row in report.depth_rows if row.stage == "adopted")
    document = Document(io.BytesIO(render_docx(report)))
    cells = [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    assert cells.count("invented rule evidence") == 1
    values = set(cells)
    assert "eligible_subset" in values
    assert {decision.applicability.value for decision in run.decisions} <= values
    assert {decision.reason for decision in run.decisions} <= values
    assert rule.resource.resource_id in values
    assert "Caller-supplied rule evidence; independent engineering review remains required." in values
    with pytest.raises(ValueError, match="candidate identities"):
        rule_assessment_report_data(replace(run, candidates=run.candidates + run.candidates))


def test_native_rule_axes_and_missing_rules(prepared: tuple[RegistrySet, ZoneRule]) -> None:
    registries, rule = prepared
    request = replace(_request(), methods=None, seasons=None, durations_s=None)
    options = {(Method.GSDM, ANNUAL, "invented"): CandidateOptions(FactorRoute.MANUAL, "invented")}
    run = assess_with_rules(request, registries, (rule,), qualification_reference="invented", case_options=options)
    assert len(run.result.cases) == 1
    assert run.result.cases[0].calculation is CalculationStatus.COMPUTED
    assert len(run.decisions) == 1 and run.decisions[0].duration_s == 3600
    blocked = assess_with_rules(
        _request(),
        registries,
        (),
        qualification_reference="invented",
        absent_zone_availability={
            (Method.GSDM, ANNUAL): Availability.MISSING,
            (Method.GSAM, ANNUAL): Availability.NOT_ADMITTED,
        },
    )
    assert len(blocked.result.cases) == 2
    assert [case.availability for case in blocked.result.cases] == [Availability.MISSING, Availability.NOT_ADMITTED]
    assert all(case.depths == () for case in blocked.result.cases)
    report = rule_assessment_report_data(blocked)
    assert all(row.stage == "no_estimate" for row in report.depth_rows)
    assert [section.availability for section in report.sections] == [Availability.MISSING, Availability.NOT_ADMITTED]
    assert {decision.zone_availability for decision in blocked.decisions} == {
        Availability.MISSING,
        Availability.NOT_ADMITTED,
    }
    unknown = assess_with_rules(_request(), registries, (), qualification_reference="invented")
    assert all(case.availability is Availability.NOT_ASSESSED for case in unknown.result.cases)
    with pytest.raises(ValueError, match="absence for a supplied rule"):
        assess_with_rules(
            _request(),
            registries,
            (rule,),
            qualification_reference="invented",
            absent_zone_availability={(Method.GSDM, ANNUAL): Availability.MISSING},
        )


def test_boundary_and_screening_do_not_calculate(prepared: tuple[RegistrySet, ZoneRule]) -> None:
    registries, rule = prepared
    options = {(Method.GSDM, ANNUAL, "invented"): CandidateOptions(FactorRoute.MANUAL, "invented")}
    for catchment in (
        GeometryCatchment(box(X, Y + 100, X + 1000, Y + 1100).wkt, "EPSG:9473"),
        PointAreaCatchment(X + 100, Y + 100, "EPSG:9473", 1),
    ):
        request = replace(_request(), catchment=catchment, methods=(Method.GSDM,), durations_s=(3600,))
        run = assess_with_rules(request, registries, (rule,), qualification_reference="invented", case_options=options)
        (case,) = run.result.cases
        assert case.applicability is Applicability.UNCERTAIN
        assert case.calculation is CalculationStatus.BLOCKED
        assert case.depths == ()
        assert run.candidates == ()


def test_rule_identity_and_missing_case_options(prepared: tuple[RegistrySet, ZoneRule]) -> None:
    registries, rule = prepared
    request = replace(_request(), methods=(Method.GSDM,), durations_s=(3600,))
    unconfigured = assess_with_rules(request, registries, (rule,), qualification_reference="invented")
    assert unconfigured.result.cases[0].calculation is CalculationStatus.BLOCKED
    assert unconfigured.result.cases[0].applicability is Applicability.APPLICABLE
    forged = replace(rule, resource=replace(rule.resource, sha256="0" * 64))
    with pytest.raises(IncompatibleResource, match="resource does not match"):
        assess_with_rules(request, registries, (forged,), qualification_reference="invented")
