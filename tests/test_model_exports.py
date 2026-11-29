"""Independent neutral storm controls; no private or native model data."""

import csv
import io
from dataclasses import replace
from decimal import Decimal, localcontext
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pytest
from runoff_routing.rorb_codec import parse_design_stm, parse_direct_design_stm

from pmp_toolkit.core.models import Method, ReviewStatus, SeasonKind
from pmp_toolkit.data.contract import TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.rainfall import model_exports
from pmp_toolkit.rainfall.model_exports import (
    GrossStorm,
    SubareaRainfall,
    prepare_rorb_inputs,
    render_rorb_stm,
    storm_from_series,
)
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern, rainfall_series
from pmp_toolkit.workflow import DepthKind, StormRequest, generate_storm
from scripts.synthetic_pack import make_pack, stage_temporal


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


def test_workflow_storm_projection_preserves_selected_scenario(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    stage_temporal(staged, "0.1.0-synthetic.2")
    index, archive = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, archive, root)
    registry = Registry(root, trusted, allow_synthetic=True)
    request = StormRequest(
        method=Method.GSDM,
        season=SeasonKind.ANNUAL,
        area_km2=10.0,
        duration_s=1200,
        timestep_s=300,
        gross_depth_mm=120.0,
        pattern_id="fixture",
        depth_kind=DepthKind.SCENARIO,
        depth_reference="explicit adjusted depth receipt",
        eligibility_reference="synthetic",
    )
    run = generate_storm(request, RegistrySet((registry,)))
    storm = storm_from_series(
        event_id="workflow-scenario",
        depth_kind=run.request.depth_kind.value,
        depth_reference=run.request.depth_reference,
        series=(("whole", request.area_km2, run.series),),
    )
    assert run.review is ReviewStatus.REVIEW_REQUIRED
    assert run.series.selection.resource == registry.reference("gsdm.temporal")
    assert storm.depth_kind == "scenario"
    assert storm.depth_reference == request.depth_reference
    assert storm.time_edges_seconds == (0, 300, 600, 900, 1200)
    assert storm.subareas[0].depths_mm == (30.0, 0.0, 60.0, 30.0)
    assert storm.total_volume_m3 == 1200000.0
    prepared = prepare_rorb_inputs(storm, ("whole",), 200)
    assert prepared.storm == storm
    assert prepared.pattern_basis == "direct_depth_mm"
    assert prepared.pattern == tuple(map(Decimal, (30, 0, 60, 30)))
    assert prepared.subarea_depths_mm == (Decimal(120),)


def test_rorb_proportional_order_and_independent_interval_mass() -> None:
    storm = GrossStorm(
        "scenario",
        "scenario",
        "already scaled",
        (0, 300, 600, 900),
        (
            SubareaRainfall("B", 3.0, 12.0, (3.0, 0.0, 9.0)),
            SubareaRainfall("A", 2.0, 4.0, (1.0, 0.0, 3.0)),
            SubareaRainfall("C", 1.0, 0.0, (0.0, 0.0, 0.0)),
        ),
    )
    with localcontext() as context:
        context.prec = 4
        prepared = prepare_rorb_inputs(storm, ("A", "B", "C"), 200)
    assert prepared.model_subarea_order == ("A", "B", "C")
    assert prepared.canonical_subarea_ids == ("area_1", "area_2", "area_3")
    assert prepared.pattern_basis == "relative_weights"
    assert prepared.pattern == tuple(map(Decimal, (3, 0, 9)))
    assert prepared.subarea_depths_mm == tuple(map(Decimal, (4, 12, 0)))
    assert prepared.timestep_hours == Decimal("0.083333333333333")
    assert prepared.calculation_increments == 200
    assert abs(Fraction(prepared.timestep_hours) * 3600 * 200 - 60000) <= Fraction(1, 1000000)
    weights = tuple(map(Fraction, prepared.pattern))
    values = tuple(
        tuple(weight * Fraction(total) / sum(weights) for weight in weights) for total in prepared.subarea_depths_mm
    )
    assert values == ((1, 0, 3), (3, 0, 9), (0, 0, 0))
    volumes = tuple(
        sum(depth * area * 1000 for depth, area in zip(interval, (2, 3, 1), strict=True))
        for interval in zip(*values, strict=True)
    )
    assert volumes == storm.interval_volumes_m3 == (11000, 0, 33000)
    assert sum(volumes) == storm.total_volume_m3 == 44000


@pytest.mark.parametrize("depths", [(0.0, 0.0, 0.0), (2.0, 0.0, 3.0), (0.0, 5.0, 0.0)])
def test_rorb_direct_unchanged_wet_and_dry_bins(depths: tuple[float, ...]) -> None:
    total = sum(depths)
    storm = GrossStorm(
        "E",
        "historical",
        "ref",
        (0, 450, 900, 1350),
        (SubareaRainfall("A", 1.0, total, depths), SubareaRainfall("B", 2.0, total, depths)),
    )
    prepared = prepare_rorb_inputs(storm, ("B", "A"), 2000)
    assert prepared.pattern_basis == "direct_depth_mm"
    assert prepared.pattern == tuple(Decimal(str(depth)) for depth in depths)
    assert prepared.timestep_hours == Decimal("0.125")
    assert prepared.subarea_depths_mm == (Decimal(str(total)),) * 2


