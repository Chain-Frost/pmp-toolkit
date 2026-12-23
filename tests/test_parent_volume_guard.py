"""Independent parent-target closure controls for design storm preparation."""

import csv
import io
import json
from dataclasses import replace
from math import fsum

import pytest
from pyrorb.rorb_codec import parse_design_stm

from pmp_toolkit.core.models import Method, SeasonKind
from pmp_toolkit.model_reporting import model_export_report_data
from pmp_toolkit.rainfall.gtsmr_spatial import GTSMRSpatialResult, SelectedGrossDepth, TAFSubarea, distribute_taf
from pmp_toolkit.rainfall.model_exports import (
    ParentGrossTarget,
    design_storm_from_spatial_depths,
    render_rorb_stm,
    render_tuflow_csv,
    storm_from_spatial_depths,
)
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern


def _receipts(result: GTSMRSpatialResult) -> tuple[SubareaGrossDepth, ...]:
    return tuple(
        SubareaGrossDepth(
            row.identifier,
            "synthetic-" + row.identifier,
            row.area_km2,
            row.raw_depth_mm * row.area_km2,
            normalisation_factor=1.0 if result.normalization_factor is None else result.normalization_factor,
        )
        for row in result.subareas
    )


def _selection() -> SelectedPattern:
    pattern = TemporalPattern(
        "p", "individual", 100, 86400, "synthetic", (0.0, 0.25, 0.5, 0.75, 1.0), (0.0, 0.0, 0.25, 0.25, 1.0)
    )
    return SelectedPattern(Method.GTSMR, "coastal", SeasonKind.ANNUAL, 86400, 4.0, pattern)


@pytest.mark.parametrize("scale", [1.0, 1.2])
def test_unequal_area_taf_design_guard_preserves_normalized_historical_and_scenario(scale: float) -> None:
    depth = 100.0 * scale
    kind = "historical" if scale == 1 else "scenario"
    parent = ParentGrossTarget("event", kind, "independent selected depth", 86400, 4.0, depth)
    selected = SelectedGrossDepth(86400, depth, parent.depth_reference, None if scale == 1 else "upstream factor")
    children = (TAFSubarea("A", 1.0, 1.0), TAFSubarea("B", 3.0, 2.0))
    selection = _selection()
    raw = distribute_taf(selected, 4.0, 1.5, children)
    raw_receipts = _receipts(raw)
    diagnostic = storm_from_spatial_depths(
        event_id=parent.event_id,
        depth_kind=kind,
        depth_reference=parent.depth_reference,
        subareas=raw_receipts,
        duration_seconds=86400,
        selection=selection,
        timestep_seconds=21600,
    )
    assert diagnostic.total_volume_m3 == pytest.approx(depth * 14 / 3 * 1000, rel=1e-12)
    assert not diagnostic.parent_target_verified
    assert json.loads(model_export_report_data(diagnostic).manifest_json)["evidence"]["use"] == "diagnostic_only"
    with pytest.raises(ValueError, match="gross volume.*parent target"):
        design_storm_from_spatial_depths(
            parent=parent, subareas=raw_receipts, selection=selection, timestep_seconds=21600
        )

    normalized = distribute_taf(selected, 4.0, 1.5, children, normalization_reference="HRS8 Eq. (11)")
    receipts = _receipts(normalized)
    storm = design_storm_from_spatial_depths(
        parent=parent, subareas=receipts, selection=selection, timestep_seconds=21600
    )
    assert normalized.normalization_factor == pytest.approx(6 / 7, rel=1e-12)
    assert storm.parent_target == parent and storm.parent_target_verified
    assert storm.depth_kind == kind
    assert storm.time_edges_seconds == (0, 21600, 43200, 64800, 86400)
    assert tuple(area.subarea_id for area in storm.subareas) == ("A", "B")
    assert tuple(area.area_km2 for area in storm.subareas) == (1.0, 3.0)
    expected_depths = (4 * depth / 7, 8 * depth / 7)
    assert tuple(area.gross_depth_mm for area in storm.subareas) == pytest.approx(expected_depths, rel=1e-12)
    for area, expected in zip(storm.subareas, expected_depths, strict=True):
        assert area.depths_mm == pytest.approx((0, expected / 4, 0, expected * 3 / 4), rel=1e-12)
        assert area.depths_mm[0] == area.depths_mm[2] == 0
    assert storm.total_volume_m3 == pytest.approx(4 * depth * 1000, rel=1e-12)
    rorb = render_rorb_stm(storm, ("B", "A"), 200, title="Synthetic normalized TAF")
    parsed = parse_design_stm(rorb.payload).model
    assert tuple(map(float, parsed.depths_mm)) == pytest.approx(expected_depths[::-1], rel=1e-12)
    tuflow = render_tuflow_csv(storm, (("B", "rain_B"), ("A", "rain_A")))
    rows = list(csv.DictReader(io.StringIO(tuflow.to_csv())))
    assert tuflow.boundary.time_edges_seconds == storm.time_edges_seconds
    assert tuflow.boundary.trailing_zero_added
    assert tuple(float(row["rain_A"]) for row in rows[1:5]) == storm.subareas[0].depths_mm
    assert tuple(float(row["rain_B"]) for row in rows[1:5]) == storm.subareas[1].depths_mm
    assert float(rows[-1]["rain_A"]) == float(rows[-1]["rain_B"]) == 0
    volume = fsum((float(row["rain_A"]) + 3 * float(row["rain_B"])) * 1000 for row in rows)
    assert volume == pytest.approx(parent.volume_m3, rel=1e-12)
    evidence = json.loads(model_export_report_data(storm, rorb=rorb, tuflow=tuflow).manifest_json)["evidence"]
    assert evidence["parent_target_verification"] == "verified"
    assert evidence["use"] == "design_candidate"
    assert evidence["parent_target_area_km2"] == 4
    assert evidence["parent_target_gross_depth_mm"] == depth
    assert evidence["parent_target_volume_m3"] == pytest.approx(volume, rel=1e-12)
    assert evidence["review"] == "review_required"


