"""Experimental annual areal rainfall interpolation, ARR 2019 v4.2 Book 8 §§3.4–3.6.

Equation replay only. The published §8.2 example remains unreconciled.
AEPs are fractions. No seasonal conversion, duration fitting or flood inference.
"""

from dataclasses import dataclass
from itertools import pairwise
from math import exp, isfinite, log, log1p, ulp
from sys import float_info

START_AEP = 1 / 2000
SLOPE_AEP = 1 / 1000
_WARNING = "Experimental rainfall only. ARR Table 8.8.3 discrepancy unresolved. No engineering adoption."


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and 0 < value <= float_info.max


def _reference(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True, slots=True)
class AnnualRainfall:
    """Common annual basis attested for every anchor in a single calculation."""

    catchment_id: str
    area_km2: float
    climate_basis: str
    site_pmp_aep: float | None = None
    site_reference: str | None = None

    def __post_init__(self) -> None:
        if not _reference(self.catchment_id) or not _reference(self.climate_basis):
            raise ValueError("Identify the common catchment and climate basis")
        if not _number(self.area_km2) or not 1 <= self.area_km2 <= 100_000:
            raise ValueError("Area outside Figure 8.3.2 (1–100000 km²)")
        if self.site_pmp_aep is None:
            if self.site_reference is not None:
                raise ValueError("Site reference requires a site PMP AEP")
        elif not (_reference(self.site_reference) and _number(self.site_pmp_aep) and 1e-7 <= self.site_pmp_aep <= 1e-4):
            raise ValueError("Site PMP AEP requires evidence and must be in [1e-7, 1e-4]")

    @property
    def pmp_aep(self) -> float:
        """Selected annual endpoint, defaulting to Figure 8.3.2's log-log segments."""
        return self.site_pmp_aep if self.site_pmp_aep is not None else max(100, self.area_km2) / 1e9

    @property
    def diagnostics(self) -> tuple[str, ...]:
        """Return notices attached to the selected annual rainfall and PMP probability basis."""
        uncertainty = (
            "Regional PMP AEP has subjective ~75% limits ×/÷10 and notional limits ×/÷100."
            if self.site_pmp_aep is None
            else "Site PMP AEP uncertainty must be assessed from the cited evidence."
        )
        notes = (_WARNING, uncertainty, "Review small South Australian GSAM cases separately (§3.5.2.3).")
        if not 25 <= self.area_km2 <= 15000:
            notes += ("Outside published test catchment range (25–15000 km²).",)
        return notes


@dataclass(frozen=True, slots=True)
class PointRainfall:
    """Book 2 point depths and independently supplied, applicable ARFs."""

    mm_1000: float
    mm_2000: float
    arf_1000: float
    arf_2000: float
    arf_reference: str

    def __post_init__(self) -> None:
        if not _reference(self.arf_reference) or not all(_number(x) and x <= 1 for x in (self.arf_1000, self.arf_2000)):
            raise ValueError("Supply documented ARFs in (0, 1]")
        if not _number(self.mm_1000) or not _number(self.mm_2000) or self.mm_1000 >= self.mm_2000:
            raise ValueError("Point depths must be positive and increasing")


@dataclass(frozen=True, slots=True)
class DurationAnchors:
    """Annual areal depths at 1:1000, 1:2000 and the qualified PMP endpoint."""

    duration_hours: float
    mm_1000: float
    mm_2000: float
    pmp_mm: float
    rare_reference: str
    pmp_reference: str
    point: PointRainfall | None = None

    def __post_init__(self) -> None:
        if not _reference(self.rare_reference) or not _reference(self.pmp_reference):
            raise ValueError("Document the very rare areal inputs and qualified annual PMP")
        if not _number(self.duration_hours) or self.duration_hours not in (
            0.5,
            1,
            2,
            3,
            6,
            12,
            24,
            36,
            48,
            72,
            96,
            120,
            144,
            168,
        ):
            raise ValueError("Unsupported duration (hours)")
        if self.point is not None and (
            self.mm_1000 != self.point.mm_1000 * self.point.arf_1000
            or self.mm_2000 != self.point.mm_2000 * self.point.arf_2000
        ):
            raise ValueError("Areal inputs do not match point depths reduced once")

    @classmethod
    def from_point(
        cls, duration_hours: float, point: PointRainfall, pmp_mm: float, rare_reference: str, pmp_reference: str
    ) -> "DurationAnchors":
        """Convert only the lower anchors, retaining point and ARF evidence."""
        return cls(
            duration_hours,
            point.mm_1000 * point.arf_1000,
            point.mm_2000 * point.arf_2000,
            pmp_mm,
            rare_reference,
            pmp_reference,
            point,
        )


@dataclass(frozen=True, slots=True)
class RainfallEstimate:
    """Record one requested annual exceedance probability and its depth or refusal."""

    basis: AnnualRainfall
    anchors: DurationAnchors
    aep: float
    depth_mm: float | None
    shape_ratio: float | None
    blocked_reason: str | None
    diagnostics: tuple[str, ...]


def _log_ratio(high: float, low: float) -> float:
    change = (high - low) / low
    return log1p(change) if isfinite(change) else log(high) - log(low)


