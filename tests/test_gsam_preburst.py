"""Installed-pack GSAM controls. All percentage values here are invented."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from typing import Literal

import pytest

from pmp_toolkit.core.models import Method, SeasonKind
from pmp_toolkit.data.contract import (
    IncompatibleResource,
    PackError,
    TrustedIndex,
    file_digest,
    json_bytes,
    parse_manifest,
)
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.model_reporting import model_export_report_data
from pmp_toolkit.rainfall.design import generate_design_storm
from pmp_toolkit.rainfall.gsam_preburst import compose_gsam_storm
from pmp_toolkit.rainfall.model_exports import GrossStorm, ParentGrossTarget, SubareaRainfall
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
from pmp_toolkit.rainfall.temporal import TemporalPattern, rainfall_series
from pmp_toolkit.workflow import DepthKind, StormRequest
from scripts.synthetic_pack import make_pack, stage_synthetic, stage_temporal

_CLOCKS = {
    "coastal": {24: 11, 36: 9, 48: 7, 72: 5, 96: 3},
    "inland": {24: 7, 36: 6, 48: 5, 72: 2},
}


def preburst_registry(tmp_path: Path, *, defect: str = "") -> RegistrySet:
    """Install a synthetic profile, optionally sealing a bad record before signing off its hashes."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1", profile="bom-gsam-preburst")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = manifest["resources"].pop()
    old = template["path"]
    (staged / old).unlink()
    del manifest["files"][old]
    sample = manifest["sources"].pop("synthetic.samples")
    for zone, cases in _CLOCKS.items():
        source_id = f"gsam.preburst.{zone}"
        source = deepcopy(sample)
        source["original_name"] = f"pre_burst_{zone}.xls"
        manifest["sources"][source_id] = source
        for hours, count in cases.items():
            identifier = f"{source_id}.{hours}h"
            path = f"resources/{identifier}.json"
            item = deepcopy(template)
            item.update(
                id=identifier,
                path=path,
                source_ids=[source_id],
                schema="gsam.preburst-v1",
                locator=f"Sheet1!A{hours}:C{hours + count}",
                units="percent of burst",
                interpolation="none",
            )
            rows: list[dict[str, object]] = []
            for i in range(count):
                row = hours + 1 + i
                # Preserve a dry interval. Last cumulative differs by one unit of precision.
                rows.append(
                    {
                        "start_s": -(count - i) * 10800,
                        "width_s": 10800,
                        "increment_pct": f"{i / 10:.2f}",
                        "cumulative_pct": f"{(i * (i + 1) * 5 - int(i == count - 1)) / 100:.2f}",
                        "hours_cell": f"A{row}",
                        "increment_cell": f"B{row}",
                        "cumulative_cell": f"C{row}",
                    }
                )
            payload: dict[str, object] = {
                "zone": zone,
                "burst_duration_s": hours * 3600,
                "workbook_sha256": source["sha256"],
                "sheet": "Sheet1",
                "intervals": rows,
            }
            if identifier == "gsam.preburst.coastal.24h" and defect:
                if defect == "units":
                    item["units"] = "fraction"
                elif defect == "missing":
                    continue
                elif defect == "workbook":
                    payload["workbook_sha256"] = "0" * 64
                elif defect == "clock":
                    rows.reverse()
                elif defect == "cell":
                    rows[0]["increment_cell"] = rows[1]["increment_cell"]
                elif defect == "precision":
                    rows[1]["increment_pct"] = "0.100"
                elif defect == "rounding":
                    rows[1]["cumulative_pct"] = "0.12"
                else:
                    raise AssertionError(defect)
            (staged / path).write_bytes(json_bytes(payload))
            manifest["files"][path] = file_digest(staged / path)
            manifest["resources"].append(item)
    manifest_path.write_bytes(json_bytes(manifest))
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    return RegistrySet((Registry(root, trusted, allow_synthetic=True),))


def _case(zone: str = "coastal", hours: int = 24) -> tuple[StormRequest, GrossStorm]:
    duration = hours * 3600
    step = duration // 2 + 1
    request = StormRequest(
        Method.GSAM,
        SeasonKind.ANNUAL,
        300,
        duration,
        step,
        100,
        "avm",
        DepthKind.HISTORICAL,
        "selected depth",
        "site check",
        zone,
    )
    target = ParentGrossTarget("event", "historical", "selected depth", duration, 300, 100)
    rows = (SubareaRainfall("A", 75, 40, (0, 40)), SubareaRainfall("B", 225, 120, (120, 0)))
    burst = GrossStorm("event", "historical", "selected depth", (0, step, duration), rows, parent_target=target)
    return request, burst


