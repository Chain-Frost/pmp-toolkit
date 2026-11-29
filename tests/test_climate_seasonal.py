from dataclasses import replace
from typing import cast

import pytest

from pmp_toolkit.core.models import (
    DepthEstimate,
    Method,
    PackReference,
    RawDepth,
    ResourceReference,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.raster import NativePointMean
from pmp_toolkit.methods.gsdm.engine import (
    ANNUAL_EPW_ID,
    WINTER_EPW_ID,
    Elevation,
    GsdmInput,
    Moisture,
    MoistureRoute,
    calculate_manual,
)
from pmp_toolkit.rainfall.climate import (
    RATE_NODES_S,
    DepthStage,
    Evidence,
    HistoricalDepth,
    Period,
    RateChoice,
    RateRow,
    RateTable,
    Warming,
    calculate_scenario,
    envelope_crossings,
    scale_storm,
    scale_temporal_series,
)
from pmp_toolkit.rainfall.seasonal import gsdm_monthly_depth
from pmp_toolkit.rainfall.temporal import RainfallSeries, SelectedPattern, TemporalPattern, rainfall_series

EVIDENCE = Evidence("invented inputs", "test")
BASELINE = Period(1961, 1990)


def historical(duration: int = 86400, depth: float = 300, method: Method = Method.GTSMR) -> HistoricalDepth:
    return HistoricalDepth(
        "test",
        method,
        Season(SeasonKind.ANNUAL),
        DepthEstimate(duration, adjusted_mm=depth),
        DepthStage.ADJUSTED,
        BASELINE,
        EVIDENCE,
    )


def rates() -> RateTable:
    # Invented table with a single 8% arithmetic anchor, not admitted ARR data.
    return RateTable(tuple(RateRow(d, 2, 12 if d < 86400 else 8, 20) for d in RATE_NODES_S), EVIDENCE)


def warming(delta: float = 2.4) -> Warming:
    return Warming("test", delta, BASELINE, 0, EVIDENCE)


@pytest.mark.parametrize(
    ("delta", "expected"),
    [(0, 300), (2.4, 360.8596037408464), (2.7, 369.28816924493634), (2.2, 355.3477065368468)],
)
def test_equation(delta: float, expected: float) -> None:
    original = historical()
    result = calculate_scenario(original, warming(delta), rates(), RateChoice.CENTRAL, development_only=True)
    assert result.depth_mm == pytest.approx(expected)
    assert result.historical is original
    assert original.depth_mm == 300
    assert result.development_only


def test_gate_and_double_application() -> None:
    original = historical()
    with pytest.raises(ValueError, match="development-only"):
        calculate_scenario(original, warming(), rates(), RateChoice.CENTRAL)
    result = calculate_scenario(original, warming(), rates(), RateChoice.CENTRAL, development_only=True)
    with pytest.raises(ValueError, match="unscaled historical"):
        calculate_scenario(cast(HistoricalDepth, result), warming(), rates(), RateChoice.CENTRAL, development_only=True)


def test_baseline_and_rate_selection() -> None:
    shifted = Warming("test", 2.7, Period(1850, 1900), 0.3, EVIDENCE, EVIDENCE)
    result = calculate_scenario(historical(), shifted, rates(), RateChoice.CENTRAL, development_only=True)
    assert result.incremental_warming_c == pytest.approx(2.4)
    assert rates().lookup(900).duration_s == 3600
    assert rates().lookup(432000).duration_s == 86400
    assert rates().lookup(3600).select(RateChoice.LOWER) == 2
    assert rates().lookup(3600).select(RateChoice.UPPER) == 20
    with pytest.raises(ValueError, match="Unlisted"):
        rates().lookup(9000)
    with pytest.raises(ValueError, match="offset evidence"):
        Warming("test", 2.7, Period(1850, 1900), 0.3, EVIDENCE).relative_to(BASELINE)
    with pytest.raises(ValueError, match="zero offset"):
        Warming("test", 2.7, BASELINE, 0.3, EVIDENCE).relative_to(BASELINE)


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -1.0, True])
def test_invalid_warming(invalid: float) -> None:
    with pytest.raises(ValueError):
        warming(invalid)


def test_storm_and_envelope() -> None:
    short = calculate_scenario(historical(3600), warming(), rates(), RateChoice.CENTRAL, development_only=True)
    long = calculate_scenario(historical(86400), warming(), rates(), RateChoice.CENTRAL, development_only=True)
    assert envelope_crossings((long, short)) == ((3600, 86400),)
    temporal = scale_storm(long, (100, 0, 200))
    assert sum(temporal.scenario_mm) == pytest.approx(long.depth_mm)
    assert temporal.scenario_mm[1] == 0
    spatial = scale_storm(long, (100, 400), areas_km2=(1, 2))
    assert spatial.historical_volume_m3 == 900000
    assert spatial.scenario_volume_m3 == pytest.approx(900000 * long.multiplier)
    with pytest.raises(ValueError, match="closure"):
        scale_storm(long, temporal.scenario_mm)


def test_monthly_domain_and_retention() -> None:
    annual = historical(3600, method=Method.GSDM)
    result = gsdm_monthly_depth(
        annual,
        month=7,
        area_km2=500,
        northernmost_latitude_deg=-31,
        eligibility_reference="synthetic",
        moisture_percent=60,
        factor_evidence=EVIDENCE,
        development_only=True,
    )
    assert result.depth_mm == 180
    assert result.annual is annual
    assert result.season == Season(SeasonKind.MONTHLY, 7)
    for month, area, latitude in ((3, 500, -31), (7, 501, -31), (7, 500, -30)):
        with pytest.raises(ValueError):
            gsdm_monthly_depth(
                annual,
                month=month,
                area_km2=area,
                northernmost_latitude_deg=latitude,
                eligibility_reference="synthetic",
                moisture_percent=60,
                factor_evidence=EVIDENCE,
                development_only=True,
            )


