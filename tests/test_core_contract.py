"""Synthetic contract tests; no admitted BoM resources or calculations."""

from dataclasses import FrozenInstanceError, dataclass, replace
from typing import cast

import pytest

from pmp_toolkit.core.codec import request_from_json, request_to_json, result_from_json, result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    CatchmentInput,
    DepthEstimate,
    Diagnostic,
    Footprint,
    GeometryCatchment,
    ManualCatchment,
    ManualOverride,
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

ANNUAL = Season(SeasonKind.ANNUAL)
PACK = PackReference("0.0.1-synthetic.1", "core", "a" * 64)
RESOURCE = ResourceReference(
    PACK, "synthetic.depth", "0.0.1", "synthetic.depth.v1", "b" * 64, ("source.1",), ("notices/source.md",)
)
TOOLKIT_VERSION = "0.0.0.dev0"


@pytest.mark.parametrize(
    "catchment",
    [
        VectorCatchment("catchments.gpkg", "basin", "id", ("001",)),
        GeometryCatchment("POLYGON ((0 0, 1 0, 1 1, 0 0))", "EPSG:9473"),
        PointAreaCatchment(120.0, -25.0, "EPSG:4326", 100.0),
        PointAreaCatchment(120.0, -25.0, "EPSG:4326", 0.0),
        PointAreaCatchment(
            120.0, -25.0, "EPSG:4326", 100.0, footprint=Footprint.ELLIPSE, aspect_ratio=2.0, orientation_deg=45.0
        ),
        ManualCatchment(10.0),
    ],
)
def test_request_round_trip(catchment: CatchmentInput) -> None:
    request = AssessmentRequest(
        catchment,
        methods=(Method.GSDM, Method.GTSMR),
        seasons=(ANNUAL, Season(SeasonKind.MONTHLY, 7)),
        durations_s=(900, 3600),
        overrides=(ManualOverride(ParameterValue("example", 1.0, "1", "manual.1"), "test", Method.GSDM),),
        packs=(PACK,),
    )
    assert request_from_json(request_to_json(request)) == request
    assert request_to_json(request_from_json(request_to_json(request))) == request_to_json(request)


def test_result_round_trip_preserves_distinct_cases_and_stages() -> None:
    request = AssessmentRequest(ManualCatchment(10.0), packs=(PACK,))
    calculated = MethodCaseResult(
        "example.annual",
        Method.GSDM,
        ANNUAL,
        Applicability.APPLICABLE,
        Availability.READY,
        CalculationStatus.COMPUTED,
        ReviewStatus.REVIEW_REQUIRED,
        parameters=(ParameterValue("example", 1.0, "1", "source.1"),),
        depths=(DepthEstimate(900, (RawDepth("synthetic", 10.0),), 11.0, 10.0, 12.0),),
        resources=(RESOURCE,),
    )
    blocked = MethodCaseResult(
        "other.annual",
        Method.GSAM,
        ANNUAL,
        Applicability.APPLICABLE,
        Availability.MISSING,
        CalculationStatus.BLOCKED,
        diagnostics=(Diagnostic("missing_data", Severity.ERROR, "Synthetic missing resource"),),
    )
    result = AssessmentResult(request, (calculated, blocked), TOOLKIT_VERSION)
    assert result_from_json(result_to_json(result)) == result
    assert result_to_json(result_from_json(result_to_json(result))) == result_to_json(result)
    with pytest.raises(ValueError, match="explicit adoption"):
        replace(calculated, depths=(DepthEstimate(900, adjusted_mm=12.0, adopted_mm=12.0),))
    with pytest.raises(ValueError, match="calculation stage"):
        DepthEstimate(900, adopted_mm=12.0)
    adopted = replace(
        calculated,
        review=ReviewStatus.ADOPTED,
        adoption_reference="review.1",
        depths=(DepthEstimate(900, candidate_mm=12.0, adopted_mm=12.0),),
    )
    adopted_result = AssessmentResult(request, (adopted,), TOOLKIT_VERSION)
    assert result_from_json(result_to_json(adopted_result)) == adopted_result


@pytest.mark.parametrize("area", [-1.0, float("nan"), float("inf"), cast(float, True)])
def test_invalid_area(area: float) -> None:
    with pytest.raises(ValueError):
        ManualCatchment(area)


