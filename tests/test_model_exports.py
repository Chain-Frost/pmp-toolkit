"""Independent neutral storm controls; no private or native model data."""

import csv
import io
from dataclasses import replace
from decimal import Decimal, localcontext
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
from itertools import pairwise
from math import fsum
from pathlib import Path
from unittest.mock import patch

import pytest
from pyrorb.integration import run_model
from pyrorb.rorb_codec import bind_stm, parse_design_stm, parse_direct_design_stm
from pyrorb.rorb_model import (
    CatchmentModel,
    ControlStep,
    LossValue,
    ParameterSet,
    PrintLocation,
    Reach,
    RoutingValue,
    RunModel,
    SubArea,
)

from pmp_toolkit.core.models import Method, ReviewStatus, SeasonKind
from pmp_toolkit.data.contract import TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.rainfall import model_exports
from pmp_toolkit.rainfall.model_exports import (
    GrossStorm,
    ParentGrossTarget,
    SubareaRainfall,
    design_storm_from_series,
    design_storm_from_spatial_depths,
    prepare_rorb_inputs,
    render_rorb_stm,
    render_tuflow_csv,
    storm_from_series,
    storm_from_spatial_depths,
)
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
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
    with pytest.raises(ValueError, match="contiguously"):
        replace(first, intervals=(replace(first.intervals[0], end_seconds=399), *first.intervals[1:]))
    with pytest.raises(ValueError, match="contiguously"):
        replace(first, intervals=first.intervals[:-1])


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


def test_pmp_direct_storm_routes_with_linear_reach_peak_and_mass_balance(tmp_path: Path) -> None:
    storm = GrossStorm(
        "synthetic-routing",
        "historical",
        "synthetic depth receipt",
        (0, 450, 900, 1350),
        (SubareaRainfall("A", 1.0, 5.0, (2.0, 0.0, 3.0)),),
    )
    exported = render_rorb_stm(storm, ("A",), 200, title="PMP ROUTING CONTROL")
    event = tmp_path / "pmp.stm"
    exported.write_stm(event)
    catchment = CatchmentModel(
        "Synthetic linear reach",
        subareas=(SubArea("A", Decimal(1)),),
        reaches=(Reach("reach_1", Decimal(1)),),
        controls=(ControlStep(1, subarea_id="A", reach_id="reach_1"), ControlStep(7, print_id="outlet")),
        print_locations=(PrintLocation("outlet"),),
    )
    parameters = ParameterSet(
        "synthetic.catg",
        event.name,
        lumped_kc=True,
        verbosity=3,
        loss_model=1,
        num_isa=1,
        num_bursts=1,
        routing=(RoutingValue(1, Decimal("0.5"), Decimal(1)),),
        losses=(LossValue(1, 1, Decimal(0), Decimal(0)),),
    )
    supplied_storm = bind_stm(event.read_bytes(), catchment).model
    result = run_model(RunModel(parameters, catchment, supplied_storm))
    (outlet,) = result.prints
    discharge = outlet.discharge_m3_s

    assert exported.inputs.storm.event_id == "synthetic-routing"
    assert exported.inputs.storm.depth_reference == "synthetic depth receipt"
    assert result.numerical.dt_hours == 0.125
    assert len(discharge) == 201
    assert result.numerical.rainfall_excess_mm == ((2.0, 0.0, 3.0),)
    (source,) = result.numerical.source_hydrographs_m3_s
    assert source[:5] == pytest.approx((0, 2000 / 450, 0, 3000 / 450, 0))

    # One natural reach has factor 1. With S = 1800 Q (m³) and dt = 450 s,
    # trapezoidal continuity gives Q[i+1] = (7 Q[i] + I[i] + I[i+1]) / 9.
    expected_peak = 109120 / 59049
    assert outlet.print_id == "outlet"
    assert max(discharge) == pytest.approx(expected_peak, rel=1e-12)
    assert discharge.index(max(discharge)) * result.numerical.dt_hours == 0.5
    outlet_volume = 450 * fsum((a + b) / 2 for a, b in pairwise(discharge))
    stored_volume = 1800 * discharge[-1]
    assert outlet_volume + stored_volume == pytest.approx(5000, abs=1e-8)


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
        return "26.11.29.2"

    monkeypatch.setattr(model_exports, "version", older)
    with pytest.raises(ValueError, match="upgrade"):
        render_rorb_stm(storm, ("A",), 200, title="Synthetic")


