"""Synthetic independent controls for longer-duration PMP checks."""

import io
import json
from dataclasses import replace
from itertools import accumulate
from math import inf, nextafter
from random import Random

import pytest
from docx import Document

from pmp_toolkit.model_reporting import model_export_report_data
from pmp_toolkit.rainfall.complete_storm import CompleteStorm, compose_complete_storm
from pmp_toolkit.rainfall.consistency import RainfallWindow, StormConsistency, check_storm_consistency
from pmp_toolkit.rainfall.model_exports import GrossStorm, ParentGrossTarget, SubareaRainfall, render_tuflow_csv
from pmp_toolkit.reporting import ReportData, render_docx

HOUR = 3600


def _limit(duration: int, depth: float) -> ParentGrossTarget:
    return ParentGrossTarget("event", "historical", f"PMP {duration}", duration, 4, depth)


def _component(name: str, widths: tuple[int, ...], amounts: tuple[float, ...]) -> GrossStorm:
    target = replace(_limit(sum(widths), sum(amounts)), depth_reference=name)
    return GrossStorm(
        "event",
        "historical",
        name,
        tuple(accumulate(widths, initial=0)),
        (SubareaRainfall("a", 4, sum(amounts), amounts),),
        parent_target=target,
    )


def _storm() -> CompleteStorm:
    pre = _component("pre", (3 * HOUR,) * 11, (1, 2, 1, 2, 1, 2, 1, 1, 2, 3, 4))
    burst = _component("burst", (12 * HOUR, 12 * HOUR), (300, 300))
    return CompleteStorm(preburst=pre, burst=burst, dry_gap_seconds=0, applicability_reference="synthetic")


def _check(storm: CompleteStorm, *limits: ParentGrossTarget, required: tuple[int, ...] = ()) -> StormConsistency:
    return check_storm_consistency(
        storm, limits=limits, required_durations_seconds=required, basis_reference="same basis"
    )


def test_trailing_hrs6_rule_and_unequal_areas_without_scaling() -> None:
    storm = _storm()
    # Area-weighted burst depths 1/4 * 300 + 3/4 * 700 = 600 mm, not the deepest subarea.
    storm = replace(
        storm,
        preburst=replace(
            storm.preburst,
            subareas=tuple(
                replace(storm.preburst.subareas[0], subarea_id=label, area_km2=area)
                for label, area in (("a", 1), ("b", 3))
            ),
        ),
        burst=replace(
            storm.burst, subareas=(SubareaRainfall("a", 1, 300, (150, 150)), SubareaRainfall("b", 3, 700, (350, 350)))
        ),
    )
    original = storm.gross_storm.to_csv()
    result = _check(storm, _limit(48 * HOUR, 618), _limit(36 * HOUR, 611), required=(36 * HOUR,))
    assert result.passed and result.require_pass() is storm.gross_storm
    first, second = result.checks
    assert first.ending == first.peak == RainfallWindow(21 * HOUR, 57 * HOUR, 610)
    assert second.ending == second.peak == RainfallWindow(9 * HOUR, 57 * HOUR, 616)
    assert first.margin_mm == 1 and second.margin_mm == 2
    assert storm.gross_storm.to_csv() == original


def test_missing_evidence_extra_limits_and_incomplete_windows() -> None:
    storm = _storm()
    with pytest.raises(ValueError, match="no durations"):
        _check(storm).require_pass()
    checks = _check(storm, _limit(48 * HOUR, 615), _limit(72 * HOUR, 630), required=(36 * HOUR,))
    missing, exceeded, incomplete = checks.checks
    assert missing.status == "missing_limit" and missing.limit is None and missing.margin_mm is None
    assert missing.peak.depth_mm == 610 and missing.fully_observed
    assert exceeded.status == "exceeded" and exceeded.margin_mm == -1
    assert incomplete.status == "incomplete_window" and not incomplete.fully_observed
    assert incomplete.peak == RainfallWindow(0, 57 * HOUR, 620)
    with pytest.raises(ValueError, match="missing_limit.*exceeded.*incomplete_window"):
        checks.require_pass()
    assert _check(storm, _limit(57 * HOUR, 621)).passed
    assert _check(storm, _limit(72 * HOUR, 619)).checks[0].status == "exceeded"


