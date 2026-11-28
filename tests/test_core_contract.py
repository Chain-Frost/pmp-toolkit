"""Synthetic contract tests; no admitted BoM resources or calculations."""

from dataclasses import FrozenInstanceError, replace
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
        replace(calculated, depths=(DepthEstimate(900, adopted_mm=12.0),))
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