def test_canonical_codec_imports_required() -> None:
    storm = _storm()
    with (
        patch.dict("sys.modules", {"pyrorb.rorb_codec": None}),
        pytest.raises(ValueError, match="supported DESIGN STM codecs"),
    ):
        render_rorb_stm(
            replace(storm, subareas=(storm.subareas[0],)),
            ("A",),
            200,
            title="Synthetic",
        )
    with (
        patch.dict("sys.modules", {"pyrorb.tuflow_rainfall": None}),
        pytest.raises(ValueError, match="supported prepared TUFLOW writer"),
    ):
        render_tuflow_csv(storm, (("A", "A"), ("B", "B")))


def test_tuflow_stepped_literal_and_independent_mass(tmp_path: Path) -> None:
    storm = replace(_storm("scenario"), time_edges_seconds=(0, 450, 900, 1350))
    mapping = (("B", "Rain_B_mm"), ("A", "Rain_A_mm"))
    exported = render_tuflow_csv(storm, mapping)
    expected = "Time_hours,Rain_B_mm,Rain_A_mm\n0,0,0\n0.125,1.25,3.0\n0.25,0.0,0.0\n0.375,5.5,1.25\n0.5,0,0\n"
    assert exported.to_csv() == expected
    assert exported.pyrorb_version == version("pyrorb")
    assert exported.storm == storm
    assert exported.column_mapping == mapping
    assert exported.boundary.time_edges_seconds == storm.time_edges_seconds
    assert exported.boundary.totals_mm == (Decimal("6.75"), Decimal("4.25"))
    assert exported.boundary.trailing_zero_added
    path = tmp_path / "rain.csv"
    exported.write_csv(path)
    assert path.read_bytes() == expected.encode()
    with pytest.raises(FileExistsError):
        exported.write_csv(path)
    with pytest.raises(ValueError, match="extension"):
        exported.write_csv(tmp_path / "rain.out")
    assert path.read_bytes() == expected.encode()

    rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))
    times = tuple(Fraction(row["Time_hours"]) * 3600 for row in rows)
    assert times == (0, 450, 900, 1350, 1800)
    # Independent STEPPED consumer: latter depth applies to the preceding bin.
    # The boundary-only dry tail has no volume.
    depths = tuple((Fraction(row["Rain_B_mm"]), Fraction(row["Rain_A_mm"])) for row in rows[1:])
    assert depths == ((Fraction("1.25"), 3), (0, 0), (Fraction("5.5"), Fraction("1.25")), (0, 0))
    volumes = tuple((b * 3 + a * 2) * 1000 for b, a in depths)
    assert volumes[:-1] == storm.interval_volumes_m3
    assert volumes[-1] == 0
    assert sum(volumes) == storm.total_volume_m3
    assert tuple(sum(values) for values in zip(*depths, strict=True)) == (Fraction("6.75"), Fraction("4.25"))


@pytest.mark.parametrize("depths", [(0.0, 2.0, 0.0), (0.0, 0.0, 0.0)])
def test_tuflow_dry_end_and_recurring_hour_clock(depths: tuple[float, ...]) -> None:
    storm = GrossStorm(
        "dry",
        "historical",
        "explicit depth",
        (0, 300, 600, 900),
        (SubareaRainfall("A", 2.0, sum(depths), depths),),
    )
    exported = render_tuflow_csv(storm, (("A", "rain"),))
    assert not exported.boundary.trailing_zero_added
    rows = list(csv.DictReader(io.StringIO(exported.to_csv())))
    assert len(rows) == len(storm.time_edges_seconds)
    assert rows[1]["Time_hours"] == "0.083333333333333"
    assert rows[-1]["Time_hours"] == "0.25"
    assert rows[-1]["rain"] == "0.0"
    assert all(
        abs(Fraction(row["Time_hours"]) * 3600 - seconds) <= Fraction(18, 10**13)
        for row, seconds in zip(rows, storm.time_edges_seconds, strict=True)
    )
    assert tuple(float(row["rain"]) for row in rows[1:]) == depths


