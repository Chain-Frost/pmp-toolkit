"""Independent neutral storm controls; no private or native model data."""

import csv
import io
from dataclasses import replace
from pathlib import Path

import pytest

from pmp_toolkit.core.models import Method
from pmp_toolkit.rainfall.model_exports import GrossStorm, SubareaRainfall, storm_from_series
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern, rainfall_series


def _storm(depth_kind: str = "historical") -> GrossStorm:
    return GrossStorm(
        "event-1",
        depth_kind,
        "explicit-depth-1",
        (0, 300, 600, 900),
        (
            SubareaRainfall("A", 2.0, 4.25, (3.0, 0.0, 1.25)),
            SubareaRainfall("B", 3.0, 6.75, (1.25, 0.0, 5.5)),
        ),
    )


def test_literal_csv_and_independent_mass(tmp_path: Path) -> None:
    storm = _storm()
    expected = (
        "event_id,depth_kind,depth_reference,rainfall_kind,subarea_id,area_km2,"
        "start_seconds,end_seconds,depth_mm,gross_depth_mm\n"
        "event-1,historical,explicit-depth-1,gross,A,2.0,0,300,3.0,4.25\n"
        "event-1,historical,explicit-depth-1,gross,A,2.0,300,600,0.0,4.25\n"
        "event-1,historical,explicit-depth-1,gross,A,2.0,600,900,1.25,4.25\n"
        "event-1,historical,explicit-depth-1,gross,B,3.0,0,300,1.25,6.75\n"
        "event-1,historical,explicit-depth-1,gross,B,3.0,300,600,0.0,6.75\n"
        "event-1,historical,explicit-depth-1,gross,B,3.0,600,900,5.5,6.75\n"
    )
    assert storm.to_csv() == expected
    path = tmp_path / "storm.csv"
    storm.write_csv(path)
    assert path.read_bytes() == expected.encode()
    with pytest.raises(FileExistsError):
        storm.write_csv(path)
    assert path.read_bytes() == expected.encode()

    # Independent CSV reader reconstructs the original per-area series and
    # calculates the physical volume without using the production properties.
    rows = list(csv.DictReader(io.StringIO(expected)))
    restored: list[SubareaRainfall] = []
    for name in ("A", "B"):
        selected = [row for row in rows if row["subarea_id"] == name]
        assert [(int(row["start_seconds"]), int(row["end_seconds"])) for row in selected] == [
            (0, 300),
            (300, 600),
            (600, 900),
        ]
        first = selected[0]
        restored.append(
            SubareaRainfall(
                name,
                float(first["area_km2"]),
                float(first["gross_depth_mm"]),
                tuple(float(row["depth_mm"]) for row in selected),
            )
        )
    assert tuple(restored) == storm.subareas
    assert storm.interval_volumes_m3 == (9750, 0, 19000)
    assert storm.total_volume_m3 == sum(float(row["area_km2"]) * float(row["depth_mm"]) * 1000 for row in rows)
    assert storm.total_volume_m3 == 28750
    assert storm.total_area_km2 == 5
    assert storm.mean_depth_mm == pytest.approx(5.75)
    assert storm.uniform_timestep_seconds == 300


def test_zero_and_dry_edges_and_scenario_identity() -> None:
    storm = GrossStorm(
        "scenario-1",
        "scenario",
        "factor receipt",
        (0, 300, 600, 720),
        (SubareaRainfall("dry", 1.0, 0.0, (0.0, 0.0, 0.0)), SubareaRainfall("wet", 2.0, 2.0, (0.0, 2.0, 0.0))),
    )
    assert storm.uniform_timestep_seconds is None
    assert storm.interval_volumes_m3 == (0, 4000, 0)
    assert storm.total_volume_m3 == 4000
    rows = list(csv.DictReader(io.StringIO(storm.to_csv())))
    assert len(rows) == 6
    assert all(row["depth_kind"] == "scenario" and row["depth_reference"] == "factor receipt" for row in rows)
    assert rows[-1]["end_seconds"] == "720"
    assert rows[-1]["depth_mm"] == "0.0"


def test_temporal_projection_preserves_short_final_bin() -> None:
    pattern = TemporalPattern("p", "gsdm", None, None, "synthetic", (0.0, 0.5, 1.0), (0.0, 0.5, 1.0))
    selection = SelectedPattern(Method.GSDM, None, None, 900, 5.0, pattern)
    first = rainfall_series(selection, 9.0, 400)
    second = rainfall_series(selection, 18.0, 400)
    storm = storm_from_series(
        event_id="E",
        depth_kind="scenario",
        depth_reference="scaled upstream",
        series=(("A", 2.0, first), ("B", 3.0, second)),
    )
    assert storm.time_edges_seconds == (0, 400, 800, 900)
    assert storm.subareas[0].depths_mm == tuple(row.depth_mm for row in first.intervals)
    assert storm.subareas[1].depths_mm == tuple(row.depth_mm for row in second.intervals)
    assert storm.total_volume_m3 == pytest.approx(72000)
    assert storm.mean_depth_mm == pytest.approx(14.4)
    with pytest.raises(ValueError, match="clocks"):
        storm_from_series(
            event_id="E",
            depth_kind="historical",
            depth_reference="ref",
            series=(("A", 2.0, first), ("B", 3.0, rainfall_series(selection, 18.0, 300))),
        )
    broken = replace(first, intervals=(replace(first.intervals[0], end_seconds=399), *first.intervals[1:]))
    with pytest.raises(ValueError, match="contiguously"):
        storm_from_series(
            event_id="E",
            depth_kind="historical",
            depth_reference="ref",
            series=(("A", 2.0, broken),),
        )


@pytest.mark.parametrize("edges", [(0, 300, 300, 900), (1, 300, 600, 900), (0, 300, 600), (False, 300, 600, 900)])
def test_invalid_edges(edges: tuple[int, ...]) -> None:
    with pytest.raises(ValueError):
        replace(_storm(), time_edges_seconds=edges)


@pytest.mark.parametrize("depth", [-1.0, float("nan"), float("inf"), True])
def test_invalid_depth(depth: float) -> None:
    with pytest.raises(ValueError):
        SubareaRainfall("A", 1.0, depth, (depth,))


def test_invalid_mass_and_identity() -> None:
    storm = _storm()
    with pytest.raises(ValueError, match="gross depth"):
        SubareaRainfall("A", 1.0, 3.0, (2.0,))
    with pytest.raises(ValueError, match="positive"):
        SubareaRainfall("A", 0.0, 0.0, (0.0,))
    with pytest.raises(ValueError, match="Duplicate"):
        replace(storm, subareas=(storm.subareas[0], storm.subareas[0]))
    with pytest.raises(ValueError, match="gross"):
        replace(storm, rainfall_kind="excess")
    with pytest.raises(ValueError, match="historical or scenario"):
        replace(storm, depth_kind="unknown")
    with pytest.raises(ValueError, match="identity"):
        replace(storm, depth_reference="")
    with pytest.raises(ValueError):
        SubareaRainfall("A", 1e308, 1e308, (1e308,))
