"""Invented analytical GSDM checks; no authoritative numeric curve copies."""

from dataclasses import replace
from math import nextafter, sqrt
from pathlib import Path
from typing import cast

import pytest

from pmp_toolkit.core.models import RawDepth
from pmp_toolkit.data.contract import PackError, TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.methods.gsdm.dda import DURATIONS_MIN, GsdmError, Terrain, decode_dda, load_dda
from pmp_toolkit.methods.gsdm.engine import (
    Elevation,
    FactorPolicy,
    GsdmInput,
    Moisture,
    MoistureRoute,
    TerrainFractions,
    calculate_gsdm,
    calculate_manual,
)
from scripts.synthetic_pack import gsdm_payload, make_pack, stage_synthetic_gsdm


def inputs(duration_s: int = 3600, area_km2: float = 10) -> GsdmInput:
    return GsdmInput(
        area_km2,
        duration_s,
        21600,
        "invented area",
        "invented duration limit",
        Moisture(1, "invented MAF"),
        Elevation(1, "invented EAF"),
        TerrainFractions(0.25, 0.75, "invented terrain") if duration_s > 3600 else None,
    )


@pytest.fixture
def registry(tmp_path: Path) -> Registry:
    staged = tmp_path / "staged"
    stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    return Registry(root, trusted, allow_synthetic=True)


def test_nodes_point_and_area() -> None:
    table = decode_dda(gsdm_payload())
    for minutes in DURATIONS_MIN:
        categories = (Terrain.COMBINED,) if minutes <= 60 else (Terrain.SMOOTH, Terrain.ROUGH)
        for terrain in categories:
            base = minutes * (6 if terrain is Terrain.ROUGH else 4)
            assert table.depth(minutes * 60, terrain, 0) == base + 12
            assert table.depth(minutes * 60, terrain, 0.25) == base + 9
            assert table.depth(minutes * 60, terrain, 1) == base
            assert table.depth(minutes * 60, terrain, 10) == pytest.approx(base * 5 / 6)
            assert table.depth(minutes * 60, terrain, 100) == pytest.approx(base * 2 / 3)
            if not (minutes in (150, 360) and terrain is Terrain.ROUGH):
                assert table.depth(minutes * 60, terrain, 1000) == base / 2


def test_intermediate_duration_crosses_terrain_boundary(registry: Registry) -> None:
    dda = load_dda(registry)
    # 75 min is halfway in time from the combined 60 min to the 90 min pair.
    result = calculate_gsdm(inputs(4500, 1), dda)
    smooth, rough = result.depth.raw_depths
    assert smooth.depth_mm == pytest.approx(sqrt(240 * 360))
    assert rough.depth_mm == pytest.approx(sqrt(240 * 540))
    assert result.weighted_dda_mm == pytest.approx(0.25 * sqrt(240 * 360) + 0.75 * sqrt(240 * 540))
    assert result.resources == (registry.reference("gsdm.dda"),)
    assert result.dda_distribution == "synthetic"
    assert result.depth.adopted_mm is None


def test_short_duration_independent_of_terrain(registry: Registry) -> None:
    dda = load_dda(registry)
    request = inputs(2701)
    baseline = calculate_gsdm(request, dda)
    alternative = calculate_gsdm(replace(request, terrain=TerrainFractions(0, 1, "invented")), dda)
    assert baseline.depth == alternative.depth
    assert baseline.depth.raw_depths[0].component == "combined"
    assert dda.table.depth(2701, Terrain.ROUGH, 10) == dda.table.depth(2701, Terrain.SMOOTH, 10)


@pytest.mark.parametrize("duration_s", [9000, 8700, 9300, 21600, 21000])
def test_missing_edge_and_duration_bracket(registry: Registry, duration_s: int) -> None:
    dda = load_dda(registry)
    for area in (900, 1000):
        with pytest.raises(GsdmError, match="Unqualified DDA endpoint"):
            calculate_gsdm(inputs(duration_s, area), dda)
    result = calculate_gsdm(
        replace(inputs(duration_s, 1000), terrain=TerrainFractions(1, 0, "all smooth")),
        dda,
    )
    assert len(result.depth.raw_depths) == 1
    assert result.depth.raw_depths[0].component == "smooth"
    assert dda.table.depth(9000, Terrain.ROUGH, 10**2.9) > 0
    with pytest.raises(GsdmError, match="Unqualified DDA endpoint"):
        dda.table.depth(9000, Terrain.ROUGH, nextafter(10**2.9, 1000))