def test_tuflow_mapping_and_timing_refusals() -> None:
    storm = _storm()
    for mapping in (
        (),
        (("A", "rain"),),
        (("A", "rain_a"), ("A", "rain_b")),
        (("A", "rain_a"), ("unknown", "rain_b")),
    ):
        with pytest.raises(ValueError, match="exactly once"):
            render_tuflow_csv(storm, mapping)
    for names in (("rain", "RAIN"), ("Time_hours", "B"), ("bad,name", "B")):
        with pytest.raises(ValueError, match="column names"):
            render_tuflow_csv(storm, (("A", names[0]), ("B", names[1])))
    with pytest.raises(ValueError, match="uniform timestep"):
        render_tuflow_csv(replace(storm, time_edges_seconds=(0, 300, 600, 720)), (("A", "A"), ("B", "B")))
    tiny = GrossStorm("E", "historical", "ref", (0, 450), (SubareaRainfall("A", 1.0, 1e-31, (1e-31,)),))
    with pytest.raises(ValueError, match="supported precision"):
        render_tuflow_csv(tiny, (("A", "A"),))


def test_tuflow_requires_newer_published_api(monkeypatch: pytest.MonkeyPatch) -> None:
    def older(name: str) -> str:
        assert name == "pyrorb"
        return "26.11.29.2"

    monkeypatch.setattr(model_exports, "version", older)
    with pytest.raises(ValueError, match=r"PyRORB >= 26\.11\.30\.1"):
        render_tuflow_csv(_storm(), (("A", "A"), ("B", "B")))


def test_spatial_consumer_preserves_already_adjusted_depth_and_volume() -> None:
    pattern = TemporalPattern("p", "gsdm", None, None, "synthetic", (0.0, 1 / 3, 2 / 3, 1.0), (0.0, 0.25, 0.25, 1.0))
    selection = SelectedPattern(Method.GSDM, None, None, 1350, 5.0, pattern)
    subareas = (
        SubareaGrossDepth("B", "b", 3, 18, climate_factor=2),
        SubareaGrossDepth("A", "a", 2, 4, climate_factor=2),
    )
    storm = storm_from_spatial_depths(
        event_id="scenario",
        depth_kind="scenario",
        depth_reference="method parent and selected factor receipt",
        subareas=subareas,
        duration_seconds=1350,
        selection=selection,
        timestep_seconds=450,
    )
    assert storm.depth_kind == "scenario"
    assert storm.depth_reference == "method parent and selected factor receipt"
    assert storm.time_edges_seconds == (0, 450, 900, 1350)
    assert tuple(area.subarea_id for area in storm.subareas) == ("B", "A")
    assert storm.subareas[0].depths_mm == (3.0, 0.0, 9.0)
    assert storm.subareas[1].depths_mm == (1.0, 0.0, 3.0)
    assert storm.total_volume_m3 == 44000
    rorb = render_rorb_stm(storm, ("A", "B"), 200, title="Spatial scenario")
    assert parse_design_stm(rorb.payload).model.depths_mm == (Decimal(4), Decimal(12))
    tuflow = render_tuflow_csv(storm, (("A", "A"), ("B", "B")))
    assert tuflow.boundary.totals_mm == (Decimal(4), Decimal(12))
    assert tuflow.storm == rorb.inputs.storm == storm
    for duration, selected, match in (
        (900, selection, "duration"),
        (1350, replace(selection, catchment_area_km2=4), "partition area"),
    ):
        with pytest.raises(ValueError, match=match):
            storm_from_spatial_depths(
                event_id="scenario",
                depth_kind="scenario",
                depth_reference="method parent",
                subareas=subareas,
                duration_seconds=duration,
                selection=selected,
                timestep_seconds=450,
            )


