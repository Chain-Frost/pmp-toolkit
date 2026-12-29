"""Provisional duration-envelope candidates; no implicit engineering adoption."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from fractions import Fraction
from math import isfinite
from typing import cast

from pmp_toolkit.core.models import DepthEstimate, Diagnostic, Severity
from pmp_toolkit.methods.gsdm.dda import validate_duration

_HOUR = 3600
_TWELVE = 12 * _HOUR
_TWENTY_FOUR = 24 * _HOUR
_LONG_DURATIONS = tuple(h * _HOUR for h in (24, 36, 48, 72, 96, 120))
_GSAM_POLICY = "gsam_reviewed_curve_read_offs"
_POLICY = "least_concave_majorant_long_linear_12h_v1"


class TwelveHourPolicy(StrEnum):
    """Select how the 12-hour depth participates in the historical envelope."""

    OMIT = "omit"
    INTERPOLATE = "interpolate"
    EXTRAPOLATE = "extrapolate"
    PROVIDED = "provided"


class EnvelopeInfeasible(ValueError):
    """An explicit envelope constraint cannot be met."""


@dataclass(frozen=True, slots=True)
class EnvelopeResult:
    """Retain input depth stages and the fitted duration envelope in millimetres."""

    case_reference: str
    eligibility_reference: str
    twelve_hour_policy: TwelveHourPolicy
    twelve_hour_reference: str | None
    depths: tuple[DepthEstimate, ...]
    rounded_candidate_mm: tuple[float, ...]
    diagnostics: tuple[Diagnostic, ...]
    policy: str = _POLICY


@dataclass(frozen=True, slots=True)
class AdoptedEnvelope:
    """Record engineer-selected envelope depths and adoption provenance."""

    candidate: EnvelopeResult
    adoption_reference: str
    depths: tuple[DepthEstimate, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True, slots=True)
class ScenarioEnvelope:
    """Retain scenario depths in millimetres and any duration-crossing diagnostics."""

    historical: EnvelopeResult | AdoptedEnvelope
    scenario_reference: str
    depths_mm: tuple[tuple[int, float], ...]
    diagnostics: tuple[Diagnostic, ...]


def _reference(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonblank reference")


def _depth(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("depth must be finite and nonnegative")
    try:
        finite = isfinite(value)
    except OverflowError:
        finite = False
    if not finite or value < 0:
        raise ValueError("depth must be finite and nonnegative")


def _preliminary(row: DepthEstimate) -> Fraction:
    value = row.preliminary_rounded_mm
    if value is None or row.candidate_mm is not None or row.adopted_mm is not None:
        raise ValueError("input must contain preliminary depth, not an existing envelope")
    if value % 10 != 0:
        raise ValueError("preliminary depth must be rounded to nearest 10 mm")
    return Fraction(value)


def _ordered(rows: object) -> tuple[DepthEstimate, ...]:
    if not isinstance(rows, tuple):
        raise ValueError("input depths must be an immutable tuple")
    checked: list[DepthEstimate] = []
    for row in cast(tuple[object, ...], rows):
        if type(row) is not DepthEstimate:
            raise ValueError("input must contain DepthEstimate records")
        checked.append(row)
    ordered = tuple(sorted(checked, key=lambda row: row.duration_s))
    if len({row.duration_s for row in ordered}) != len(ordered):
        raise ValueError("duplicate duration")
    return ordered


def _short_anchors(rows: tuple[DepthEstimate, ...]) -> tuple[DepthEstimate, ...]:
    anchors = _ordered(rows)
    for row in anchors:
        validate_duration(row.duration_s)
    return anchors


def _line(left: tuple[int, Fraction], right: tuple[int, Fraction], duration_s: int) -> Fraction:
    return left[1] + (right[1] - left[1]) * Fraction(duration_s - left[0], right[0] - left[0])


def _majorant(points: tuple[tuple[int, Fraction], ...]) -> tuple[Fraction, ...]:
    """Least nondecreasing concave majorant at the supplied long-duration knots."""
    # First propagate any higher earlier lower bound forward.
    hull: list[tuple[int, Fraction]] = []
    running = Fraction(0)
    for duration, depth in points:
        running = max(running, depth)
        point = (duration, running)
        # Discard a middle knot only if it lies below the connecting chord.
        while len(hull) >= 2 and hull[-1][1] < _line(hull[-2], point, hull[-1][0]):
            hull.pop()
        hull.append(point)
    if len(hull) == 1:
        return (hull[0][1],)
    result: list[Fraction] = []
    segment = 0
    for duration, _ in points:
        while duration > hull[segment + 1][0]:
            segment += 1
        result.append(_line(hull[segment], hull[segment + 1], duration))
    return tuple(result)


def _rounded(depth: Fraction) -> float:
    return float(10 * ((depth + 5) // 10))


def _departure(duration: int, difference: float) -> Diagnostic:
    return Diagnostic(
        "envelope_departure",
        Severity.WARNING,
        f"{duration} s: envelope differs from preliminary by {difference:g} mm (more than 10 mm)",
    )


def fit_duration_envelope(
    gsdm: tuple[DepthEstimate, ...],
    gtsmr: tuple[DepthEstimate, ...],
    *,
    case_reference: str,
    eligibility_reference: str,
    twelve_hour_policy: TwelveHourPolicy = TwelveHourPolicy.OMIT,
    twelve_hour_reference: str | None = None,
    twelve_hour_depth_mm: float | None = None,
) -> EnvelopeResult:
    """Fit a duration envelope for a single eligible catchment, zone and season.

    Parameters
    ----------
    gsdm : tuple of DepthEstimate
        Short-duration preliminary GSDM depths in millimetres.
    gtsmr : tuple of DepthEstimate
        Longer-duration preliminary GTSMR depths in millimetres from one case.
    case_reference : str
        Identifier tying both sets of inputs to the same assessment case.
    eligibility_reference : str
        Evidence for the applicability of the method combination.
    twelve_hour_policy : TwelveHourPolicy, optional
        Explicit policy governing the optional 12-hour value.
    twelve_hour_reference : str or None, optional
        Source qualification required for a policy that includes a 12-hour value.
    twelve_hour_depth_mm : float or None, optional
        Independent 12-hour gross depth in millimetres, required by the provided policy.

    Returns
    -------
    EnvelopeResult
        Candidate envelope, original depth stages and diagnostics. Durations
        are in seconds and candidate depths are in millimetres.

    Notes
    -----
    This numerical fit uses caller-qualified inputs. Engineer adoption is
    recorded separately.
    """
    _reference(case_reference, "case_reference")
    _reference(eligibility_reference, "eligibility_reference")
    if type(twelve_hour_policy) is not TwelveHourPolicy:
        raise ValueError("select an explicit TwelveHourPolicy")
    if twelve_hour_policy is TwelveHourPolicy.OMIT:
        if twelve_hour_reference is not None:
            raise ValueError("12-hour reference requires an estimation policy")
    else:
        if twelve_hour_reference is None:
            raise ValueError("12-hour estimation requires an explicit source qualification")
        _reference(twelve_hour_reference, "twelve_hour_reference")
    if twelve_hour_policy is TwelveHourPolicy.PROVIDED:
        if twelve_hour_depth_mm is None:
            raise ValueError("provided policy requires an explicit 12-hour depth")
        _depth(twelve_hour_depth_mm)
    elif twelve_hour_depth_mm is not None:
        raise ValueError("explicit 12-hour depth requires provided policy")
    short = _short_anchors(gsdm)
    long = _ordered(gtsmr)
    if not long or long[0].duration_s != _TWENTY_FOUR:
        raise ValueError("a 24-hour GTSMR preliminary depth is required")
    if any(row.duration_s not in _LONG_DURATIONS for row in long):
        raise ValueError("unsupported GTSMR standard duration")
    anchors = tuple(_preliminary(row) for row in short)
    bounds = tuple(_preliminary(row) for row in long)
    if any(left > right for left, right in zip(anchors, anchors[1:])):
        raise EnvelopeInfeasible("fixed GSDM anchors decrease with duration")

    # Lexicographic priority: minimise 24-hour uplift first. If a short
    # anchor forces uplift, do not move that anchor or conceal the conflict.
    first = max(bounds[0], anchors[-1]) if anchors else bounds[0]
    points = tuple(
        (row.duration_s, first if index == 0 else depth)
        for index, (row, depth) in enumerate(zip(long, bounds, strict=True))
    )
    fitted = _majorant(points)
    diagnostics = [Diagnostic("candidate_only", Severity.WARNING, "Provisional fit; engineering review required")]
    if first > bounds[0]:
        diagnostics.append(
            Diagnostic("24h_priority_departure", Severity.WARNING, "24-hour depth raised to preserve GSDM anchor")
        )
    rows = [replace(row, candidate_mm=float(depth)) for row, depth in zip(short, anchors, strict=True)]
    rounded = [_rounded(depth) for depth in anchors]

    if twelve_hour_policy is TwelveHourPolicy.INTERPOLATE:
        if not short:
            raise ValueError("12-hour interpolation requires eligible GSDM anchors")
        estimate = _line((short[-1].duration_s, anchors[-1]), (_TWENTY_FOUR, first), _TWELVE)
    elif twelve_hour_policy is TwelveHourPolicy.EXTRAPOLATE:
        if short or len(long) < 2:
            raise ValueError("12-hour extrapolation requires no GSDM anchors and two long-duration nodes")
        estimate = _line((_TWENTY_FOUR, fitted[0]), (long[1].duration_s, fitted[1]), _TWELVE)
        if not 0 <= estimate <= first:
            raise EnvelopeInfeasible("12-hour extrapolation falls outside nonnegative monotone depth bounds")
        diagnostics.append(
            Diagnostic("12h_extrapolated", Severity.WARNING, "Linear extrapolation is an unqualified candidate")
        )
    elif twelve_hour_policy is TwelveHourPolicy.PROVIDED:
        if twelve_hour_depth_mm is None:
            raise ValueError("provided policy requires an explicit 12-hour depth")
        estimate = Fraction(twelve_hour_depth_mm)
        minimum = anchors[-1] if anchors else Fraction(0)
        if not minimum <= estimate <= first:
            raise EnvelopeInfeasible("provided 12-hour value violates monotone bounds")
    else:
        estimate = None
        diagnostics.append(Diagnostic("12h_omitted", Severity.INFO, "No qualified 12-hour estimate requested"))
    if estimate is not None:
        rows.append(DepthEstimate(_TWELVE, candidate_mm=float(estimate)))
        rounded.append(_rounded(estimate))

    for row, depth, bound in zip(long, fitted, bounds, strict=True):
        rows.append(replace(row, candidate_mm=float(depth)))
        rounded.append(_rounded(depth))
        if depth - bound > 10:
            diagnostics.append(_departure(row.duration_s, float(depth - bound)))
    return EnvelopeResult(
        case_reference,
        eligibility_reference,
        twelve_hour_policy,
        twelve_hour_reference,
        tuple(rows),
        tuple(rounded),
        tuple(diagnostics),
    )


def review_gsam_envelope(
    gsdm: tuple[DepthEstimate, ...],
    gsam: tuple[DepthEstimate, ...],
    curve_depths_mm: Mapping[int, float],
    *,
    area_km2: float,
    case_reference: str,
    eligibility_reference: str,
    curve_reference: str,
) -> EnvelopeResult:
    """Check explicit GSAM guidebook section 2.5 curve read-offs before rounding.

    Parameters
    ----------
    gsdm : tuple[DepthEstimate, ...]
        Short-duration GSDM estimates in millimetres.
    gsam : tuple[DepthEstimate, ...]
        Longer-duration GSAM estimates in millimetres.
    curve_depths_mm : Mapping[int, float]
        Engineer-read curve depths in millimetres keyed by duration in seconds.
    area_km2 : float
        Catchment area in square kilometres.
    case_reference : str
        Evidence tying both methods to the same assessment case.
    eligibility_reference : str
        Evidence for applying the GSAM envelope rules.
    curve_reference : str
        Locator for the reviewed envelope curve.

    Returns
    -------
    EnvelopeResult
        Checked envelope and diagnostics for the supplied read-offs.
    """
    _reference(case_reference, "case_reference")
    _reference(eligibility_reference, "eligibility_reference")
    _reference(curve_reference, "curve_reference")
    _depth(area_km2)
    if not 1 <= area_km2 <= 40_000:
        raise ValueError("outside GSAM ordinary area bound")
    short, long = _short_anchors(gsdm), _ordered(gsam)
    if short and area_km2 > 1000:
        raise ValueError("GSDM anchors are limited to eligible short durations and areas up to 1000 km2")
    if (
        not long
        or long[0].duration_s != _TWENTY_FOUR
        or any(row.duration_s not in _LONG_DURATIONS[:-1] for row in long)
    ):
        raise ValueError("GSAM requires a 24-hour preliminary and supported standard durations")
    with_twelve = _TWELVE in curve_depths_mm
    if with_twelve and (not short or area_km2 >= 1000):
        raise ValueError("GSAM 12-hour read-off requires eligible GSDM anchors and area below 1000 km2")
    inputs = (*short, *((DepthEstimate(_TWELVE, candidate_mm=curve_depths_mm[_TWELVE]),) if with_twelve else ()), *long)
    if set(curve_depths_mm) != {row.duration_s for row in inputs}:
        raise ValueError("Curve read-offs must match the requested envelope durations")
    diagnostics = [Diagnostic("candidate_only", Severity.WARNING, f"Review supplied curve: {curve_reference}")]
    rows: list[DepthEstimate] = []
    for row in inputs:
        duration = row.duration_s
        depth = curve_depths_mm[duration]
        _depth(depth)
        if duration != _TWELVE:
            bound = _preliminary(row)
            if depth < bound or (duration <= 6 * _HOUR and depth != bound):
                raise EnvelopeInfeasible("GSAM curve must envelop preliminary depths and preserve GSDM anchors")
            if depth - bound > 10:
                diagnostics.append(_departure(duration, float(depth - bound)))
        rows.append(replace(row, candidate_mm=depth))
    values = tuple(curve_depths_mm[row.duration_s] for row in rows)
    if any(right <= left for left, right in zip(values, values[1:])):
        raise EnvelopeInfeasible("GSAM curve depths must increase with duration")
    return EnvelopeResult(
        case_reference,
        eligibility_reference,
        TwelveHourPolicy.PROVIDED if with_twelve else TwelveHourPolicy.OMIT,
        curve_reference if with_twelve else None,
        tuple(rows),
        tuple(_rounded(Fraction(value)) for value in values),
        tuple(diagnostics),
        policy=_GSAM_POLICY,
    )


def _values(
    candidate: EnvelopeResult | AdoptedEnvelope, depths_mm: Mapping[int, float]
) -> tuple[tuple[int, float], ...]:
    if any(type(duration) is not int for duration in depths_mm):
        raise ValueError("durations must be integer seconds")
    if set(depths_mm) != {row.duration_s for row in candidate.depths}:
        raise ValueError("values must cover exactly the candidate durations")
    values = tuple((row.duration_s, depths_mm[row.duration_s]) for row in candidate.depths)
    for _, depth in values:
        _depth(depth)
    return values


def _crossings(values: tuple[tuple[int, float], ...]) -> tuple[Diagnostic, ...]:
    return tuple(
        Diagnostic("duration_crossing", Severity.ERROR, f"Depth decreases from {left[0]} s to {right[0]} s")
        for left, right in zip(values, values[1:])
        if left[1] > right[1]
    )


def review_envelope(candidate: EnvelopeResult, depths_mm: Mapping[int, float]) -> tuple[Diagnostic, ...]:
    """Compare a published or proposed final envelope without adopting it."""
    values = _values(candidate, depths_mm)
    diagnostics = list(_crossings(values))
    if candidate.policy == _GSAM_POLICY:
        for left, right in zip(values, values[1:]):
            if left[1] == right[1]:
                diagnostics.append(
                    Diagnostic(
                        "gsam_equal_depths",
                        Severity.ERROR,
                        f"GSAM depths must increase between {left[0]} s and {right[0]} s",
                    )
                )
    for row, (_, depth) in zip(candidate.depths, values, strict=True):
        preliminary = row.preliminary_rounded_mm
        if preliminary is None:
            continue
        if depth < preliminary:
            diagnostics.append(
                Diagnostic("below_preliminary", Severity.ERROR, f"{row.duration_s} s: below preliminary depth")
            )
        if row.duration_s < _TWELVE and depth != preliminary:
            diagnostics.append(
                Diagnostic("anchor_changed", Severity.ERROR, f"{row.duration_s} s: fixed GSDM anchor changed")
            )
        if row.duration_s == _TWENTY_FOUR and depth != row.candidate_mm:
            diagnostics.append(
                Diagnostic(
                    "24h_priority_departure", Severity.WARNING, "Proposed 24-hour value departs from priority fit"
                )
            )
        if abs(depth - preliminary) > 10:
            diagnostics.append(_departure(row.duration_s, depth - preliminary))
    return tuple(diagnostics)


def adopt_envelope(
    candidate: EnvelopeResult, depths_mm: Mapping[int, float], *, adoption_reference: str
) -> AdoptedEnvelope:
    """Record explicit engineer-selected values only after hard constraints pass.

    Parameters
    ----------
    candidate : EnvelopeResult
        Candidate envelope with preliminary depths and review diagnostics.
    depths_mm : Mapping[int, float]
        Explicit depths in millimetres keyed by duration in seconds.
    adoption_reference : str
        Record of the engineer's selection.

    Returns
    -------
    AdoptedEnvelope
        Explicitly adopted depths with the selection evidence.
    """
    _reference(adoption_reference, "adoption_reference")
    selected = dict(_values(candidate, depths_mm))
    diagnostics = review_envelope(candidate, selected)
    if any(item.severity is Severity.ERROR for item in diagnostics):
        raise EnvelopeInfeasible("adopted envelope violates hard constraints")
    depths = tuple(replace(row, adopted_mm=selected[row.duration_s]) for row in candidate.depths)
    return AdoptedEnvelope(candidate, adoption_reference, depths, diagnostics)


def check_scenario_envelope(
    historical: EnvelopeResult | AdoptedEnvelope, depths_mm: Mapping[int, float], *, scenario_reference: str
) -> ScenarioEnvelope:
    """Retain external climate-scenario depths unchanged and flag duration crossings.

    Parameters
    ----------
    historical : EnvelopeResult | AdoptedEnvelope
        Historical candidate or adopted envelope used for comparison.
    depths_mm : Mapping[int, float]
        Explicit depths in millimetres keyed by duration in seconds.
    scenario_reference : str
        Evidence for the externally adjusted scenario depths.

    Returns
    -------
    ScenarioEnvelope
        Supplied depths and diagnostics for the scenario.

    Notes
    -----
    No climate multipliers, reconciliation, or scenario adoption are implemented
    here; those require a qualified policy under #15.
    """
    _reference(scenario_reference, "scenario_reference")
    values = _values(historical, depths_mm)
    return ScenarioEnvelope(historical, scenario_reference, values, _crossings(values))
