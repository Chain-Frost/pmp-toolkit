"""Synthetic temporal source and model-interface checks."""

import json
from dataclasses import replace
from math import fsum
from pathlib import Path

import pytest

from pmp_toolkit.core.models import SeasonKind
from pmp_toolkit.data.contract import PackError, TrustedIndex, file_digest, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.rainfall.temporal import (
    PatternCatalog,
    TemporalPattern,
    decode_temporal,
    load_pattern,
    rainfall_series,
    select_pattern,
)
from scripts.synthetic_pack import make_pack, stage_temporal


def pattern(area: float | None, kind: str, duration: int | None, identity: str = "p1") -> dict[str, object]:
    return {
        "pattern_id": identity,
        "kind": kind,
        "standard_area_km2": area,
        "source_duration_seconds": duration,
        "source_locator": "invented fixture",
        "time_fractions": [0, 0.25, 0.5, 0.75, 1],
        "cumulative_fractions": [0, 0.25, 0.25, 0.75, 1],
    }


def gsdm() -> PatternCatalog:
    return decode_temporal(
        {
            "method": "gsdm",
            "zone": None,
            "groups": [
                {
                    "season": None,
                    "duration_seconds": None,
                    "standard_areas_km2": [],
                    "patterns": [pattern(None, "gsdm", None)],
                }
            ],
        }
    )


def gtsmr(zone: str = "coastal", season: str = "annual", duration: int = 86400) -> PatternCatalog:
    kind = "alternative_12h" if duration == 43200 else "individual"
    return decode_temporal(
        {
            "method": "gtsmr",
            "zone": zone,
            "groups": [
                {
                    "season": season,
                    "duration_seconds": duration,
                    "standard_areas_km2": [100, 500, 1000],
                    "patterns": [pattern(100, kind, 86400), pattern(1000, kind, 86400)],
                }
            ],
        }
    )


def test_aligned_and_non_aligned_mass() -> None:
    selected = select_pattern(gsdm(), duration_seconds=1200, catchment_area_km2=3, pattern_id="p1")
    aligned = rainfall_series(selected, 100, 300)
    assert [r.depth_mm for r in aligned.intervals] == [25, 0, 50, 25]
    assert [r.cumulative_depth_mm for r in aligned.intervals] == [25, 25, 75, 100]
    nonaligned = rainfall_series(selected, 120, 400)
    assert [r.depth_mm for r in nonaligned.intervals] == pytest.approx([30, 40, 50])
    shorter = rainfall_series(selected, 100, 500)
    assert [(r.start_seconds, r.end_seconds) for r in shorter.intervals] == [
        (0, 500),
        (500, 1000),
        (1000, 1200),
    ]
    assert [r.depth_mm for r in shorter.intervals] == pytest.approx([25, 58.3333333333333, 16.6666666666667])
    assert fsum(r.depth_mm for r in shorter.intervals) == pytest.approx(100)
    assert rainfall_series(selected, 100, 2000).intervals[0].depth_mm == 100
    for total in (0.0, 100.0, 135.0):
        series = rainfall_series(selected, total, 500)
        assert [r.fraction for r in series.intervals] == [r.fraction for r in shorter.intervals]
        assert fsum(r.depth_mm for r in series.intervals) == pytest.approx(total)
        assert series.intervals[-1].cumulative_depth_mm == total


def test_standard_area_selection_and_refusal() -> None:
    catalog = gtsmr()
    selected = select_pattern(
        catalog, duration_seconds=86400, catchment_area_km2=950, pattern_id="p1", season=SeasonKind.ANNUAL
    )
    assert selected.pattern.standard_area_km2 == 1000
    for area, match in [(500, "unavailable"), (300, "Equidistant"), (0, "domain")]:
        with pytest.raises(ValueError, match=match):
            select_pattern(
                catalog, duration_seconds=86400, catchment_area_km2=area, pattern_id="p1", season=SeasonKind.ANNUAL
            )
    tie = select_pattern(
        catalog,
        duration_seconds=86400,
        catchment_area_km2=300,
        pattern_id="p1",
        season=SeasonKind.ANNUAL,
        standard_area_km2=100,
    )
    assert tie.pattern.standard_area_km2 == 100
    with pytest.raises(ValueError, match="nearest"):
        select_pattern(
            catalog,
            duration_seconds=86400,
            catchment_area_km2=950,
            pattern_id="p1",
            season=SeasonKind.ANNUAL,
            standard_area_km2=100,
        )
    for duration, season in [(43200, SeasonKind.ANNUAL), (86400, SeasonKind.WINTER)]:
        with pytest.raises(ValueError, match="Unsupported duration/season"):
            select_pattern(catalog, duration_seconds=duration, catchment_area_km2=100, pattern_id="p1", season=season)
    with pytest.raises(ValueError, match="unavailable"):
        select_pattern(
            catalog, duration_seconds=86400, catchment_area_km2=100, pattern_id="missing", season=SeasonKind.ANNUAL
        )


