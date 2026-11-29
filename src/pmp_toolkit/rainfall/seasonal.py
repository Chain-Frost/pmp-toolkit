"""Explicit seasonal candidate arithmetic, independent of baseline execution."""

from dataclasses import dataclass

from pmp_toolkit.core.models import Method, Season, SeasonKind, _instance, _number, _positive_int, _text
from pmp_toolkit.rainfall.climate import Evidence, HistoricalDepth, _require_review


@dataclass(frozen=True, slots=True)
class MonthlyDepth:
    annual: HistoricalDepth
    season: Season
    area_km2: float
    northernmost_latitude_deg: float
    eligibility_reference: str
    moisture_percent: float
    factor_evidence: Evidence
    depth_mm: float
    development_only: bool


def gsdm_monthly_depth(
    annual: HistoricalDepth,
    *,
    month: int,
    area_km2: float,
    northernmost_latitude_deg: float,
    eligibility_reference: str,
    moisture_percent: float,
    factor_evidence: Evidence,
    development_only: bool = False,
) -> MonthlyDepth:
    """Apply one explicit Figure 7 percentage to an annual GSDM gross depth.

    Pending review, restrict all plotted months to the conservative winter
    area cap. Northernmost latitude and eligibility refer to the whole
    catchment, not just its centroid. No supplied figure values are bundled.
    """
    _instance(annual, HistoricalDepth, "annual historical depth")
    if annual.method is not Method.GSDM or annual.season.kind is not SeasonKind.ANNUAL:
        raise ValueError("Figure 7 requires an unscaled annual GSDM depth")
    _positive_int(month, "month")
    if not 4 <= month <= 11:
        raise ValueError("Figure 7 only provides April through November")
    _number(area_km2, "catchment area", nonnegative=True)
    if area_km2 > 500:
        raise ValueError("Seasonal candidate exceeds conservative 500 km² limit")
    _number(northernmost_latitude_deg, "northernmost latitude")
    if not -90 <= northernmost_latitude_deg < -30:
        raise ValueError("Figure 7 requires a catchment entirely south of 30 degrees south")
    if annual.estimate.duration_s > 21600:
        raise ValueError("GSDM duration exceeds six hours")
    _text(eligibility_reference, "reviewed catchment and duration eligibility")
    _number(moisture_percent, "monthly moisture percentage")
    if not 0 < moisture_percent <= 100:
        raise ValueError("Monthly moisture percentage must be in (0, 100]")
    _instance(factor_evidence, Evidence, "monthly factor evidence")
    _require_review((annual.evidence, factor_evidence), development_only)
    return MonthlyDepth(
        annual,
        Season(SeasonKind.MONTHLY, month),
        area_km2,
        northernmost_latitude_deg,
        eligibility_reference,
        moisture_percent,
        factor_evidence,
        annual.depth_mm * (moisture_percent / 100),
        development_only,
    )
