"""Reopen synthetic complete storms through the existing gross rainfall writers."""

import csv
from fractions import Fraction
from pathlib import Path

import pytest
from pyrorb.rorb_codec import parse_design_stm, parse_direct_design_stm

from pmp_toolkit.rainfall.complete_storm import compose_complete_storm, compose_hrs6_storm
from pmp_toolkit.rainfall.model_exports import (
    GrossStorm,
    ParentGrossTarget,
    SubareaRainfall,
    render_rorb_stm,
    render_tuflow_csv,
)


def _components(*, uniform_preburst: bool = False) -> tuple[GrossStorm, GrossStorm]:
    # Independent targets over 5 km². Each component uses a 15-minute clock.
    preburst = GrossStorm(
        "site-1",
        "scenario",
        "antecedent receipt",
        (0, 900, 1800),
        (
            SubareaRainfall("B", 3, 2, (0.5, 1.5)) if uniform_preburst else SubareaRainfall("B", 3, 6, (1.5, 4.5)),
            SubareaRainfall("A", 2, 2, (0.5, 1.5)),
        ),
        parent_target=ParentGrossTarget(
            "site-1", "scenario", "antecedent receipt", 1800, 5, 2 if uniform_preburst else 4.4
        ),
    )
    burst = GrossStorm(
        "site-1",
        "scenario",
        "scaled burst receipt",
        (0, 900, 1800, 2700),
        (SubareaRainfall("B", 3, 30, (12, 0, 18)), SubareaRainfall("A", 2, 10, (4, 0, 6))),
        parent_target=ParentGrossTarget("site-1", "scenario", "scaled burst receipt", 2700, 5, 22),
    )
    return preburst, burst


def test_complete_storm_reopened_component_volumes_and_clocks(tmp_path: Path) -> None:
    preburst, burst = _components()
    complete = compose_complete_storm(
        preburst=preburst, burst=burst, dry_gap_seconds=1800, applicability_reference="synthetic two-bin gap"
    )
    storm = complete.gross_storm
    assert complete.burst_start_seconds == 3600
    assert storm.parent_target_verified and storm.depth_kind == "scenario"
    stm = tmp_path / "site.stm"
    boundary = tmp_path / "site.csv"
    render_rorb_stm(storm, ("A", "B"), 200, title=storm.event_id).write_stm(stm)
    render_tuflow_csv(storm, (("B", "Rain_B"), ("A", "Rain_A"))).write_csv(boundary)

    # Decode the single DESIGN pattern in CATG order, opposite to the input order.
    model = parse_design_stm(stm.read_bytes()).model
    assert model.title == "site-1" and model.start_increment == 0
    assert Fraction(model.timestep_hours) * 3600 == 900
    assert model.depths_mm == (12, 36)
    weights = tuple(Fraction(w) for w in model.percentages)
    rorb = tuple(tuple(Fraction(total) * w / sum(weights) for w in weights) for total in model.depths_mm)

    # STEPPED depths belong to the preceding interval. The final zero is a boundary only.
    with boundary.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert tuple(Fraction(row["Time_hours"]) * 3600 for row in rows) == tuple(range(0, 7201, 900))
    assert all(Fraction(row[name]) == 0 for row in (rows[0], rows[-1]) for name in ("Rain_A", "Rain_B"))
    tuflow = tuple(tuple(Fraction(row[name]) for row in rows[1:-1]) for name in ("Rain_A", "Rain_B"))
    assert rorb == tuflow == ((0.5, 1.5, 0, 0, 4, 0, 6), (1.5, 4.5, 0, 0, 12, 0, 18))
    volumes = tuple((2 * a + 3 * b) * 1000 for a, b in zip(*rorb, strict=True))
    assert sum(volumes[:2]) == 22000
    assert volumes[2:4] == (0, 0)
    assert sum(volumes[4:]) == 110000
    assert sum(volumes) == storm.total_volume_m3 == 132000


def test_different_component_spatial_ratios_keep_tuflow_only(tmp_path: Path) -> None:
    preburst, burst = _components(uniform_preburst=True)
    storm = compose_complete_storm(
        preburst=preburst, burst=burst, dry_gap_seconds=0, applicability_reference="synthetic contiguous"
    ).gross_storm
    # Each component alone fits DESIGN, but their concatenation has no common pattern.
    with pytest.raises(ValueError, match="common proportional"):
        render_rorb_stm(storm, ("A", "B"), 200, title=storm.event_id)
    boundary = tmp_path / "different.csv"
    render_tuflow_csv(storm, (("A", "Rain_A"), ("B", "Rain_B"))).write_csv(boundary)
    with boundary.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert tuple(Fraction(row["Rain_A"]) for row in rows) == (0, 0.5, 1.5, 4, 0, 6, 0)
    assert tuple(Fraction(row["Rain_B"]) for row in rows) == (0, 0.5, 1.5, 12, 0, 18, 0)