@pytest.mark.parametrize("basis", ["uniform", "burst"])
def test_all_clocks_and_source_rounding(tmp_path: Path, basis: Literal["uniform", "burst"]) -> None:
    registries = preburst_registry(tmp_path)
    for zone, cases in _CLOCKS.items():
        for hours, count in cases.items():
            request, burst = _case(zone, hours)
            result = compose_gsam_storm(burst=burst, request=request, registries=registries, spatial_basis=basis)
            assert result.burst is burst and result.dry_gap_seconds == 0
            assert result.applicability_reference == "site check"
            assert result.preburst.time_edges_seconds == tuple(i * 10800 for i in range(count + 1))
            assert result.burst_start_seconds == count * 10800
            assert result.gross_storm.time_edges_seconds[-1] == count * 10800 + hours * 3600
            expected = tuple(i / 10 for i in range(count))
            factor = 1.0 if basis == "uniform" else 0.4
            assert result.preburst.subareas[0].depths_mm == pytest.approx(tuple(i * factor for i in expected))
            assert result.gross_storm.mean_depth_mm == pytest.approx(100 + sum(expected), abs=1e-12)
            evidence = json.loads(json.loads(result.preburst.depth_reference)["hrs6"])
            identifier = f"gsam.preburst.{zone}.{hours}h"
            registry = registries.resolve(identifier)
            assert evidence["resource"]["resource_id"] == identifier
            assert evidence["resource"]["sha256"] == registry.reference(identifier).sha256
            assert evidence["trusted_index_sha256"] == registry.trusted_index_sha256
            assert evidence["cumulative_residuals_hundredths_pct"] == [0] * (count - 1) + [1]
            assert evidence["standard_area_km2"] == 500
            assert evidence["pattern_id"] == "avm"


def test_preburst_units_rejected_before_installation(tmp_path: Path) -> None:
    with pytest.raises(PackError, match="expected units percent of burst"):
        preburst_registry(tmp_path, defect="units")


@pytest.mark.parametrize("defect", ["workbook", "clock", "cell", "precision", "rounding"])
def test_incompatible_sealed_resource(tmp_path: Path, defect: str) -> None:
    registries = preburst_registry(tmp_path, defect=defect)
    request, burst = _case()
    with pytest.raises(IncompatibleResource):
        compose_gsam_storm(burst=burst, request=request, registries=registries, spatial_basis="uniform")


def test_missing_and_tampered_resources_block_generation(tmp_path: Path) -> None:
    request, burst = _case()
    missing = preburst_registry(tmp_path / "missing", defect="missing")
    with pytest.raises(PackError, match="gsam.preburst.coastal.24h"):
        compose_gsam_storm(burst=burst, request=request, registries=missing, spatial_basis="uniform")
    good = preburst_registry(tmp_path)
    next((tmp_path / "installed").rglob("gsam.preburst.coastal.24h.json")).write_bytes(b"{}")
    with pytest.raises(PackError):
        compose_gsam_storm(burst=burst, request=request, registries=good, spatial_basis="uniform")


def test_disallow_unmatched_or_unsupported_requests(tmp_path: Path) -> None:
    registries = preburst_registry(tmp_path)
    request, burst = _case()
    for bad in (
        replace(request, method=Method.GTSMR),
        replace(request, season=SeasonKind.SUMMER),
        replace(request, depth_kind=DepthKind.SCENARIO),
        replace(request, pattern_id="individual"),
        replace(request, zone="transition"),
        replace(request, zone=None),
        replace(request, timestep_s=True),
        replace(request, timestep_s=request.timestep_s - 1),
        replace(request, depth_reference="other receipt"),
        replace(request, gross_depth_mm=101),
        replace(request, duration_s=36 * 3600),
        replace(request, area_km2=310),
        replace(request, standard_area_km2=100),
    ):
        with pytest.raises(ValueError):
            compose_gsam_storm(burst=burst, request=bad, registries=registries, spatial_basis="burst")
    for zone, hours in (("coastal", 12), ("inland", 96)):
        request, burst = _case(zone, hours)
        with pytest.raises(ValueError, match="Unsupported HRS6"):
            compose_gsam_storm(burst=burst, request=request, registries=registries, spatial_basis="burst")