@dataclass(frozen=True, slots=True)
class _Curve:
    anchors: DurationAnchors
    initial: float
    rise: float

    @property
    def shape(self) -> float:
        return self.initial / self.rise

    def crosses(self, longer: "_Curve") -> bool:
        """Check the minimum log-depth difference on the entire normalised interval."""
        a, b = self.anchors, longer.anchors
        if b.mm_1000 < a.mm_1000 or b.mm_2000 < a.mm_2000 or b.pmp_mm < a.pmp_mm:
            return True
        linear = longer.initial - self.initial
        quadratic = longer.rise - self.rise - linear
        if 0 < -linear < 2 * quadratic:
            return _log_ratio(b.mm_2000, a.mm_2000) < linear**2 / (4 * quadratic)
        return False

    def depth(self, aep: float, endpoint: float, span: float) -> float:
        a = self.anchors
        if aep == START_AEP:
            return a.mm_2000
        if aep == endpoint:
            return a.pmp_mm
        # Eqs 8.3.1–6 after cancellation of log(X2). Valid even for X2 = 1 mm.
        t = _log_ratio(START_AEP, aep) / span
        # Bound only binary64 evaluation noise after domain and shape validation.
        log_depth = log(a.mm_2000) + t * ((1 - t) * self.initial + t * self.rise)
        return max(a.mm_2000, min(a.pmp_mm, exp(min(log_depth, log(a.pmp_mm)))))


def estimate_rainfall(
    basis: AnnualRainfall, durations: tuple[DurationAnchors, ...], aeps: tuple[float, ...]
) -> tuple[RainfallEstimate, ...]:
    """Interpolate annual areal rainfall between the 1:2000 and PMP anchors.

    Parameters
    ----------
    basis : AnnualRainfall
        Common catchment, climate, annual basis and evidenced PMP probability.
    durations : tuple of DurationAnchors
        Unique durations in hours with annual depths in millimetres at
        1:1000, 1:2000 and the qualified PMP endpoint.
    aeps : tuple of float
        Requested annual exceedance probability fractions. Valid values range
        from the selected PMP AEP to 1/2000, inclusive.

    Returns
    -------
    tuple of RainfallEstimate
        Results in duration-major input order, with depth in millimetres or
        the reason a request was refused.

    Notes
    -----
    Use the quadratic relation in log probability and log depth. A curve
    requires strictly increasing positive anchor depths and a shape ratio
    from 0.25 to 2. Duration crossings are checked over the full interval.
    The caller establishes source coverage and verifies eligibility for any
    point-to-area conversion.

    References
    ----------
    Australian Rainfall and Runoff, Book 8 v4.2, section 3.5.2.3 and
    Eqs. 8.3.1–8.3.6. See Book 2, Table 2.4.1 for area reduction limits.
    """
    if not durations or not aeps or len({a.duration_hours for a in durations}) != len(durations):
        raise ValueError("Supply unique durations and at least one AEP")
    span = _log_ratio(START_AEP, basis.pmp_aep)
    curves: dict[float, _Curve] = {}
    errors: dict[float, str] = {}
    for a in durations:
        h = a.duration_hours
        if a.point is not None:
            if basis.area_km2 > 30000 or (h <= 12 and basis.area_km2 > 1000):
                errors[h] = "Point conversion outside ARR Book 2 Table 2.4.1. Supply documented areal anchors"
                continue
            if basis.area_km2 == 1 and (a.point.arf_1000 != 1 or a.point.arf_2000 != 1):
                errors[h] = "ARR Book 2 requires unity ARFs at 1 km²"
                continue
        if not all(_number(x) for x in (a.mm_1000, a.mm_2000, a.pmp_mm)) or not a.mm_1000 < a.mm_2000 < a.pmp_mm:
            errors[h] = "Require positive finite depths in order 1:1000 < 1:2000 < PMP"
            continue
        initial = span * _log_ratio(a.mm_2000, a.mm_1000) / log(SLOPE_AEP / START_AEP)
        curve = _Curve(a, initial, _log_ratio(a.pmp_mm, a.mm_2000))
        curves[h] = curve
        # Allow four binary64 ulps for composed logs at the inclusive limits.
        if not 0.25 - 4 * ulp(0.25) <= curve.shape <= 2 + 4 * ulp(2):
            errors[h] = "Shape ratio outside [0.25, 2] (§3.5.2.3)"
    valid = [curves[h] for h in sorted(curves) if h not in errors]
    for short, long in pairwise(valid):
        if short.crosses(long):
            for item in valid:
                errors[item.anchors.duration_hours] = (
                    f"Duration crossing at {short.anchors.duration_hours:g} and {long.anchors.duration_hours:g} h"
                )
            break
    results: list[RainfallEstimate] = []
    for row in durations:
        fitted = curves.get(row.duration_hours)
        for aep in aeps:
            reason = errors.get(row.duration_hours)
            depth = None
            if not _number(aep) or not basis.pmp_aep <= aep <= START_AEP:
                reason = "AEP must lie between the selected PMP AEP and 1:2000 inclusive"
            elif reason is None and fitted is not None:
                depth = fitted.depth(aep, basis.pmp_aep, span)
            results.append(
                RainfallEstimate(basis, row, aep, depth, fitted.shape if fitted else None, reason, basis.diagnostics)
            )
    return tuple(results)
