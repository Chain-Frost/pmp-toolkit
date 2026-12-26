"""Synthetic envelope constraints; no redistributed guidebook table values."""

import random

import pytest

from pmp_toolkit.core.models import DepthEstimate, Method, RawDepth
from pmp_toolkit.rainfall.envelope import (
    EnvelopeInfeasible,
    EnvelopeResult,
    TwelveHourPolicy,
    adopt_envelope,
    check_scenario_envelope,
    fit_duration_envelope,
    review_envelope,
    review_gsam_envelope,
)


def _rows(*pairs: tuple[int, float]) -> tuple[DepthEstimate, ...]:
    return tuple(DepthEstimate(h * 3600, preliminary_rounded_mm=depth) for h, depth in pairs)


def _fit(
    short: tuple[DepthEstimate, ...],
    long: tuple[DepthEstimate, ...],
    policy: TwelveHourPolicy = TwelveHourPolicy.OMIT,
) -> EnvelopeResult:
    return fit_duration_envelope(
        short,
        long,
        case_reference="synthetic case",
        eligibility_reference="synthetic eligibility",
        twelve_hour_policy=policy,
        twelve_hour_reference=None if policy is TwelveHourPolicy.OMIT else "synthetic source",
    )


def test_majorant_preserves_input_and_raises_only_needed_knots() -> None:
    short = (DepthEstimate(21600, (RawDepth("test", 90),), 101, 100),)
    result = _fit(short, _rows((24, 200), (36, 220), (48, 300), (72, 320)), TwelveHourPolicy.INTERPOLATE)
    assert [row.candidate_mm for row in result.depths] == [100, 400 / 3, 200, 250, 300, 320]
    assert result.rounded_candidate_mm == (100, 130, 200, 250, 300, 320)
    assert result.depths[0].raw_depths == short[0].raw_depths
    assert result.depths[0].adjusted_mm == 101
    assert all(row.adopted_mm is None for row in result.depths)
    assert "envelope_departure" in {item.code for item in result.diagnostics}


def test_no_gsdm_explicit_extrapolation_and_default_omission() -> None:
    long = _rows((24, 200), (36, 230), (48, 260))
    assert _fit((), long, TwelveHourPolicy.EXTRAPOLATE).depths[0].candidate_mm == 170
    assert _fit((), long).depths[0].duration_s == 86400
    with pytest.raises(ValueError, match="source qualification"):
        fit_duration_envelope(
            (),
            long,
            case_reference="case",
            eligibility_reference="test",
            twelve_hour_policy=TwelveHourPolicy.EXTRAPOLATE,
        )
    with pytest.raises(ValueError, match="requires eligible"):
        _fit((), long, TwelveHourPolicy.INTERPOLATE)
    with pytest.raises(ValueError, match="requires no GSDM"):
        _fit(_rows((6, 100)), long, TwelveHourPolicy.EXTRAPOLATE)
    with pytest.raises(EnvelopeInfeasible, match="outside"):
        _fit((), _rows((24, 100), (36, 300)), TwelveHourPolicy.EXTRAPOLATE)


def test_provided_12h_requires_reference_and_bounds() -> None:
    def fit(depth: float) -> EnvelopeResult:
        return fit_duration_envelope(
            _rows((6, 100)),
            _rows((24, 200), (36, 240)),
            case_reference="synthetic case",
            eligibility_reference="synthetic eligibility",
            twelve_hour_policy=TwelveHourPolicy.PROVIDED,
            twelve_hour_reference="manual curve reading",
            twelve_hour_depth_mm=depth,
        )

    assert fit(175).depths[1].candidate_mm == 175
    assert fit(175).rounded_candidate_mm[1] == 180
    for depth in (99, 201):
        with pytest.raises(EnvelopeInfeasible, match="monotone bounds"):
            fit(depth)


def test_24h_priority_and_infeasible_fixed_anchors() -> None:
    result = _fit(_rows((3, 90), (6, 120)), _rows((24, 100), (36, 110), (48, 130)))
    assert [row.candidate_mm for row in result.depths] == [90, 120, 120, 125, 130]
    assert "24h_priority_departure" in {item.code for item in result.diagnostics}
    with pytest.raises(EnvelopeInfeasible, match="anchors decrease"):
        _fit(_rows((3, 130), (6, 120)), _rows((24, 200)))


