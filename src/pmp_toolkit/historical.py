"""Read manually transcribed PMP tables and compare specific historical assessment stages (#98)."""

import csv
import io
import json
import math
import re
from collections import Counter
from dataclasses import asdict, dataclass, fields, replace
from fractions import Fraction
from hashlib import sha256
from typing import Literal

from pmp_toolkit.core.codec import result_to_json
from pmp_toolkit.core.models import AssessmentResult, ManualCatchment, Method, PointAreaCatchment, Season
from pmp_toolkit.core.units import convert_exact
from pmp_toolkit.reporting import ReportDepthRow, assessment_report_data

_SCHEMA = "pmp-history/1"
_DEPTH_UNITS = frozenset(
    ("mm", "millimeter", "millimetre", "cm", "centimeter", "centimetre", "m", "meter", "metre", "in", "inch")
)


def _number(text: str) -> float:
    if len(text) > 64 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text):
        raise ValueError("Expected unsigned decimal notation")
    value = float(text)
    if not math.isfinite(value) or (value == 0 and text.strip("0.")):
        raise ValueError("Number outside supported precision")
    return value


def _label(text: object) -> bool:
    return isinstance(text, str) and text == text.strip() and all(c.isprintable() for c in text)


@dataclass(frozen=True, slots=True, order=True, kw_only=True)
class HistoricalDepth:
    """A transcription. Keep printed depth and precision in the original unit, including trailing zeros."""

    study_id: str
    edition: str
    locator: str
    catchment_id: str
    geometry_reference: str
    area_km2: float
    case_id: str
    method: str
    season: str
    duration_s: int
    climate_basis: str
    stage: str
    component: str
    adoption: str
    depth: str
    unit: str
    resolution: str

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            if key not in ("area_km2", "duration_s") and not _label(value):
                raise ValueError(f"Invalid text for {key}")
        if not all((self.study_id, self.edition, self.locator)):
            raise ValueError("A study, edition and source locator are required")
        if type(self.duration_s) is not int or self.duration_s <= 0:
            raise ValueError("Expected positive integer duration_s")
        if type(self.area_km2) not in (int, float) or not math.isfinite(self.area_km2) or self.area_km2 < 0:
            raise ValueError("Invalid area_km2")
        _number(self.depth)
        if self.unit not in _DEPTH_UNITS or _number(self.resolution) <= 0:
            raise ValueError("Unsupported unit, depth or resolution")

    @property
    def depth_mm(self) -> float:
        """Transcribed rainfall depth expressed in millimetres."""
        return float(convert_exact(Fraction(self.depth), self.unit, "mm"))

    @property
    def half_step_mm(self) -> float:
        """Half the printed depth increment in millimetres."""
        return float(convert_exact(Fraction(self.resolution) / 2, self.unit, "mm"))

    def within_half_step(self, value_mm: float) -> bool:
        # Convert each decimal endpoint to binary64 once. Subtracting rounded
        # floats instead can reject an exact boundary, e.g. 100.55 mm for 10.06 cm.
        """Whether the difference falls within half the printed depth increment."""
        centre = convert_exact(Fraction(self.depth), self.unit, "mm")
        half = convert_exact(Fraction(self.resolution) / 2, self.unit, "mm")
        return float(centre - half) <= value_mm <= float(centre + half)


_NAMES = tuple(f.name for f in fields(HistoricalDepth))
HISTORY_HEADER = ("schema", *_NAMES)