def test_winter_epw_route_and_boundaries() -> None:
    resource = ResourceReference(
        PackReference("test", "spatial", "1" * 64),
        WINTER_EPW_ID,
        "test",
        "bom.native-grid-v1",
        "2" * 64,
        ("source",),
        ("notice.md",),
    )
    mean = NativePointMean(
        resource=resource,
        crs="EPSG:4283",
        centre_count=1,
        valid_count=1,
        nodata_count=0,
        invalid_count=0,
        mean=52.25,
        geometry_wkb_sha256="3" * 64,
        catchment_bounds=(115, -33, 116, -32),
        raster_bounds=(114, -34, 117, -31),
        raster_shape=(3, 3),
        affine=(1, 0, 114, 0, -1, -31),
        dtype="float64",
        nodata=None,
        mask_flags=("all_valid",),
    )
    moisture = Moisture.from_winter_mean(mean, eligibility_reference="invented eligible polygon")
    assert moisture.route is MoistureRoute.WINTER_NATIVE
    assert moisture.raw_factor == 0.5
    inputs = GsdmInput(500, 3600, 10800, "test", "test", moisture, Elevation(1, "test"))
    candidate = calculate_manual(inputs, (RawDepth("combined", 200),), evidence="invented")
    assert candidate.depth.adjusted_mm == 100
    assert candidate.resources == (resource,)
    for area in (0, 500.1):
        with pytest.raises(ValueError):
            replace(inputs, area_km2=area)
    for invalid in (
        replace(mean, resource=replace(resource, resource_id=ANNUAL_EPW_ID)),
        replace(mean, catchment_bounds=(115, -33, 116, -30)),
        replace(mean, dtype="float32"),
        replace(mean, nodata_count=1),
    ):
        with pytest.raises(ValueError):
            Moisture.from_winter_mean(invalid, eligibility_reference="test")
    with pytest.raises(ValueError):
        Moisture.from_annual_mean(mean)
    with pytest.raises(ValueError):
        Moisture.from_winter_mean(mean, eligibility_reference="")


def test_explicit_log_duration_approximation() -> None:
    table = rates()
    modified = replace(
        table,
        rows=tuple(RateRow(row.duration_s, 4, 10, 16) if row.duration_s == 10800 else row for row in table.rows),
    )
    baseline = historical(9000, 380, Method.GSDM)
    result = calculate_scenario(
        baseline,
        warming(),
        modified,
        RateChoice.CENTRAL,
        development_only=True,
        approximation_evidence=EVIDENCE,
    )
    assert result.rate_bracket is not None
    assert result.rate_bracket.lower.duration_s == 7200
    assert result.rate_bracket.upper.duration_s == 10800
    assert result.rate_bracket.fraction == pytest.approx(0.5503397132132085)
    assert result.rate_row.central == pytest.approx(10.899320573573583)
    assert result.depth_mm == pytest.approx(487.0941589262211, rel=1e-12)
    exact = calculate_scenario(
        historical(7200),
        warming(),
        modified,
        RateChoice.CENTRAL,
        development_only=True,
        approximation_evidence=EVIDENCE,
    )
    assert exact.rate_bracket is None
    assert exact.rate_row == modified.lookup(7200)
    reviewed = Evidence("manual inputs", "test", "review fixture")
    with pytest.raises(ValueError, match="development-only"):
        calculate_scenario(
            replace(baseline, evidence=reviewed),
            replace(warming(), evidence=reviewed),
            replace(modified, evidence=reviewed),
            RateChoice.CENTRAL,
            approximation_evidence=reviewed,
        )


def test_typed_temporal_scaling_and_no_double_application() -> None:
    scenario = calculate_scenario(
        historical(3600, 300, Method.GSDM),
        warming(),
        rates(),
        RateChoice.CENTRAL,
        development_only=True,
    )
    pattern = TemporalPattern("test", "gsdm", None, None, "invented", (0, 0.25, 0.5, 1), (0, 0.5, 0.5, 1))
    selection = SelectedPattern(Method.GSDM, None, None, 3600, 100, pattern)
    original = rainfall_series(selection, 300, 900)
    result = scale_temporal_series(scenario, original)
    assert result.historical is original
    assert [row.fraction for row in result.intervals] == [row.fraction for row in original.intervals]
    assert [(row.start_seconds, row.end_seconds) for row in result.intervals] == [
        (row.start_seconds, row.end_seconds) for row in original.intervals
    ]
    assert result.intervals[1].depth_mm == 0
    assert result.gross_depth_mm == scenario.depth_mm
    assert sum(row.depth_mm for row in result.intervals) == pytest.approx(scenario.depth_mm)
    shortened = scale_temporal_series(scenario, rainfall_series(selection, 300, 1000))
    assert shortened.intervals[-1].start_seconds == 3000
    assert shortened.intervals[-1].end_seconds == 3600
    with pytest.raises(ValueError, match="unscaled historical"):
        scale_temporal_series(scenario, cast(RainfallSeries, result))
    with pytest.raises(ValueError, match="contiguous"):
        scale_temporal_series(scenario, replace(original, intervals=tuple(reversed(original.intervals))))