def test_parent_target_refuses_wrong_area_duration_depth_and_identity() -> None:
    parent = ParentGrossTarget("event", "historical", "independent receipt", 86400, 4.0, 100.0)
    receipts = (SubareaGrossDepth("A", "a", 1.0, 100), SubareaGrossDepth("B", "b", 3.0, 300))
    selection = _selection()
    storm = design_storm_from_spatial_depths(
        parent=parent, subareas=receipts, selection=selection, timestep_seconds=21600
    )
    assert storm.parent_target_verified
    for target, message in (
        (replace(parent, area_km2=5.0), "physical area"),
        (replace(parent, duration_seconds=43200), "duration"),
        (replace(parent, gross_depth_mm=110.0), "gross volume"),
        (replace(parent, gross_depth_mm=0.0), "gross volume"),
    ):
        with pytest.raises(ValueError, match=message):
            design_storm_from_spatial_depths(
                parent=target, subareas=receipts, selection=selection, timestep_seconds=21600
            )
    with pytest.raises(ValueError, match="identity"):
        replace(storm, event_id="different event")
    with pytest.raises(ValueError, match="identity"):
        replace(storm, depth_kind="scenario")
    with pytest.raises(ValueError, match="identity"):
        replace(storm, depth_reference="different parent receipt")
    with pytest.raises(ValueError, match="finite"):
        replace(parent, gross_depth_mm=float("inf"))
    with pytest.raises(ValueError, match="finite"):
        replace(parent, area_km2=True)
    with pytest.raises(ValueError, match="positive"):
        replace(parent, area_km2=0.0)


def test_zero_depth_closes_to_independent_zero_target() -> None:
    parent = ParentGrossTarget("dry", "historical", "independent zero target", 86400, 4.0, 0.0)
    storm = design_storm_from_spatial_depths(
        parent=parent,
        subareas=(SubareaGrossDepth("A", "a", 1.0, 0.0), SubareaGrossDepth("B", "b", 3.0, 0.0)),
        selection=_selection(),
        timestep_seconds=21600,
    )
    assert storm.parent_target_verified
    assert storm.total_volume_m3 == parent.volume_m3 == 0
    assert storm.mean_depth_mm == 0


def test_spatial_scaling_evidence_survives_and_cannot_be_relabelled() -> None:
    target = ParentGrossTarget("area", "scenario", "selected", 86400, 4.0, 100.0)
    receipts = (
        SubareaGrossDepth("A", "a", 1, 50, normalisation_factor=2),
        SubareaGrossDepth("B", "b", 3, 240, climate_factor=1.25),
    )
    storm = design_storm_from_spatial_depths(
        parent=target, subareas=receipts, selection=_selection(), timestep_seconds=21600
    )
    assert storm.spatial_depths == receipts
    assert storm.mean_depth_mm == 100
    source = json.loads(model_export_report_data(storm).manifest_json)["storm"]["spatial_depths"]
    assert source[0]["normalisation_factor"] == 2
    assert source[1]["climate_factor"] == 1.25
    with pytest.raises(ValueError, match="Historical rainfall"):
        replace(storm, depth_kind="historical", parent_target=replace(target, depth_kind="historical"))
    with pytest.raises(ValueError, match="ordered subarea"):
        replace(storm, spatial_depths=receipts[::-1])
    with pytest.raises(ValueError, match="Historical rainfall"):
        design_storm_from_spatial_depths(
            parent=replace(target, depth_kind="historical"),
            subareas=receipts,
            selection=_selection(),
            timestep_seconds=21600,
        )


def test_spatial_design_requires_an_explicit_partition() -> None:
    parent = ParentGrossTarget("event", "historical", "synthetic", 86400, 4.0, 100)
    with pytest.raises(ValueError, match="immutable tuple"):
        design_storm_from_spatial_depths(
            parent=parent,
            subareas=None,  # pyright: ignore[reportArgumentType]
            selection=_selection(),
            timestep_seconds=21600,
        )