def test_rorb_refuses_nonproportional_pattern_and_invalid_model_mapping() -> None:
    storm = _storm()
    with pytest.raises(ValueError, match="common proportional"):
        prepare_rorb_inputs(storm, ("A", "B"), 200)
    for order in (("A",), ("A", "A"), ("B", "unknown"), ("B", "A", "extra")):
        with pytest.raises(ValueError, match="exactly once"):
            prepare_rorb_inputs(storm, order, 200)
    for horizon in (2, 2001, True):
        with pytest.raises(ValueError, match="run horizon"):
            prepare_rorb_inputs(storm, ("A", "B"), horizon)
    nonuniform = replace(storm, time_edges_seconds=(0, 300, 600, 720))
    with pytest.raises(ValueError, match="uniform timestep"):
        prepare_rorb_inputs(nonuniform, ("A", "B"), 200)
    huge = GrossStorm("E", "historical", "ref", (0, 2**53 + 1), (SubareaRainfall("A", 1.0, 1.0, (1.0,)),))
    with pytest.raises(ValueError, match="clock"):
        prepare_rorb_inputs(huge, ("A",), 1)


def test_rorb_stm_direct_literal_and_roundtrip(tmp_path: Path) -> None:
    storm = GrossStorm(
        "event-direct",
        "historical",
        "explicit depth",
        (0, 450, 900, 1350),
        (
            SubareaRainfall("A", 1.0, 5.0, (2.0, 0.0, 3.0)),
            SubareaRainfall("B", 2.0, 5.0, (2.0, 0.0, 3.0)),
        ),
    )
    exported = render_rorb_stm(storm, ("B", "A"), 200, title="SYNTHETIC DIRECT")
    expected = (
        b"SYNTHETIC DIRECT\nDESIGN\n"
        b"C time increment (hours), run increments, bursts, pluviographs, uniform flag\n"
        b"0.125,200,1,1,0,-99\n"
        b"C start and finish increment of the single rainfall burst\n"
        b"0,3\nPluviograph 1\n2.0\n0.0\n3.0\n-99\n"
    )
    assert exported.payload == expected
    assert exported.inputs.storm == storm
    assert exported.inputs.model_subarea_order == ("B", "A")
    assert exported.pyrorb_version == version("pyrorb")
    # Independently consume the actual legacy records, not only the round-trip model.
    lines = exported.payload.decode("utf-8").splitlines()
    assert lines[3].split(",") == ["0.125", "200", "1", "1", "0", "-99"]
    assert lines[5] == "0,3"
    assert tuple(map(Decimal, lines[7:-1])) == (Decimal(2), Decimal(0), Decimal(3))
    parsed = parse_direct_design_stm(exported.payload).model
    assert parsed.finish_increment == 3
    assert parsed.calculation_increments == 200
    assert parsed.interval_depths_mm == tuple(map(Decimal, (2, 0, 3)))
    path = tmp_path / "event.stm"
    exported.write_stm(path)
    assert path.read_bytes() == expected
    with pytest.raises(FileExistsError):
        exported.write_stm(path)
    with pytest.raises(ValueError, match="extension"):
        exported.write_stm(tmp_path / "event.csv")
    assert path.read_bytes() == expected


def test_rorb_stm_weighted_literal_and_independent_reconstruction() -> None:
    storm = GrossStorm(
        "event-weighted",
        "scenario",
        "adjusted upstream",
        (0, 450, 900, 1350),
        (
            SubareaRainfall("B", 3.0, 12.0, (3.0, 0.0, 9.0)),
            SubareaRainfall("A", 2.0, 4.0, (1.0, 0.0, 3.0)),
        ),
    )
    exported = render_rorb_stm(storm, ("A", "B"), 200, title="SYNTHETIC WEIGHTED")
    assert exported.payload == (
        b"SYNTHETIC WEIGHTED\nDESIGN\n0.125,200,1,1,1,-99\n0,3\nTemporal weights\n"
        b"3.0, 0.0, 9.0, -99\nC Sub-area rainfall depths\n4.0, 12.0, -99\n"
    )
    parsed = parse_design_stm(exported.payload).model
    assert parsed.subarea_ids == ("area_1", "area_2")
    assert parsed.pattern_basis == "relative_weights"
    assert exported.inputs.model_subarea_order == ("A", "B")
    assert exported.inputs.storm.depth_kind == "scenario"
    assert exported.inputs.storm.depth_reference == "adjusted upstream"
    lines = exported.payload.decode("utf-8").splitlines()
    weights = tuple(Fraction(token.strip()) for token in lines[5].split(",")[:-1])
    totals = tuple(Fraction(token.strip()) for token in lines[7].split(",")[:-1])
    series = tuple(tuple(weight * total / sum(weights) for weight in weights) for total in totals)
    assert series == ((1, 0, 3), (3, 0, 9))
    volumes = tuple(
        sum(depth * area * 1000 for depth, area in zip(interval, (2, 3), strict=True))
        for interval in zip(*series, strict=True)
    )
    assert volumes == storm.interval_volumes_m3
    assert sum(volumes) == storm.total_volume_m3


def test_rorb_stm_requires_compatible_released_optional_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    storm = GrossStorm("E", "historical", "ref", (0, 450), (SubareaRainfall("A", 1.0, 2.0, (2.0,)),))

    def absent(name: str) -> str:
        raise PackageNotFoundError(name)

    monkeypatch.setattr(model_exports, "version", absent)
    with pytest.raises(ValueError, match=r"pmp-toolkit\[models\]"):
        render_rorb_stm(storm, ("A",), 200, title="Synthetic")

    def older(name: str) -> str:
        assert name == "pyrorb"
        return "26.11.24.1"

    monkeypatch.setattr(model_exports, "version", older)
    with pytest.raises(ValueError, match="upgrade"):
        render_rorb_stm(storm, ("A",), 200, title="Synthetic")