def test_avm_and_invalid_rainfall_inputs() -> None:
    catalog = gtsmr()
    group = catalog.groups[0]
    catalog = replace(catalog, groups=(replace(group, patterns=(replace(group.patterns[0], kind="avm"),)),))
    selected = select_pattern(
        catalog, duration_seconds=86400, catchment_area_km2=100, pattern_id="p1", season=SeasonKind.ANNUAL
    )
    assert selected.pattern.kind == "avm"
    for depth in (-1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            rainfall_series(selected, depth, 3600)
    with pytest.raises(ValueError):
        rainfall_series(selected, 100, 0)


def test_twelve_hour_and_winter() -> None:
    alternative = select_pattern(
        gtsmr(duration=43200),
        duration_seconds=43200,
        catchment_area_km2=100,
        pattern_id="p1",
        season=SeasonKind.ANNUAL,
    )
    assert alternative.pattern.source_duration_seconds == 86400
    assert rainfall_series(alternative, 100, 4000).intervals[-1].end_seconds == 43200
    winter = gtsmr(zone="swwa", season="winter")
    group = winter.groups[0]
    with pytest.raises(ValueError, match="no AVM"):
        replace(winter, groups=(replace(group, patterns=(replace(group.patterns[0], kind="avm"),)),))
    with pytest.raises(ValueError, match="winter"):
        gtsmr(zone="swwa", season="annual")


@pytest.mark.parametrize(
    "times,depths",
    [
        ((0.0, 0.0, 1.0), (0.0, 0.5, 1.0)),
        ((0.0, 0.5, 1.0), (0.0, 0.5, 0.4)),
        ((0.0, 0.4, 0.6, 1.0), (0.0, 0.8, 0.5, 1.0)),
        ((0.0, float("nan"), 1.0), (0.0, 0.5, 1.0)),
        ((0.0, 1.0), (0.0, 0.5, 1.0)),
    ],
)
def test_invalid_pattern(times: tuple[float, ...], depths: tuple[float, ...]) -> None:
    with pytest.raises(ValueError):
        TemporalPattern("p", "gsdm", None, None, "fixture", times, depths)


@pytest.mark.parametrize("units", ["dimensionless", "dimensionless fractions", "fraction"])
def test_offline_registry(tmp_path: Path, units: str) -> None:
    staged = tmp_path / "staged"
    stage_temporal(staged, "0.1.0-synthetic.1")
    path = staged / "manifest.json"
    manifest = parse_manifest(path.read_bytes())
    manifest["resources"][0]["units"] = units
    path.write_text(json.dumps(manifest), encoding="utf-8")
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    registry = Registry(root, trusted, allow_synthetic=True)
    selection = load_pattern(
        registry, "gsdm.temporal", duration_seconds=1200, catchment_area_km2=10, pattern_id="fixture"
    )
    assert selection.resource == registry.reference("gsdm.temporal")
    assert [r.depth_mm for r in rainfall_series(selection, 100, 300).intervals] == [25, 0, 50, 25]


def test_temporal_refuses_contradictory_manifest_units(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    stage_temporal(staged, "0.1.0-synthetic.1")
    path = staged / "manifest.json"
    manifest = parse_manifest(path.read_bytes())
    manifest["resources"][0]["units"] = "percent of burst"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(PackError, match="expected units dimensionless"):
        make_pack(staged, tmp_path)


@pytest.mark.parametrize("step", [1, 299, 300, 301, 599, 1199, 1200, 1201])
def test_mass_across_pattern_boundaries(step: int) -> None:
    selected = select_pattern(gsdm(), duration_seconds=1200, catchment_area_km2=3, pattern_id="p1")
    intervals = rainfall_series(selected, 123.456, step).intervals
    assert intervals[-1].end_seconds == 1200
    assert all(item.depth_mm >= 0 for item in intervals)
    assert fsum(item.depth_mm for item in intervals) == pytest.approx(123.456, rel=1e-12)