def read_history(document: str) -> tuple[HistoricalDepth, ...]:
    """Parse a complete UTF-8 CSV string. Reject structural defects without returning a partial table."""
    reader = csv.reader(io.StringIO(document.removeprefix("\ufeff"), newline=""), strict=True)
    rows: list[HistoricalDepth] = []
    try:
        if tuple(next(reader, ())) != HISTORY_HEADER:
            raise ValueError("Expected pmp-history/1 header")
        for cells in reader:
            if len(cells) != len(HISTORY_HEADER) or cells[0] != _SCHEMA or not re.fullmatch("[0-9]+", cells[10]):
                raise ValueError("Invalid schema, field count or duration_s")
            rows.append(
                HistoricalDepth(
                    study_id=cells[1],
                    edition=cells[2],
                    locator=cells[3],
                    catchment_id=cells[4],
                    geometry_reference=cells[5],
                    area_km2=_number(cells[6]),
                    case_id=cells[7],
                    method=cells[8],
                    season=cells[9],
                    duration_s=int(cells[10]),
                    climate_basis=cells[11],
                    stage=cells[12],
                    component=cells[13],
                    adoption=cells[14],
                    depth=cells[15],
                    unit=cells[16],
                    resolution=cells[17],
                )
            )
        if not rows:
            raise ValueError("Empty historical table")
    except (csv.Error, ValueError) as exc:
        raise ValueError(f"History line {reader.line_num}: {exc}") from exc
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class Comparison:
    """Matching outcome for one transcribed historical depth."""

    source: HistoricalDepth
    status: Literal["matched", "incompatible", "ambiguous", "unmatched"]
    reason: str
    case_id: str | None = None
    calculation: str | None = None
    review: str | None = None
    toolkit_mm: float | None = None
    difference_mm: float | None = None
    relative_difference: float | None = None
    within_half_step: bool | None = None


@dataclass(frozen=True, slots=True)
class ComparisonReport:
    """Historical comparisons tied to the assessment and catchment evidence."""

    assessment_sha256: str
    catchment_id: str
    geometry_reference: str
    area_km2: float
    rows: tuple[Comparison, ...]
    unpaired: tuple[ReportDepthRow, ...]

    def to_json(self) -> str:
        """Lossless comparison including Toolkit stages with no matched source."""
        records = [
            {**asdict(row), "reference_mm": row.source.depth_mm, "half_step_mm": row.source.half_step_mm}
            for row in self.rows
        ]
        return json.dumps(
            {"schema": "pmp-comparison/1", **asdict(self), "rows": records}, sort_keys=True, allow_nan=False
        )

    def to_csv(self) -> str:
        """Flat review table with one line per original source row."""
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(
            (
                *_NAMES,
                "reference_mm",
                "half_step_mm",
                "status",
                "reason",
                "toolkit_case_id",
                "calculation",
                "review",
                "toolkit_mm",
                "difference_mm",
                "relative_difference",
                "within_half_step",
            )
        )
        for row in self.rows:
            source = row.source
            # Protect spreadsheet users from formulas in imported labels. JSON retains exact labels.
            writer.writerow(
                tuple(
                    "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
                    for v in (
                        *asdict(source).values(),
                        source.depth_mm,
                        source.half_step_mm,
                        row.status,
                        row.reason,
                        row.case_id,
                        row.calculation,
                        row.review,
                        row.toolkit_mm,
                        row.difference_mm,
                        row.relative_difference,
                        row.within_half_step,
                    )
                )
            )
        return output.getvalue()


def _season(season: Season) -> str:
    return season.kind.value if season.month is None else f"monthly-{season.month:02d}"


