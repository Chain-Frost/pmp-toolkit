"""GSAM worksheet arithmetic; not a geographic or final-envelope assessment."""

from dataclasses import dataclass
from math import isfinite

from pmp_toolkit.core.models import DepthEstimate, RawDepth

# HRS4, chapter 4; corroborated by the published two-season worksheets.
SUMMER_STANDARD_EPW_MM = 80.8
AUTUMN_STANDARD_EPW_MM = 71.0
WORKSHEET_DURATIONS_S = (86400, 129600, 172800, 259200, 345600)


def _positive(value: float, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a positive finite number")
    try:
        valid = isfinite(value) and value > 0
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(f"{label} must be a positive finite number")


def _evidence(value: str, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} requires explicit evidence")


def modified_topographic_factor(enhancement: float) -> float:
    """HRS4 Fig. 4.4 modification of an *unmodified* point enhancement.

    Do not apply to a prepared, already modified TAF field. The transformation
    is nonlinear and precedes spatial averaging of the unmodified field.
    """
    _positive(enhancement, "enhancement")
    if enhancement <= 1:
        return 1.0
    if enhancement <= 1.5:
        return float(enhancement)
    if enhancement < 2.5:
        return 0.5 * enhancement + 0.75
    return 2.0


@dataclass(frozen=True, slots=True)
class CatchmentFactors:
    """Explicit native-grid means or independently evidenced worksheet inputs.

    Summer/annual and autumn EPW must be supplied separately. TAF is already
    modified; no GTSMR decay adjustment or additional elevation correction.
    """

    summer_epw_mm: float
    autumn_epw_mm: float
    taf: float
    summer_evidence: str
    autumn_evidence: str
    taf_evidence: str

    def __post_init__(self) -> None:
        _positive(self.summer_epw_mm, "summer EPW")
        _positive(self.autumn_epw_mm, "autumn EPW")
        _positive(self.taf, "modified TAF")
        if not 1 <= self.taf <= 2:
            raise ValueError("modified TAF must lie in [1, 2]")
        _evidence(self.summer_evidence, "summer EPW")
        _evidence(self.autumn_evidence, "autumn EPW")
        _evidence(self.taf_evidence, "TAF")

    @property
    def summer_maf(self) -> float:
        return self.summer_epw_mm / SUMMER_STANDARD_EPW_MM

    @property
    def autumn_maf(self) -> float:
        return self.autumn_epw_mm / AUTUMN_STANDARD_EPW_MM


@dataclass(frozen=True, slots=True)
class PreliminaryResult:
    """Unenveloped worksheet values, not an adopted design estimate."""

    factors: CatchmentFactors
    raw_depth_evidence: str
    summer_adjusted_mm: float
    autumn_adjusted_mm: float
    depth: DepthEstimate


def calculate_preliminary(
    duration_s: int,
    summer_raw_mm: float,
    autumn_raw_mm: float,
    factors: CatchmentFactors,
    *,
    raw_depth_evidence: str,
) -> PreliminaryResult:
    """Calculate two-season GSAM preliminary depth from explicit raw depths.

    Only worksheet durations are accepted here. This is not a statement of
    eligibility for every location or area. The caller must establish the
    applicable source curves and geographic/duration/season domain separately.
    No interpolation, duration envelope, rounding or engineering adoption.
    """
    if type(duration_s) is not int or duration_s not in WORKSHEET_DURATIONS_S:
        raise ValueError("unsupported GSAM worksheet duration")
    _positive(summer_raw_mm, "summer raw depth")
    _positive(autumn_raw_mm, "autumn raw depth")
    _evidence(raw_depth_evidence, "raw depths")

    summer = summer_raw_mm * factors.summer_maf * factors.taf
    autumn = autumn_raw_mm * factors.autumn_maf * factors.taf
    _positive(summer, "summer adjusted depth")
    _positive(autumn, "autumn adjusted depth")
    return PreliminaryResult(
        factors=factors,
        raw_depth_evidence=raw_depth_evidence,
        summer_adjusted_mm=summer,
        autumn_adjusted_mm=autumn,
        depth=DepthEstimate(
            duration_s=duration_s,
            raw_depths=(RawDepth("summer", summer_raw_mm), RawDepth("autumn", autumn_raw_mm)),
            adjusted_mm=max(summer, autumn),
        ),
    )