def test_invalid_selections_and_footprints() -> None:
    with pytest.raises(ValueError):
        Season(SeasonKind.MONTHLY, 13)
    with pytest.raises(ValueError):
        Season(SeasonKind.WINTER, 7)
    with pytest.raises(ValueError):
        PointAreaCatchment(0.0, 0.0, "EPSG:4326", 0.0, footprint=Footprint.CIRCLE)
    with pytest.raises(ValueError):
        VectorCatchment("a.gpkg", feature_ids=("001",))
    with pytest.raises(ValueError):
        AssessmentRequest(ManualCatchment(1.0), methods=())
    with pytest.raises(ValueError):
        AssessmentRequest(ManualCatchment(1.0), durations_s=(900, 900))


def test_immutability_and_pack_pin() -> None:
    request = AssessmentRequest(ManualCatchment(10.0), packs=(PACK,))
    with pytest.raises(FrozenInstanceError):
        setattr(request, "packs", ())
    other = replace(RESOURCE, pack=replace(PACK, pack_version="0.0.2-synthetic.1"))
    case = MethodCaseResult(
        "case",
        Method.GSDM,
        ANNUAL,
        Applicability.APPLICABLE,
        Availability.READY,
        CalculationStatus.COMPUTED,
        depths=(DepthEstimate(900, adjusted_mm=12.0),),
        resources=(other,),
    )
    with pytest.raises(ValueError, match="requested pack"):
        AssessmentResult(request, (case,), TOOLKIT_VERSION)


def test_invalid_wire_document() -> None:
    document = request_to_json(AssessmentRequest(ManualCatchment(10.0)))
    for invalid in (
        document.replace('"schema_version":1', '"schema_version":2'),
        document.replace('"schema_version":1', '"schema_version":true'),
        document.replace('"area_km2":10.0', '"area_km2":NaN'),
        document.replace('"area_km2":10.0', '"area_km2":true'),
        document.replace('"area_km2":10.0', '"area_km2":10.0,"area_km2":11.0'),
        document.replace('"area_km2":10.0', '"area_km2":10.0,"unexpected":1'),
        document.replace('"manual"', '"unknown"'),
    ):
        with pytest.raises(ValueError):
            request_from_json(invalid)
    with pytest.raises(ValueError):
        result_from_json(document)


def test_integer_precision_and_multiple_profiles() -> None:
    spatial = replace(PACK, profile="spatial", manifest_sha256="c" * 64)
    request = AssessmentRequest(ManualCatchment(10), packs=(PACK, spatial))
    document = request_to_json(request)
    assert request_to_json(request_from_json(document)) == document
    with pytest.raises(ValueError, match="conflicting manifest"):
        AssessmentRequest(ManualCatchment(10), packs=(PACK, replace(PACK, manifest_sha256="d" * 64)))


@pytest.mark.parametrize("number", ["1e-400", "-1e-400", "1e400"])
def test_unrepresentable_json_float_is_rejected(number: str) -> None:
    document = request_to_json(AssessmentRequest(ManualCatchment(10.0)))
    with pytest.raises(ValueError, match="JSON number"):
        request_from_json(document.replace("10.0", number))


def test_exact_zero_and_nonzero_subnormal_remain_distinct() -> None:
    document = request_to_json(AssessmentRequest(ManualCatchment(10.0)))
    assert request_from_json(document.replace("10.0", "0e-400")).catchment == ManualCatchment(0)
    assert request_from_json(document.replace("10.0", "5e-324")).catchment == ManualCatchment(5e-324)