def test_manual_components_and_rounding() -> None:
    request = replace(
        inputs(7200),
        moisture=Moisture(0.6, "invented figure reading"),
        elevation=Elevation.from_mean(1750, "invented elevation"),
    )
    raw = (RawDepth("smooth", 100), RawDepth("rough", 200))
    result = calculate_manual(request, raw, evidence="invented curve readings")
    assert result.raw_eaf == pytest.approx(23 / 24)
    assert result.used_eaf == result.raw_eaf
    assert result.weighted_dda_mm == 175
    assert result.depth.adjusted_mm == pytest.approx(175 * 0.6 * (23 / 24))
    assert result.depth.preliminary_rounded_mm == 100
    assert result.depth.adopted_mm is None
    assert result.dda_distribution == "manual_unadmitted"
    worksheet = calculate_manual(
        replace(request, factor_policy=FactorPolicy.WORKSHEET_EAF_2DP),
        raw,
        evidence="invented readings",
    )
    assert worksheet.used_eaf == 0.96
    assert worksheet.raw_eaf == result.raw_eaf
    assert worksheet.full_precision_adjusted_mm == result.full_precision_adjusted_mm
    assert worksheet.depth.adjusted_mm == pytest.approx(100.8)


@pytest.mark.parametrize(("depth", "rounded"), [(24.9999, 20), (25, 30), (25.0001, 30), (5, 10), (4.99, 0)])
def test_nearest_ten_half_up(depth: float, rounded: float) -> None:
    result = calculate_manual(inputs(), (RawDepth("combined", depth),), evidence="invented")
    assert result.depth.adjusted_mm == depth
    assert result.depth.preliminary_rounded_mm == rounded


def test_factor_and_domain_rejections() -> None:
    assert Elevation.from_mean(-5, "below sea level").raw_factor == 1
    assert Elevation.from_mean(1500, "threshold").raw_factor == 1
    assert Elevation.from_mean(1800, "threshold + 300").raw_factor == pytest.approx(0.95)
    assert Elevation.from_mean(2400, "worksheet limit").raw_factor == pytest.approx(0.85)
    with pytest.raises(GsdmError, match="worksheet range"):
        Elevation.from_mean(2500, "outside range")
    with pytest.raises(GsdmError, match="sum"):
        TerrainFractions(0.5, 0.6, "invalid")
    with pytest.raises(GsdmError, match="above one hour"):
        replace(inputs(3601), terrain=None)
    with pytest.raises(GsdmError, match="applicability"):
        replace(inputs(7200), maximum_duration_s=3600)
    for invalid in (-1, 1000.01, float("nan"), float("inf"), True):
        with pytest.raises(GsdmError):
            replace(inputs(), area_km2=invalid)
    for invalid in (899, 21601, True):
        with pytest.raises(GsdmError):
            inputs(invalid)
    for invalid in (0, -1, float("nan"), float("inf"), True):
        with pytest.raises(GsdmError):
            Moisture(invalid, "invalid")
    assert Moisture(1.15, "explicit map reading").raw_factor == 1.15
    with pytest.raises(GsdmError, match="Missing or incompatible"):
        calculate_manual(inputs(7200), (RawDepth("smooth", 100),), evidence="missing rough")


def test_epw_divisor_and_point_screening() -> None:
    moisture = Moisture.from_point_epw(83.6, "invented point EPW")
    assert moisture.raw_factor == pytest.approx(0.8)
    assert moisture.route is MoistureRoute.POINT_SCREENING
    result = calculate_manual(
        replace(inputs(), moisture=moisture),
        (RawDepth("combined", 100),),
        evidence="invented",
    )
    assert result.screening
    assert result.depth.adjusted_mm == pytest.approx(80)
    with pytest.raises(GsdmError, match="104.5"):
        Moisture(83.6 / 120, "wrong divisor", MoistureRoute.POINT_SCREENING, 83.6)
    with pytest.raises(GsdmError, match="qualified"):
        Moisture(1, "no polygon mean", MoistureRoute.ANNUAL_NATIVE, 104.5)


@pytest.mark.parametrize(
    "case",
    ["duplicate", "duration", "duration_float", "category", "nonfinite", "bool", "axis", "interior", "no_reason"],
)
def test_invalid_payload(case: str) -> None:
    payload = gsdm_payload()
    curves = cast(list[dict[str, object]], payload["curves"])
    first = curves[0]
    samples = cast(list[dict[str, object]], first["samples"])
    if case == "duplicate":
        curves[1] = first
    elif case == "duration":
        first["duration_minutes"] = 20
    elif case == "duration_float":
        first["duration_minutes"] = 15.0
    elif case == "category":
        first["terrain"] = "rough"
    elif case == "nonfinite":
        samples[0]["depth_mm"] = float("inf")
    elif case == "bool":
        first["point_depth_mm"] = True
    elif case == "axis":
        samples[1]["log10_area_km2"] = 0
    elif case == "interior":
        samples[1]["depth_mm"] = None
        samples[1]["unavailable_reason"] = "invented"
    elif case == "no_reason":
        samples[-1]["depth_mm"] = None
    with pytest.raises(PackError, match="Invalid GSDM DDA"):
        decode_dda(payload)
