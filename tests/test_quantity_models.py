"""Quantity construction preserves the canonical assessment contracts."""

from typing import cast

import pytest

from pmp_toolkit.core.codec import request_from_json, request_to_json
from pmp_toolkit.core.models import (
    AssessmentRequest,
    CoordinateRole,
    Footprint,
    ManualCatchment,
    ManualOverride,
    Method,
    ParameterValue,
    PointAreaCatchment,
    Season,
    SeasonKind,
)
from pmp_toolkit.core.units import Quantity


def test_quantity_request_matches_legacy_request_and_wire_roundtrip() -> None:
    catchment = ManualCatchment.from_quantity(Quantity(125, "ha"))
    factor = ManualOverride.from_quantity(
        "maf", Quantity(125, "%", kind="maf"), "factor evidence", "manual", method=Method.GSDM
    )
    limit = ManualOverride.from_quantity(
        "maximum_duration_s", Quantity(2, "h"), "limit evidence", "manual", method=Method.GSDM
    )
    request = AssessmentRequest.from_quantities(
        catchment,
        methods=(Method.GSDM,),
        seasons=(Season(SeasonKind.ANNUAL),),
        durations=(Quantity(30, "min"), Quantity(1, "h")),
        overrides=(factor, limit),
    )
    legacy = AssessmentRequest(
        ManualCatchment(1.25),
        (Method.GSDM,),
        (Season(SeasonKind.ANNUAL),),
        (1800, 3600),
        (
            ManualOverride(ParameterValue("maf", 1.25, "dimensionless", "factor evidence"), "manual", Method.GSDM),
            ManualOverride(ParameterValue("maximum_duration_s", 7200, "s", "limit evidence"), "manual", Method.GSDM),
        ),
    )
    assert request == legacy
    assert request_to_json(request) == request_to_json(legacy)
    assert request_from_json(request_to_json(request)) == request
    assert AssessmentRequest.from_quantities(catchment).durations_s is None


def test_point_area_quantity_uses_existing_footprint_validation() -> None:
    assert PointAreaCatchment.from_quantity(
        150,
        -32,
        "EPSG:4283",
        Quantity(2_500_000, "m2", kind="area"),
        role=CoordinateRole.CENTROID,
        footprint=Footprint.ELLIPSE,
        aspect_ratio=2,
        orientation_deg=45,
    ) == PointAreaCatchment(150, -32, "EPSG:4283", 2.5, CoordinateRole.CENTROID, Footprint.ELLIPSE, 2, 45)
    with pytest.raises(ValueError, match="point estimate"):
        PointAreaCatchment.from_quantity(150, -32, "EPSG:4283", Quantity(0, "ha"), footprint=Footprint.CIRCLE)
    with pytest.raises(ValueError, match="area_km2"):
        ManualCatchment.from_quantity(Quantity(-1, "ha"))
    with pytest.raises(ValueError):
        ManualCatchment.from_quantity(Quantity(1, "h"))
    with pytest.raises(ValueError):
        ManualCatchment(cast(float, Quantity(1, "ha")))


@pytest.mark.parametrize(
    "durations", [(), (Quantity(0, "h"),), (Quantity(0.5, "s"),), (Quantity(1, "h"), Quantity(60, "min"))]
)
def test_quantity_request_rejects_invalid_durations(durations: tuple[Quantity, ...]) -> None:
    with pytest.raises(ValueError):
        AssessmentRequest.from_quantities(ManualCatchment(1), durations=durations)


def test_quantity_override_checks_method_parameter_and_quantity_family() -> None:
    evidence = "field evidence"
    reason = "manual input"
    assert ManualOverride.from_quantity(
        "mean_elevation_m", Quantity(250, "m", kind="elevation"), evidence, reason, method=Method.GSDM
    ).parameter == ParameterValue("mean_elevation_m", 250, "m", evidence)
    assert ManualOverride.from_quantity(
        "summer_epw_mm", Quantity(10, "cm", kind="epw"), evidence, reason, method=Method.GSAM
    ).parameter == ParameterValue("summer_epw_mm", 100, "mm", evidence)
    assert ManualOverride.from_quantity(
        "rough_fraction", Quantity(25, "%", kind="terrain_fraction"), evidence, reason, method=Method.GSDM
    ).parameter == ParameterValue("rough_fraction", 0.25, "dimensionless", evidence)
    with pytest.raises(ValueError, match="Unsupported override"):
        ManualOverride.from_quantity("maf", Quantity(1, "dimensionless"), evidence, reason, method=Method.GTSMR)
    with pytest.raises(ValueError):
        ManualOverride.from_quantity(
            "epw_mm", Quantity(50, "mm", kind="rainfall_depth"), evidence, reason, method=Method.GTSMR
        )
    with pytest.raises(ValueError):
        ManualOverride.from_quantity(
            "eaf", Quantity(1, "dimensionless", kind="maf"), evidence, reason, method=Method.GSDM
        )
    with pytest.raises(ValueError):
        ManualOverride.from_quantity("maximum_duration_s", Quantity(0.5, "s"), evidence, reason, method=Method.GSDM)