def compare_history(
    result: AssessmentResult,
    rows: tuple[HistoricalDepth, ...],
    *,
    catchment_id: str,
    geometry_reference: str,
    area_km2: float,
) -> ComparisonReport:
    """Compare recorded rainfall depths against an assessment.

    Parameters
    ----------
    result : AssessmentResult
        Assessment containing the candidate cases.
    rows : tuple of HistoricalDepth
        Transcribed depths with their original precision and units.
    catchment_id : str
        Identifier used to match the historical catchment.
    geometry_reference : str
        Evidence establishing the catchment geometry.
    area_km2 : float
        Resolved area in square kilometres, verified by the caller for polygons.

    Returns
    -------
    ComparisonReport
        Match decisions and discrepancies, including ambiguous and unmatched rows.
    """
    if not all(_label(v) and v for v in (catchment_id, geometry_reference)):
        raise ValueError("Supply the assessed catchment and geometry evidence")
    if type(area_km2) not in (int, float) or not math.isfinite(area_km2) or area_km2 < 0:
        raise ValueError("Invalid area_km2")
    catchment = result.request.catchment
    if isinstance(catchment, (ManualCatchment, PointAreaCatchment)) and catchment.area_km2 != area_km2:
        raise ValueError("Area disagrees with assessment request")
    if not rows:
        raise ValueError("Empty historical table")
    depths = {
        (r.record_id, r.duration_s, r.stage, r.component or ""): r
        for r in assessment_report_data(result).depth_rows
        if r.depth_mm is not None
    }
    paired: set[ReportDepthRow] = set()

    def source_key(row: HistoricalDepth) -> HistoricalDepth:
        # Conflicting transcriptions at the same source coordinates must not become independent matches.
        case_id = row.case_id
        if not case_id:
            ids = [c.case_id for c in result.cases if c.method == row.method and _season(c.season) == row.season]
            if len(ids) == 1:
                case_id = ids[0]
        return replace(row, case_id=case_id, depth="0", resolution="1", unit="mm")

    counts = Counter(source_key(row) for row in rows)

    def compare(row: HistoricalDepth) -> Comparison:
        if counts[source_key(row)] > 1:
            return Comparison(row, "ambiguous", "duplicate transcription")
        if (row.catchment_id, row.geometry_reference, row.area_km2) != (catchment_id, geometry_reference, area_km2):
            return Comparison(row, "incompatible", "catchment, geometry evidence or area differs")
        if row.climate_basis != "historical":
            return Comparison(row, "incompatible", "missing or unsupported climate basis")
        if row.method not in (Method.GSDM, Method.GTSMR, Method.GSAM) or not row.season:
            return Comparison(row, "incompatible", "unsupported method or missing season")
        if row.adoption not in ("adopted", "not_adopted") or (row.stage == "adopted") != (row.adoption == "adopted"):
            return Comparison(row, "incompatible", "adoption inconsistent with stage")
        candidates = [c for c in result.cases if not row.case_id or c.case_id == row.case_id]
        if not candidates:
            return Comparison(row, "unmatched", "case unavailable")
        candidates = [c for c in candidates if c.method == row.method and _season(c.season) == row.season]
        if not candidates:
            return Comparison(row, "incompatible", "method or season differs")
        if len(candidates) > 1:
            return Comparison(row, "ambiguous", "supply an explicit case_id")
        case = candidates[0]
        key = (case.case_id, row.duration_s, row.stage, row.component)
        identity = (case.case_id, case.calculation.value, case.review.value)
        depth = depths.get(key)
        if depth is None or depth.depth_mm is None:
            if not any(d.duration_s == row.duration_s for d in case.depths):
                return Comparison(row, "unmatched", "duration unavailable", *identity)
            return Comparison(row, "incompatible", "stage or component unavailable", *identity)
        difference = depth.depth_mm - row.depth_mm
        relative = difference / row.depth_mm if row.depth_mm else None
        if relative is not None and not math.isfinite(relative):
            return Comparison(row, "incompatible", "relative difference overflow", *identity)
        paired.add(depth)
        return Comparison(
            row,
            "matched",
            "",
            *identity,
            depth.depth_mm,
            difference,
            relative,
            row.within_half_step(depth.depth_mm),
        )

    compared = tuple(compare(row) for row in sorted(rows))
    unpaired = tuple(depths[key] for key in sorted(depths) if depths[key] not in paired)
    return ComparisonReport(
        sha256(result_to_json(result).encode()).hexdigest(),
        catchment_id,
        geometry_reference,
        area_km2,
        compared,
        unpaired,
    )
