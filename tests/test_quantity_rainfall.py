from typing import cast

import pytest

from pmp_toolkit.core.models import Method, SeasonKind
from pmp_toolkit.core.units import Quantity
from pmp_toolkit.rainfall.model_exports import GrossStorm, ParentGrossTarget, SubareaRainfall
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
from pmp_toolkit.rainfall.storm import DepthKind, StormRequest


def test_storm_request_converts_to_canonical_fields() -> None:
    request = StormRequest.from_quantities(
        method=Method.GSAM,
        season=SeasonKind.ANNUAL,
        area=Quantity(100_000_000, "m2"),
        duration=Quantity(12, "h"),
        timestep=Quantity(15, "min"),
        gross_depth=Quantity(0.25, "m"),
        pattern_id="selected",
        depth_kind=DepthKind.HISTORICAL,
        depth_reference="independent parent result",
        eligibility_reference="reviewed method domain",
        zone="coastal",
        standard_area=Quantity(100, "km2"),
    )

    assert request == StormRequest(
        Method.GSAM,
        SeasonKind.ANNUAL,
        100.0,
        43_200,
        900,
        250.0,
        "selected",
        DepthKind.HISTORICAL,
        "independent parent result",
        "reviewed method domain",
        "coastal",
        100.0,
    )


def test_quantity_receipts_close_on_original_clock() -> None:
    subarea = SubareaRainfall.from_quantities(
        subarea_id="subarea",
        area=Quantity(2_000_000, "m2"),
        gross_depth=Quantity(40, "mm"),
        depths=(Quantity(10, "mm"), Quantity(0, "mm"), Quantity(30, "mm")),
    )
    spatial = SubareaGrossDepth.from_quantities(
        identifier="subarea",
        geometry_sha256="geometry-id",
        area=Quantity(2, "km2"),
        raw_volume=Quantity(20_000, "m3"),
        normalisation_factor=2.0,
        climate_factor=2.0,
    )
    parent = ParentGrossTarget.from_quantities(
        event_id="event",
        depth_kind="scenario",
        depth_reference="scenario assessment",
        duration=Quantity(2, "min"),
        area=Quantity(2, "km2"),
        gross_depth=Quantity(40, "mm"),
    )
    storm = GrossStorm.from_quantities(
        event_id="event",
        depth_kind="scenario",
        depth_reference="scenario assessment",
        time_edges=(Quantity(0, "s"), Quantity(30, "s"), Quantity(1, "min"), Quantity(2, "min")),
        subareas=(subarea,),
        parent_target=parent,
        spatial_depths=(spatial,),
    )

    assert spatial.raw_volume_mm_km2 == 20.0
    assert spatial.raw_depth_mm == 10.0
    assert spatial.normalised_depth_mm == 20.0
    assert spatial.gross_depth_mm == 40.0
    assert storm.time_edges_seconds == (0, 30, 60, 120)
    assert storm.interval_volumes_m3 == (20_000.0, 0.0, 60_000.0)
    assert storm.total_volume_m3 == parent.volume_m3 == 80_000.0
    assert storm.parent_target_verified


def test_quantity_rainfall_rejects_dimension_mismatch_and_failed_mass_closure() -> None:
    with pytest.raises(ValueError):
        SubareaRainfall.from_quantities(
            subarea_id="subarea",
            area=Quantity(2, "km2"),
            gross_depth=Quantity(4, "m3"),
            depths=(Quantity(4, "mm"),),
        )

    with pytest.raises(ValueError, match="interval depths do not match"):
        SubareaRainfall.from_quantities(
            subarea_id="subarea",
            area=Quantity(2, "km2"),
            gross_depth=Quantity(4, "mm"),
            depths=(Quantity(3, "mm"),),
        )


def test_quantity_gross_storm_rejects_invalid_clocks() -> None:
    subarea = SubareaRainfall("subarea", 2.0, 4.0, (4.0,))
    for end in (Quantity(0, "min"), Quantity(0.5, "s")):
        with pytest.raises(ValueError):
            GrossStorm.from_quantities(
                event_id="event",
                depth_kind="historical",
                depth_reference="assessment",
                time_edges=(Quantity(0, "s"), end),
                subareas=(subarea,),
            )


def test_volume_scales_once_and_rejects_unlabelled_inputs() -> None:
    area = Quantity(1, "km2")
    row = SubareaGrossDepth.from_quantities(
        identifier="a", geometry_sha256="fixture", area=area, raw_volume=Quantity(0.1, "L")
    )
    assert row.raw_volume_mm_km2 == 1e-7
    with pytest.raises(ValueError, match="depths"):
        SubareaRainfall.from_quantities(
            subarea_id="a", area=area, gross_depth=Quantity(1, "mm"), depths=(cast(Quantity, 1),)
        )