def test_batch_reopens_independent_spatial_temporal_exports(tmp_path: Path) -> None:
    """Two sites reuse the same subarea IDs. An invalid parent between them must leave no output."""
    # Independent targets: A = 4 mm over 2 km², B = 12 mm over 3 km².
    # The second event doubles both depths once, changes the clock and ends dry.
    parents = (
        ParentGrossTarget("001", "historical", "first control", 1800, 5, 8.8),
        ParentGrossTarget("invalid", "historical", "volume mismatch", 1800, 5, 9),
        ParentGrossTarget("002", "scenario", "second control", 3600, 5, 17.6),
    )
    for parent in parents:
        scenario = parent.depth_kind == "scenario"
        factor = 2 if scenario else 1
        areas = (
            SubareaGrossDepth("B", "b", 3, 18, normalisation_factor=2, climate_factor=factor),
            SubareaGrossDepth("A", "a", 2, 4, normalisation_factor=2, climate_factor=factor),
        )
        cumulative = (0.0, 0.5, 0.5, 1.0, 1.0) if scenario else (0.0, 0.0, 0.25, 0.25, 1.0)
        pattern = TemporalPattern(
            parent.event_id, "gsdm", None, None, "synthetic", (0.0, 0.25, 0.5, 0.75, 1.0), cumulative
        )
        selection = SelectedPattern(Method.GSDM, None, None, parent.duration_seconds, 5, pattern)
        step = parent.duration_seconds // 4
        if parent.event_id == "invalid":
            with pytest.raises(ValueError, match="gross volume.*parent target"):
                design_storm_from_spatial_depths(
                    parent=parent, subareas=areas, selection=selection, timestep_seconds=step
                )
            continue
        storm = design_storm_from_spatial_depths(
            parent=parent, subareas=areas, selection=selection, timestep_seconds=step
        )
        assert storm.parent_target_verified and storm.event_id == parent.event_id
        render_rorb_stm(storm, ("A", "B"), 200, title=storm.event_id).write_stm(tmp_path / f"{storm.event_id}.stm")
        render_tuflow_csv(storm, (("B", "Rain_B"), ("A", "Rain_A"))).write_csv(tmp_path / f"{storm.event_id}.csv")

    assert sorted(p.name for p in tmp_path.iterdir()) == ["001.csv", "001.stm", "002.csv", "002.stm"]
    for site, seconds, expected_a, expected_b, volumes, tail in (
        ("001", 450, (0, 1, 0, 3), (0, 3, 0, 9), (0, 11000, 0, 33000), True),
        ("002", 900, (4, 0, 4, 0), (12, 0, 12, 0), (44000, 0, 44000, 0), False),
    ):
        payload = (tmp_path / f"{site}.stm").read_bytes()
        lines = payload.decode().splitlines()
        assert lines[0] == site and Fraction(lines[2].split(",")[0]) * 3600 == seconds
        assert lines[3] == "0,4"
        totals = parse_design_stm(payload).model.depths_mm
        assert totals == (sum(expected_a), sum(expected_b))
        weights = tuple(Fraction(w) for w in lines[5].split(",")[:-1])
        for total, expected in zip(totals, (expected_a, expected_b), strict=True):
            assert tuple(Fraction(total) * w / sum(weights) for w in weights) == expected

        with (tmp_path / f"{site}.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        assert tuple(Fraction(r["Time_hours"]) * 3600 for r in rows) == tuple(i * seconds for i in range(5 + int(tail)))
        for key, values in (("Rain_A", expected_a), ("Rain_B", expected_b)):
            assert tuple(Fraction(r[key]) for r in rows) == (0, *values, *((0,) if tail else ()))
        assert tuple((2 * Fraction(r["Rain_A"]) + 3 * Fraction(r["Rain_B"])) * 1000 for r in rows[1:5]) == volumes


@pytest.mark.parametrize("step", [450, 500])
def test_spatial_series_preserves_clock_and_export_bytes(step: int) -> None:
    pattern = TemporalPattern(
        "p", "gsdm", None, None, "synthetic", (0.0, 0.25, 0.5, 0.75, 1.0), (0.0, 0.0, 0.25, 0.25, 1.0)
    )
    selection = SelectedPattern(Method.GSDM, None, None, 1800, 5, pattern)
    target = ParentGrossTarget("test", "historical", "selected depth", 1800, 5, 8.8)
    receipts = (SubareaGrossDepth("A", "a", 2, 8), SubareaGrossDepth("B", "b", 3, 36))
    base = storm_from_series(
        event_id="test",
        depth_kind="historical",
        depth_reference="selected depth",
        series=tuple(
            (a.identifier, float(a.area_km2), rainfall_series(selection, a.gross_depth_mm, step)) for a in receipts
        ),
    )
    actual = design_storm_from_spatial_depths(
        parent=target, subareas=receipts, selection=selection, timestep_seconds=step
    )
    assert actual.to_csv() == base.to_csv()
    assert actual.time_edges_seconds == (*range(0, 1800, step), 1800)
    if step == 450:
        columns = (("A", "rainA"), ("B", "rainB"))
        assert render_tuflow_csv(actual, columns).to_csv() == render_tuflow_csv(base, columns).to_csv()
        order = ("B", "A")
        assert (
            render_rorb_stm(actual, order, 200, title="test").payload
            == render_rorb_stm(base, order, 200, title="test").payload
        )


def test_spatial_timing_refuses_underflow_and_inconsistent_parent_fractions() -> None:
    pattern = TemporalPattern("p", "gsdm", None, None, "synthetic", (0.0, 0.5, 1.0), (0.0, 0.25, 1.0))
    selection = SelectedPattern(Method.GSDM, None, None, 1800, 2, pattern)
    target = ParentGrossTarget("test", "historical", "selected depth", 1800, 2, 100)
    series = rainfall_series(selection, 100, 900)
    areas = (SubareaGrossDepth("A", "a", 1, 200), SubareaGrossDepth("B", "b", 1, 5e-324))
    with pytest.raises(ValueError, match="increment is not representable"):
        design_storm_from_series(parent=target, series=series, subareas=areas)
    with pytest.raises(ValueError, match="recorded fractions"):
        replace(series, intervals=tuple(replace(row, fraction=0.5) for row in series.intervals))
    with pytest.raises(ValueError, match="recorded fractions"):
        replace(series, intervals=(replace(series.intervals[0], depth_mm=999), *series.intervals[1:]))
    with pytest.raises(ValueError, match="Cumulative rainfall"):
        replace(series, intervals=(replace(series.intervals[0], cumulative_depth_mm=999), *series.intervals[1:]))
    with pytest.raises(ValueError, match="physical area"):
        design_storm_from_series(parent=replace(target, area_km2=1), series=series)


def test_bc_files_use_explicit_names_and_protect_existing_files(tmp_path: Path) -> None:
    exported = render_tuflow_csv(_storm(), (("B", "Rain_B"), ("A", "Rain_A")))
    database, rainfall = tmp_path / "bc_dbase.csv", tmp_path / "event.csv"
    names = {"A": "RF_01", "B": "RF_02"}
    for bad in ({"A": "RF_01"}, {**names, "C": "RF_03"}, {**names, "B": "rf_01"}, {**names, "B": "RF!2"}):
        with pytest.raises(ValueError):
            exported.write_bc_files(database, rainfall, boundary_names=bad)
    for path in (tmp_path / "BC_DBASE.csv", tmp_path / "event.txt", tmp_path / "a,b.csv", tmp_path / "sub" / "a.csv"):
        with pytest.raises(ValueError):
            exported.write_bc_files(database, path, boundary_names=names)
    assert not list(tmp_path.iterdir())
    for protected, other in ((database, rainfall), (rainfall, database)):
        protected.write_bytes(b"original")
        with pytest.raises(FileExistsError):
            exported.write_bc_files(database, rainfall, boundary_names=names)
        assert protected.read_bytes() == b"original" and not other.exists()
        protected.unlink()
    exported.write_bc_files(database, rainfall, boundary_names=names)
    assert rainfall.read_bytes() == exported.to_csv().encode()
    assert database.read_text(encoding="ascii").splitlines() == [
        "Name,Source,Column 1,Column 2",
        "RF_02,event.csv,Time_hours,Rain_B",
        "RF_01,event.csv,Time_hours,Rain_A",
    ]