def test_positive_excess_never_hidden_and_declining_limits_do_not_pass() -> None:
    storm = _storm()
    for limit, expected in ((610.0, "at_limit"), (nextafter(610, inf), "at_limit"), (nextafter(610, 0), "exceeded")):
        result = _check(storm, _limit(36 * HOUR, limit))
        assert not result.passed and result.checks[0].status == expected
    result = _check(storm, _limit(48 * HOUR, 630), _limit(36 * HOUR, 640))
    assert all(c.status == "below_limit" for c in result.checks)
    assert result.declining_durations_seconds == (48 * HOUR,)
    with pytest.raises(ValueError, match="declining PMP"):
        result.require_pass()
    assert _check(storm, _limit(36 * HOUR, 590)).checks[0].status == "exceeded"
    tied = _check(storm, _limit(36 * HOUR, 640), _limit(48 * HOUR, 640))
    assert all(c.status == "below_limit" for c in tied.checks)
    assert tied.equal_depth_durations_seconds == (48 * HOUR,)
    with pytest.raises(ValueError, match="equal PMP"):
        tied.require_pass()


def test_both_edges_of_a_sliding_window_and_earliest_tie() -> None:
    # 3-second window. At t=1 its right edge lands exactly on the early peak's end.
    pre = _component("pre", (2, 2, 6), (2, 20, 0))
    burst = _component("burst", (2,), (3,))
    storm = compose_complete_storm(preburst=pre, burst=burst, dry_gap_seconds=1, applicability_reference="test")
    row = _check(storm, _limit(3, 20)).checks[0]
    assert row.ending.depth_mm == 3 and row.peak == RainfallWindow(1, 4, 21)
    assert row.status == "exceeded"
    # The maximum starts at a source edge but ends inside the next bin.
    reverse = replace(storm, preburst=_component("reverse", (6, 2, 2), (0, 20, 2)))
    assert _check(reverse, _limit(3, 22)).checks[0].peak == RainfallWindow(6, 9, 21)
    tied = replace(storm, preburst=_component("steady", (7,), (14,)))
    assert _check(tied, _limit(3, 7)).checks[0].peak == RainfallWindow(0, 3, 6)


def test_small_ending_window_after_large_early_volume() -> None:
    storm = CompleteStorm(
        preburst=_component("pre", (3, 1), (1e20, 2)),
        burst=_component("burst", (1,), (1,)),
        dry_gap_seconds=0,
        applicability_reference="test",
    )
    assert _check(storm, _limit(2, 10)).checks[0].ending.depth_mm == 3


def test_independent_full_clock_enumeration() -> None:
    rng = Random(711)
    for _ in range(50):
        widths = tuple(rng.randint(1, 6) for _ in range(rng.randint(2, 12)))
        rates = tuple(rng.randint(0, 8) for _ in widths)
        gap = rng.randint(0, 4)
        prior = _component("prior", widths, tuple(w * r for w, r in zip(widths, rates, strict=True)))
        storm = CompleteStorm(
            preburst=prior,
            burst=_component("burst", (2, 1), (10, 7)),
            dry_gap_seconds=gap,
            applicability_reference="test",
        )
        samples = [r for w, r in zip(widths, rates, strict=True) for _ in range(w)] + [0] * gap + [5, 5, 7]
        sizes = tuple(range(4, len(samples) + 1))
        checked = _check(storm, *(_limit(size, 1000 + size) for size in sizes))
        assert checked.passed
        for row in checked.checks:
            d = row.duration_seconds
            depths = [sum(samples[start : start + d]) for start in range(len(samples) - d + 1)]
            assert row.peak.depth_mm == pytest.approx(max(depths), rel=1e-12, abs=0)
            assert row.ending.depth_mm == pytest.approx(depths[-1], rel=1e-12, abs=0)
            assert depths[row.peak.start_seconds] == max(depths)