def test_implicit_resolution_rejects_conflicting_packs_across_cases() -> None:
    request = AssessmentRequest(ManualCatchment(10))
    first = MethodCaseResult(
        "first",
        Method.GSDM,
        ANNUAL,
        Applicability.APPLICABLE,
        Availability.MISSING,
        CalculationStatus.BLOCKED,
        zone_id="zone.1",
        resources=(RESOURCE,),
    )
    second = replace(first, case_id="second", zone_id="zone.2")
    valid = AssessmentResult(request, (first, second), TOOLKIT_VERSION)
    assert result_from_json(result_to_json(valid)) == valid
    conflict = replace(PACK, manifest_sha256="c" * 64)
    with pytest.raises(ValueError, match="conflicting manifest"):
        replace(valid, cases=(first, replace(second, resources=(replace(RESOURCE, pack=conflict),))))
    profile = replace(conflict, profile="spatial")
    assert replace(valid, cases=(first, replace(second, resources=(replace(RESOURCE, pack=profile),))))
    different_file = replace(RESOURCE, sha256="d" * 64)
    with pytest.raises(ValueError, match="same manifest resource"):
        replace(valid, cases=(first, replace(second, resources=(different_file,))))
    with pytest.raises(ValueError, match="same manifest resource"):
        replace(valid, cases=(replace(first, resources=(RESOURCE, different_file)),))
    notices = ("notices/source-b.md", "notices/source-a.md")
    two_sources = replace(RESOURCE, source_ids=("source.1", "source.2"), notice_paths=notices)
    reordered = replace(two_sources, notice_paths=tuple(reversed(notices)))
    result = replace(valid, cases=(replace(first, resources=(two_sources,)), replace(second, resources=(reordered,))))
    assert result_from_json(result_to_json(result)) == result
    assert two_sources.notice_paths == tuple(sorted(notices))
    different_notice = replace(two_sources, notice_paths=("notices/source-c.md",))
    with pytest.raises(ValueError, match="same manifest resource"):
        replace(result, cases=(result.cases[0], replace(second, resources=(different_notice,))))


def test_v1_rejects_extended_models() -> None:
    @dataclass(frozen=True, slots=True)
    class LabelledCatchment(ManualCatchment):
        label: str = "synthetic"

    @dataclass(frozen=True, slots=True)
    class LabelledResult(AssessmentResult):
        label: str = "synthetic"

    with pytest.raises(ValueError, match="unsupported catchment"):
        AssessmentRequest(LabelledCatchment(10))
    result = LabelledResult(AssessmentRequest(ManualCatchment(10)), (), TOOLKIT_VERSION)
    with pytest.raises(ValueError, match="without extensions"):
        result_to_json(result)


def test_result_must_account_for_explicit_selections() -> None:
    winter = Season(SeasonKind.WINTER)
    request = AssessmentRequest(
        ManualCatchment(10), methods=(Method.GSDM, Method.GTSMR), seasons=(ANNUAL, winter), durations_s=(900, 3600)
    )
    first = MethodCaseResult(
        "first",
        Method.GSDM,
        ANNUAL,
        Applicability.APPLICABLE,
        Availability.READY,
        CalculationStatus.COMPUTED,
        depths=(DepthEstimate(900, adjusted_mm=10), DepthEstimate(3600, adjusted_mm=20)),
    )
    blocked = replace(first, availability=Availability.MISSING, calculation=CalculationStatus.BLOCKED, depths=())
    second = replace(blocked, case_id="second", season=winter)
    third = replace(blocked, case_id="third", method=Method.GTSMR)
    fourth = replace(third, case_id="fourth", season=winter)
    result = AssessmentResult(request, (first, second, third, fourth), TOOLKIT_VERSION)
    assert result_from_json(result_to_json(result)) == result
    with pytest.raises(ValueError, match="requested methods"):
        replace(result, cases=(first, second))
    with pytest.raises(ValueError, match="method/season pair"):
        replace(result, cases=(first, third))
    with pytest.raises(ValueError, match="method/season pair"):
        replace(result, cases=(first, second, fourth))
    with pytest.raises(ValueError, match="duplicate method/zone/season"):
        replace(result, cases=(*result.cases, replace(first, case_id="duplicate")))
    with pytest.raises(ValueError, match="every requested duration"):
        replace(result, cases=(replace(first, depths=first.depths[:1]), second, third, fourth))
    with pytest.raises(ValueError, match="unrequested depth duration"):
        replace(result, cases=(replace(first, depths=(DepthEstimate(7200, adjusted_mm=30),)), second, third, fourth))
    partial = replace(first, calculation=CalculationStatus.PARTIAL, depths=first.depths[:1])
    assert replace(result, cases=(partial, second, third, fourth)).cases[0] == partial
    automatic = replace(request, methods=None, seasons=(winter,))
    assert AssessmentResult(automatic, (), TOOLKIT_VERSION).cases == ()
    with pytest.raises(ValueError, match="unrequested season"):
        AssessmentResult(automatic, (first,), TOOLKIT_VERSION)