def _avm(tmp_path: Path) -> RegistrySet:
    staged = tmp_path / "avm"
    stage_temporal(staged, "0.1.0-synthetic.2")
    path = staged / "manifest.json"
    manifest = parse_manifest(path.read_bytes())
    resource = manifest["resources"][0]
    resource["id"] = "gsam.temporal.coastal"
    areas = [100, 500, 1000, 2500, 5000, 10000, 20000, 40000]
    groups: list[dict[str, object]] = []
    for hours in (24, 36, 48):
        times = [hour / hours for hour in range(0, hours + 1, 3)]
        patterns = [
            dict(
                pattern_id="avm",
                kind="avm",
                standard_area_km2=area,
                source_duration_seconds=hours * 3600,
                source_locator="synthetic",
                time_fractions=times,
                cumulative_fractions=times,
            )
            for area in areas
        ]
        groups.append(dict(season="annual", duration_seconds=hours * 3600, standard_areas_km2=areas, patterns=patterns))
    payload = staged / resource["path"]
    payload.write_bytes(json_bytes(dict(method="gsam", zone="coastal", groups=groups)))
    manifest["files"][resource["path"]] = file_digest(payload)
    path.write_bytes(json_bytes(manifest))
    index, bundle = make_pack(staged, tmp_path)
    trust = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trust, bundle, root)
    return RegistrySet((Registry(root, trust, allow_synthetic=True),))


def test_design_modes_and_export(tmp_path: Path) -> None:
    registry = _avm(tmp_path)
    pre = preburst_registry(tmp_path / "pre")
    request = replace(_case()[0], timestep_s=10800)
    plain = generate_design_storm(request, registry, event_id="event")
    assert plain.for_export() is plain.burst and plain.consistency is None
    limits = tuple(
        ParentGrossTarget("event", "historical", f"{h}h control", h * 3600, 300, mm) for h, mm in ((36, 104), (48, 106))
    )
    result = generate_design_storm(
        request,
        registry,
        event_id="event",
        mode="complete_storm",
        spatial_basis="uniform",
        preburst_registries=pre,
        basis_reference="control",
        limits=limits,
    )
    assert result.burst == plain.burst and result.consistency is not None
    assert result.for_export().mean_depth_mm == pytest.approx(105.5)
    assert [x.ending.depth_mm for x in result.consistency.checks] == pytest.approx([103.4, 105.2])
    custom = generate_design_storm(
        request,
        registry,
        event_id="event",
        mode="custom_preburst",
        custom_preburst=result.consistency.storm.preburst,
        dry_gap_seconds=10800,
        basis_reference="control",
        limits=limits,
    )
    assert custom.for_export().time_edges_seconds[-1] == 60 * 3600
    assert custom.for_export().total_volume_m3 == result.for_export().total_volume_m3
    with pytest.raises(ValueError, match="Only custom"):
        generate_design_storm(request, registry, event_id="event", dry_gap_seconds=10)
    with pytest.raises(ValueError, match="registry"):
        generate_design_storm(request, registry, event_id="event", mode="complete_storm", basis_reference="control")


@pytest.mark.parametrize(("hours", "expected"), [(24, (36, 48)), (36, (48,)), (48, ())])
def test_automatic_scope_and_missing_limits(tmp_path: Path, hours: int, expected: tuple[int, ...]) -> None:
    request = replace(_case(hours=hours)[0], timestep_s=10800)
    result = generate_design_storm(
        request,
        _avm(tmp_path),
        event_id="event",
        mode="complete_storm",
        spatial_basis="burst",
        preburst_registries=preburst_registry(tmp_path / "pre"),
        basis_reference="control",
        subareas=(SubareaGrossDepth("A", "a", 75, 3000), SubareaGrossDepth("B", "b", 225, 27000)),
    )
    assert result.consistency is not None
    assert tuple(x.duration_seconds for x in result.consistency.checks) == tuple(h * 3600 for h in expected)
    with pytest.raises(ValueError, match="missing_limit|no durations"):
        result.for_export()