def test_identity_and_longer_duration_contract() -> None:
    storm = _storm()
    bound = _limit(36 * HOUR, 650)
    for bad in (
        replace(bound, depth_kind="scenario"),
        replace(bound, event_id="other"),
        replace(bound, area_km2=4.1),
        replace(bound, gross_depth_mm=0),
        _limit(24 * HOUR, 700),
    ):
        with pytest.raises(ValueError):
            _check(storm, bad)
    for required in ((True,), (1,), (36 * HOUR, 36 * HOUR)):
        with pytest.raises(ValueError):
            _check(storm, required=required)
    with pytest.raises(ValueError):
        _check(storm, bound, bound)
    with pytest.raises(ValueError):
        replace(_check(storm, bound), basis_reference="")


@pytest.mark.parametrize(
    ("hours", "limit", "status", "margin"),
    [
        (36, 609, "exceeded", -1.0),
        (36, 610, "at_limit", 0.0),
        (36, 611, "below_limit", 1.0),
        (36, None, "missing_limit", None),
        (72, 630, "incomplete_window", 10.0),
    ],
)
def test_checked_model_report_retains_decision_and_observed_clock(
    hours: int, limit: int | None, status: str, margin: float | None
) -> None:
    storm = _storm()
    duration = hours * HOUR
    limits = () if limit is None else (_limit(duration, limit),)
    result = _check(storm, *limits, required=(duration,))
    report = model_export_report_data(result)
    assert report.consistency is result
    assert report.storm is storm.gross_storm
    assert report.intervals_csv == storm.gross_storm.to_csv()
    record = json.loads(report.manifest_json)
    assert record["schema_version"] == 2
    evidence = record["evidence"]
    assert evidence["basis_reference"] == "same basis"
    assert evidence["required_durations_seconds"] == [duration]
    assert evidence["parent_target_verification"] == "verified"
    decision = "passed" if status == "below_limit" else "held"
    assert evidence["longer_duration_verification"] == decision
    assert evidence["use"] == ("design_candidate" if decision == "passed" else "held")
    (row,) = record["duration_checks"]
    assert row["status"] == status and row["margin_mm"] == margin
    assert row["fully_observed"] is (hours == 36)
    assert (
        row["ending"]
        == row["peak"]
        == {
            "start_seconds": (21 if hours == 36 else 0) * HOUR,
            "end_seconds": 57 * HOUR,
            "depth_mm": 610 if hours == 36 else 620,
        }
    )
    if limit is None:
        assert row["limit"] is None
    else:
        assert row["limit"]["gross_depth_mm"] == limit
    document = Document(io.BytesIO(render_docx(ReportData("Control", "{}", "", {}, ()), appendices=(report.appendix,))))
    text = {cell.text for table in document.tables for row in table.rows for cell in row.cells}
    assert {"same basis", str(duration), status, "Ending", "Peak", str(57 * HOUR), decision} <= text
    if margin is not None:
        assert str(margin) in text


def test_unchecked_and_incomplete_profile_are_distinct_from_verified_parent_volume() -> None:
    storm = _storm()
    bare = json.loads(model_export_report_data(storm.gross_storm).manifest_json)
    assert bare["duration_checks"] is None
    assert bare["evidence"]["parent_target_verification"] == "verified"
    assert bare["evidence"]["use"] == "diagnostic_only"
    assert bare["evidence"]["longer_duration_verification"] == "not_recorded"
    empty = json.loads(model_export_report_data(_check(storm)).manifest_json)
    assert empty["duration_checks"] == [] and empty["evidence"]["use"] == "held"
    tied = _check(storm, _limit(36 * HOUR, 640), _limit(48 * HOUR, 640))
    audit = json.loads(model_export_report_data(tied).manifest_json)
    assert audit["evidence"]["use"] == "held"
    assert audit["evidence"]["equal_depth_durations_seconds"] == [48 * HOUR]
    burst_only = render_tuflow_csv(storm.burst, (("a", "rain"),))
    with pytest.raises(ValueError, match="TUFLOW export and reported storm differ"):
        model_export_report_data(tied, tuflow=burst_only)
