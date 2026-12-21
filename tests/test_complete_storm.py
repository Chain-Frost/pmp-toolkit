"""Independent synthetic complete-storm controls and applicability refusals."""

import json
from dataclasses import replace
from typing import Literal

import pytest

from pmp_toolkit.rainfall.complete_storm import CompleteStorm, compose_complete_storm, compose_hrs6_storm
from pmp_toolkit.rainfall.model_exports import GrossStorm, ParentGrossTarget, SubareaRainfall


def _component(reference: str = "burst", hours: int = 24, kind: str = "historical", event: str = "A") -> GrossStorm:
    rows = (SubareaRainfall("low", 25, 40, (0, 40)), SubareaRainfall("high", 75, 120, (120, 0)))
    return GrossStorm(
        event,
        kind,
        reference,
        (0, 3600, hours * 3600),
        rows,
        parent_target=ParentGrossTarget(event, kind, reference, hours * 3600, 100, 100),
    )


def _join(pre: GrossStorm, burst: GrossStorm, gap: int = 0, evidence: str = "review") -> CompleteStorm:
    return compose_complete_storm(preburst=pre, burst=burst, dry_gap_seconds=gap, applicability_reference=evidence)


def test_original_clocks_unequal_subareas_and_evidence() -> None:
    pre = _component("prior", 3)
    burst = _component()
    unchanged = burst.to_csv()
    combined = _join(pre, burst, gap=75)
    assert combined.preburst is pre and combined.burst is burst
    assert combined.burst_start_seconds == 10875
    assert combined.gross_storm.time_edges_seconds == (0, 3600, 10800, 10875, 14475, 97275)
    assert combined.gross_storm.subareas[0].depths_mm == (0, 40, 0, 0, 40)
    assert combined.gross_storm.subareas[1].depths_mm == (120, 0, 0, 120, 0)
    assert combined.gross_storm.interval_volumes_m3 == (9_000_000, 1_000_000, 0, 9_000_000, 1_000_000)
    assert combined.gross_storm.mean_depth_mm == 200
    assert json.loads(combined.gross_storm.depth_reference)["complete_storm"] == {
        "preburst": "prior",
        "burst": "burst",
        "applicability": "review",
        "dry_gap_seconds": 75,
        "burst_start_seconds": 10875,
    }
    assert burst.to_csv() == unchanged


def test_reject_unverified_mismatched_or_repeated_components() -> None:
    burst = _component()
    pre = _component("prior", 2)
    for invalid in (
        replace(pre, parent_target=None),
        _component("prior", event="B"),
        _component("prior", kind="scenario"),
        replace(pre, subareas=pre.subareas[::-1]),
        replace(pre, subareas=(replace(pre.subareas[0], subarea_id="other"), pre.subareas[1])),
        replace(burst),
        _join(pre, burst).gross_storm,
    ):
        with pytest.raises(ValueError):
            _join(invalid, burst)
    with pytest.raises(ValueError, match="parent"):
        _join(pre, replace(burst, parent_target=None))
    for gap in (-1, True, 3600 * 1_000_001):
        with pytest.raises(ValueError, match="Dry gap"):
            _join(pre, _component(hours=2), gap=gap)
    for reference in ("", "  ", "bad\nline"):
        with pytest.raises(ValueError):
            _join(pre, burst, evidence=reference)


def test_aggregate_overflow_refused_even_if_each_volume_is_finite() -> None:
    def large(label: str) -> GrossStorm:
        return GrossStorm(
            "event",
            "historical",
            label,
            (0, 1),
            (SubareaRainfall("A", 1, 1e305, (1e305,)),),
            parent_target=ParentGrossTarget("event", "historical", label, 1, 1, 1e305),
        )

    with pytest.raises(ValueError, match="finite"):
        _join(large("pre"), large("burst"))


def _hrs6(
    burst: GrossStorm,
    pairs: tuple[tuple[int, float], ...] = ((6, 1.5), (3, 2.5)),
    total: float = 4,
    basis: Literal["uniform", "burst"] = "uniform",
    source: str = "synthetic",
) -> CompleteStorm:
    return compose_hrs6_storm(
        burst=burst,
        zone="inland",
        increments_percent=pairs,
        total_percent=total,
        spatial_basis=basis,
        source_reference=source,
        applicability_reference="synthetic inland",
    )


def test_hrs6_section_5_4_uniform_or_burst_spatial_distribution() -> None:
    burst = _component(hours=72)
    uniform, proportional = _hrs6(burst), _hrs6(burst, basis="burst")
    for result in (uniform, proportional):
        assert result.dry_gap_seconds == 0 and result.burst_start_seconds == 21600
        assert result.gross_storm.time_edges_seconds == (0, 10800, 21600, 25200, 280800)
        assert result.preburst.mean_depth_mm == 4
        assert result.preburst.total_volume_m3 == 400_000
        assert result.gross_storm.total_volume_m3 == 10_400_000
        assert json.loads(result.preburst.depth_reference)["increments_percent"] == [[6, 1.5], [3, 2.5]]
    assert tuple(row.depths_mm for row in uniform.preburst.subareas) == ((1.5, 2.5), (1.5, 2.5))
    assert tuple(row.depths_mm for row in proportional.preburst.subareas) == ((0.6, 1.0), (pytest.approx(1.8), 3.0))


@pytest.mark.parametrize(
    ("zone", "duration", "start"),
    [
        ("coastal", 24, 33),
        ("coastal", 36, 27),
        ("coastal", 48, 21),
        ("coastal", 72, 15),
        ("coastal", 96, 9),
        ("inland", 24, 21),
        ("inland", 36, 18),
        ("inland", 48, 15),
        ("inland", 72, 6),
    ],
)
def test_hrs6_ordinary_clocks(zone: Literal["inland", "coastal"], duration: int, start: int) -> None:
    result = compose_hrs6_storm(
        burst=_component(hours=duration),
        zone=zone,
        increments_percent=tuple((prior, 1.0) for prior in range(start, 0, -3)),
        total_percent=start // 3,
        spatial_basis="burst",
        source_reference="synthetic",
        applicability_reference="review",
    )
    assert result.preburst.time_edges_seconds == tuple(range(0, start * 3600 + 1, 10800))
    assert result.gross_storm.time_edges_seconds[-1] == (start + duration) * 3600


def test_hrs6_excludes_scenario_and_unsupported_inland_durations() -> None:
    for duration in (12, 25, 96, 120):
        with pytest.raises(ValueError, match="duration"):
            _hrs6(_component(hours=duration))
    with pytest.raises(ValueError, match="historical"):
        _hrs6(_component(hours=72, kind="scenario"))
    with pytest.raises(ValueError, match="identity"):
        _hrs6(_component(hours=72), source=" ")


def test_hrs6_never_rescales_or_reorders_unverified_increments() -> None:
    burst = _component(hours=72)
    for pairs in (
        ((6, 1.0),),
        ((3, 2.5), (6, 1.5)),
        ((6, 1.5), (6, 2.5)),
        ((6, -1.0), (3, 5.0)),
        ((6, True), (3, 3.0)),
        ((6, float("nan")), (3, 2.5)),
        ((6, float("inf")), (3, 2.5)),
        ((6, 1.5), (3, 2.51)),
    ):
        with pytest.raises(ValueError):
            _hrs6(burst, pairs=pairs)
    for total in (0, 100):
        with pytest.raises(ValueError):
            _hrs6(burst, pairs=((6, 0.0), (3, total)), total=total)