def test_review_and_explicit_adoption() -> None:
    candidate = _fit(_rows((6, 100)), _rows((24, 200), (36, 300), (48, 320)))
    invalid = {21600: 110, 86400: 200, 129600: 290, 172800: 320}
    codes = {item.code for item in review_envelope(candidate, invalid)}
    assert {"anchor_changed", "below_preliminary"} <= codes
    with pytest.raises(EnvelopeInfeasible):
        adopt_envelope(candidate, invalid, adoption_reference="review")
    selected = {21600: 100, 86400: 200, 129600: 300, 172800: 330}
    with pytest.raises(ValueError, match="nonblank"):
        adopt_envelope(candidate, selected, adoption_reference="")
    adopted = adopt_envelope(candidate, selected, adoption_reference="engineer decision")
    assert adopted.candidate is candidate
    assert adopted.depths[-1].candidate_mm == 320
    assert adopted.depths[-1].adopted_mm == 330
    assert not adopted.diagnostics  # 10 mm exactly is not >10 mm.
    scenario = check_scenario_envelope(adopted, selected, scenario_reference="historical control")
    assert scenario.historical is adopted
    assert not scenario.diagnostics


def test_scenario_crossing_retained_without_correction() -> None:
    historical = _fit((), _rows((24, 200), (36, 210), (48, 220)))
    crossing = {86400: 260, 129600: 250, 172800: 270}
    result = check_scenario_envelope(historical, crossing, scenario_reference="synthetic future")
    assert result.historical is historical
    assert result.depths_mm == tuple(crossing.items())
    assert [item.code for item in result.diagnostics] == ["duration_crossing"]
    assert not check_scenario_envelope(
        historical, {86400: 250, 129600: 260, 172800: 270}, scenario_reference="other future"
    ).diagnostics
    with pytest.raises(ValueError, match="exactly"):
        check_scenario_envelope(historical, {86400: 250}, scenario_reference="missing")
    with pytest.raises(ValueError, match="finite"):
        check_scenario_envelope(historical, {86400: 250, 129600: float("nan"), 172800: 270}, scenario_reference="bad")


@pytest.mark.parametrize(
    "long",
    [
        (),
        _rows((36, 200)),
        _rows((24, 200), (24, 210)),
        _rows((24, 200), (30, 210)),
        _rows((24, 201)),
        (DepthEstimate(86400, adjusted_mm=200),),
        (DepthEstimate(86400, preliminary_rounded_mm=200, candidate_mm=210),),
    ],
)
def test_invalid_preliminary_inputs(long: tuple[DepthEstimate, ...]) -> None:
    with pytest.raises(ValueError):
        _fit((), long)


def test_generated_constraints_and_order_independence() -> None:
    rng = random.Random(11)
    durations = (24, 36, 48, 72, 96, 120)
    for _ in range(100):
        bounds = tuple(rng.randrange(10, 101) * 10 for _ in durations)
        long = _rows(*tuple(zip(durations, bounds, strict=True)))
        candidate = _fit((), long)
        fitted = tuple(row.candidate_mm for row in candidate.depths)
        assert fitted[0] == bounds[0]
        assert all(value is not None for value in fitted)
        values = tuple(value for value in fitted if value is not None)
        assert all(value >= bound for value, bound in zip(values, bounds, strict=True))
        assert all(a <= b for a, b in zip(values, values[1:]))
        slopes = [(b - a) / (j - i) for a, b, i, j in zip(values, values[1:], durations, durations[1:])]
        assert all(a >= b - 1e-12 for a, b in zip(slopes, slopes[1:]))
        # Rounding must still preserve the constraints.
        rounded = candidate.rounded_candidate_mm
        assert all(value >= bound for value, bound in zip(rounded, bounds, strict=True))
        assert all(a <= b for a, b in zip(rounded, rounded[1:]))
        assert candidate == _fit((), tuple(reversed(long)))


@pytest.mark.parametrize("method", [Method.GTSMR, Method.GSAM])
@pytest.mark.parametrize("duration_s", [1, 899, 900, 21600, 21601])
def test_short_anchors_respect_gsdm_duration_domain(method: Method, duration_s: int) -> None:
    short = (DepthEstimate(duration_s, preliminary_rounded_mm=100.0),)
    long = (DepthEstimate(86400, preliminary_rounded_mm=200.0),)

    def assess() -> None:
        if method is Method.GTSMR:
            fit_duration_envelope(short, long, case_reference="case", eligibility_reference="synthetic")
        else:
            review_gsam_envelope(
                short,
                long,
                {duration_s: 100.0, 86400: 200.0},
                area_km2=10.0,
                case_reference="case",
                eligibility_reference="synthetic",
                curve_reference="synthetic curve",
            )

    if 900 <= duration_s <= 21600:
        assess()
    else:
        with pytest.raises(ValueError):
            assess()