def test_historical_gsam_rejects_hidden_climate_scaling_and_reports_its_decision(tmp_path: Path) -> None:
    registry = _avm(tmp_path)
    pre = preburst_registry(tmp_path / "pre")
    request = replace(_case()[0], timestep_s=10800)
    limits = tuple(
        ParentGrossTarget("event", "historical", f"{h}h control", h * 3600, 300, mm) for h, mm in ((36, 104), (48, 106))
    )
    with pytest.raises(ValueError, match="Historical rainfall"):
        generate_design_storm(
            request,
            registry,
            event_id="event",
            mode="complete_storm",
            subareas=(SubareaGrossDepth("A", "a", 300, 24000, climate_factor=1.25),),
            preburst_registries=pre,
            spatial_basis="uniform",
            basis_reference="control",
            limits=limits,
        )
    valid = generate_design_storm(
        request,
        registry,
        event_id="event",
        mode="complete_storm",
        subareas=(SubareaGrossDepth("A", "a", 300, 24000, normalisation_factor=1.25),),
        preburst_registries=pre,
        spatial_basis="uniform",
        basis_reference="control",
        limits=limits,
    )
    report = model_export_report_data(valid)
    assert report.storm is valid.for_export()
    assert report.storm.mean_depth_mm == pytest.approx(105.5, rel=1e-12)
    evidence = json.loads(report.manifest_json)["evidence"]
    assert evidence["burst_spatial_depths"][0]["normalisation_factor"] == 1.25
    assert evidence["longer_duration_verification"] == "passed"
    assert evidence["required_durations_seconds"] == [36 * 3600, 48 * 3600]
    other = generate_design_storm(request, registry, event_id="another event")
    with pytest.raises(ValueError, match="inconsistent complete storm"):
        replace(valid, burst=other.burst)


def test_design_samples_each_parent_edge_once_for_one_hundred_subareas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = _avm(tmp_path)
    request = replace(_case()[0], timestep_s=10800)
    times: list[float] = []
    validations: list[str] = []
    cumulative = TemporalPattern.cumulative_at
    validate = GrossStorm.__post_init__

    def sample(pattern: TemporalPattern, time_fraction: float) -> float:
        times.append(time_fraction)
        return cumulative(pattern, time_fraction)

    def check(storm: GrossStorm) -> None:
        validations.append(storm.event_id)
        validate(storm)

    monkeypatch.setattr(TemporalPattern, "cumulative_at", sample)
    monkeypatch.setattr(GrossStorm, "__post_init__", check)
    areas = tuple(SubareaGrossDepth(str(i), f"geometry-{i}", 3, 300) for i in range(100))
    design = generate_design_storm(request, registry, event_id="synthetic", subareas=areas)
    storm = design.for_export()
    assert times == [i / 8 for i in range(1, 9)]
    assert validations == ["synthetic"]
    assert all(row.depths_mm == (12.5,) * 8 for row in storm.subareas)
    assert storm.total_area_km2 == 300 and storm.total_volume_m3 == 30_000_000


def test_design_binds_burst_to_original_clock_and_selection(tmp_path: Path) -> None:
    registry = _avm(tmp_path)
    request = replace(_case()[0], timestep_s=10800)
    original = generate_design_storm(request, registry, event_id="event")
    other = generate_design_storm(replace(request, timestep_s=21600), registry, event_id="event")
    with pytest.raises(ValueError, match="burst clock"):
        replace(original, run=other.run)
    with pytest.raises(ValueError, match="burst clock"):
        replace(original, run=replace(original.run, request=other.run.request))
    with pytest.raises(ValueError, match="selection"):
        replace(original, run=replace(original.run, request=replace(request, pattern_id="another")))

    selection = original.run.series.selection
    pattern = replace(selection.pattern, cumulative_fractions=tuple(x * x for x in selection.pattern.time_fractions))
    changed = rainfall_series(replace(selection, pattern=pattern), request.gross_depth_mm, request.timestep_s)
    assert changed.intervals[0].depth_mm == 1.5625
    assert original.burst.subareas[0].depths_mm[0] == 12.5
    with pytest.raises(ValueError, match="burst increments"):
        replace(original, run=replace(original.run, series=changed))


def test_replaying_automatic_gsam_cannot_drop_a_required_window(tmp_path: Path) -> None:
    request = replace(_case()[0], timestep_s=10800)
    design = generate_design_storm(
        request,
        _avm(tmp_path),
        event_id="event",
        mode="complete_storm",
        spatial_basis="uniform",
        preburst_registries=preburst_registry(tmp_path / "pre"),
        basis_reference="control",
        limits=(ParentGrossTarget("event", "historical", "48h control", 48 * 3600, 300, 106),),
    )
    assert design.consistency is not None
    replay = replace(design.consistency, required_durations_seconds=(48 * 3600,))
    assert {c.duration_seconds: c.status for c in replay.checks} == {
        36 * 3600: "missing_limit",
        48 * 3600: "below_limit",
    }
    held = replace(design, consistency=replay)
    with pytest.raises(ValueError, match="missing_limit"):
        held.for_export()
    assert json.loads(model_export_report_data(replay).manifest_json)["evidence"]["use"] == "held"
    with pytest.raises(ValueError, match="inconsistent complete storm"):
        replace(design, mode="custom_preburst")