def test_fractional_step_gap_preserved_and_fixed_step_writers_refuse() -> None:
    preburst, burst = _components()
    storm = compose_complete_storm(
        preburst=preburst, burst=burst, dry_gap_seconds=450, applicability_reference="synthetic half-step"
    ).gross_storm
    assert storm.time_edges_seconds == (0, 900, 1800, 2250, 3150, 4050, 4950)
    with pytest.raises(ValueError, match="uniform timestep"):
        render_rorb_stm(storm, ("A", "B"), 200, title=storm.event_id)
    with pytest.raises(ValueError, match="uniform timestep"):
        render_tuflow_csv(storm, (("A", "Rain_A"), ("B", "Rain_B")))


def test_direct_stm_preserves_original_burst_and_example_depths() -> None:
    """Independent direct-depth check for the single-subarea documentation example."""
    preburst = GrossStorm(
        "demo",
        "historical",
        "antecedent",
        (0, 900, 1800),
        (SubareaRainfall("A", 2, 5, (2, 3)),),
        parent_target=ParentGrossTarget("demo", "historical", "antecedent", 1800, 2, 5),
    )
    burst = GrossStorm(
        "demo",
        "historical",
        "burst",
        (0, 900, 1800),
        (SubareaRainfall("A", 2, 40, (30, 10)),),
        parent_target=ParentGrossTarget("demo", "historical", "burst", 1800, 2, 40),
    )
    original = render_rorb_stm(burst, ("A",), 2, title="Burst").payload
    storm = compose_complete_storm(
        preburst=preburst, burst=burst, dry_gap_seconds=900, applicability_reference="synthetic direct"
    ).gross_storm
    exported = render_rorb_stm(storm, ("A",), 5, title="Complete")
    parsed = parse_direct_design_stm(exported.payload).model
    assert parsed.interval_depths_mm == (2, 3, 0, 30, 10)
    assert Fraction(parsed.timestep_hours) * 3600 == 900
    assert sum(parsed.interval_depths_mm) * 2000 == storm.total_volume_m3 == 90000
    assert render_rorb_stm(burst, ("A",), 2, title="Burst").payload == original


def test_hrs6_synthetic_percentages_export_on_three_hour_clock(tmp_path: Path) -> None:
    """Exercise the inland 72 h clock with invented percentages, independent of BoM values."""
    burst = GrossStorm(
        "synthetic",
        "historical",
        "test burst",
        tuple(range(0, 72 * 3600 + 1, 10800)),
        (SubareaRainfall("A", 10, 240, (10.0,) * 24),),
        parent_target=ParentGrossTarget("synthetic", "historical", "test burst", 72 * 3600, 10, 240),
    )
    complete = compose_hrs6_storm(
        burst=burst,
        zone="inland",
        increments_percent=((6, 2.0), (3, 3.0)),
        total_percent=5.0,
        spatial_basis="uniform",
        source_reference="invented percentages",
        applicability_reference="synthetic clock only",
    )
    assert complete.burst_start_seconds == 6 * 3600
    storm = complete.gross_storm
    stm = render_rorb_stm(storm, ("A",), 26, title=storm.event_id)
    direct = parse_direct_design_stm(stm.payload).model
    assert direct.timestep_hours == 3
    boundary = tmp_path / "rain.csv"
    render_tuflow_csv(storm, (("A", "Rain_A"),)).write_csv(boundary)
    with boundary.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert tuple(Fraction(row["Time_hours"]) for row in rows) == tuple(range(0, 82, 3))
    depths = tuple(Fraction(row["Rain_A"]) for row in rows[1:-1])
    assert depths == direct.interval_depths_mm
    assert depths[:2] == pytest.approx((4.8, 7.2), rel=1e-12, abs=0)
    assert depths[2:] == (10,) * 24
    assert sum(depths[:2]) * 10000 == pytest.approx(120000, rel=1e-12, abs=0)
    assert sum(depths[2:]) * 10000 == 2400000
