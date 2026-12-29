"""Strict CSV adapters for catchment inputs and independent feature selection."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, TextIO, cast

from pmp_toolkit.core.models import (
    CatchmentInput,
    CoordinateRole,
    Footprint,
    GeometryCatchment,
    ManualCatchment,
    PointAreaCatchment,
    VectorCatchment,
)

if TYPE_CHECKING:
    from pmp_toolkit.workflow import RuleAssessmentRun

_HEADER = ["id", "x", "y", "crs", "area_km2"]
_FIELDS = {
    "vector": {"path", "layer", "id_field", "feature_ids"},
    "geometry": {"wkt", "crs"},
    "point_area": {"x", "y", "crs", "area_km2", "role", "footprint", "aspect_ratio", "orientation_deg"},
    "manual": {"area_km2", "manual_evidence_id"},
}
_ALL_FIELDS = {"id", "kind"}.union(*_FIELDS.values())


@dataclass(frozen=True, slots=True)
class BatchInput:
    """Parsed batch row and its input identity."""

    identifier: str
    catchment: CatchmentInput
    manual_evidence_id: str | None = None


def read_point_batch(lines: Iterable[str]) -> tuple[tuple[str, PointAreaCatchment], ...]:
    """Read a declared GIS-order coordinate CSV; do not infer CRS or area units."""
    reader = csv.reader(lines, strict=True)
    if next(reader, None) != _HEADER:
        raise ValueError("CSV header must be id,x,y,crs,area_km2")
    result: list[tuple[str, PointAreaCatchment]] = []
    seen: set[str] = set()
    for row in reader:
        if len(row) != len(_HEADER):
            raise ValueError(f"CSV line {reader.line_num}: incorrect number of fields")
        identifier, x, y, crs, area = row
        if not identifier.strip() or identifier in seen:
            raise ValueError(f"CSV line {reader.line_num}: blank or duplicate ID")
        try:
            request = PointAreaCatchment(float(x), float(y), crs, float(area))
        except ValueError as error:
            raise ValueError(f"CSV line {reader.line_num}: invalid screening input") from error
        seen.add(identifier)
        result.append((identifier, request))
    if not result:
        raise ValueError("CSV batch must contain at least one catchment")
    return tuple(result)


def _feature_ids(value: str) -> tuple[str, ...]:
    if not value:
        return ()
    parsed: object = json.loads(value)
    if not isinstance(parsed, list):
        raise ValueError("feature_ids must be a JSON array of strings")
    result: list[str] = []
    for item in cast(list[object], parsed):
        if not isinstance(item, str):
            raise ValueError("feature_ids must be a JSON array of strings")
        result.append(item)
    return tuple(result)


def _parse_row(row: dict[str, str]) -> BatchInput:
    identifier, kind = row["id"], row["kind"]
    if kind not in _FIELDS:
        raise ValueError("unknown catchment kind")
    if any(value for name, value in row.items() if name not in _FIELDS[kind] | {"id", "kind"}):
        raise ValueError("nonempty fields belong to a different catchment kind")
    if kind == "vector":
        request = VectorCatchment(
            row.get("path", ""),
            row.get("layer") or None,
            row.get("id_field") or None,
            _feature_ids(row.get("feature_ids", "")),
        )
        return BatchInput(identifier, request)
    if kind == "geometry":
        return BatchInput(identifier, GeometryCatchment(row.get("wkt", ""), row.get("crs", "")))
    if kind == "manual":
        evidence = row.get("manual_evidence_id") or None
        if evidence is not None and not evidence.strip():
            raise ValueError("manual evidence ID must be nonblank")
        return BatchInput(identifier, ManualCatchment(float(row.get("area_km2", ""))), evidence)
    ratio, angle = row.get("aspect_ratio"), row.get("orientation_deg")
    return BatchInput(
        identifier,
        PointAreaCatchment(
            float(row.get("x", "")),
            float(row.get("y", "")),
            row.get("crs", ""),
            float(row.get("area_km2", "")),
            CoordinateRole(row.get("role") or CoordinateRole.REPRESENTATIVE.value),
            Footprint(row.get("footprint") or Footprint.POINT_SAMPLE.value),
            None if not ratio else float(ratio),
            None if not angle else float(angle),
        ),
    )


def read_catchment_batch(lines: Iterable[str]) -> tuple[BatchInput, ...]:
    """Read mixed input kinds without file access; the caller defines the relative-path base."""
    reader = csv.reader(lines, strict=True)
    header = next(reader, None)
    if not header:
        raise ValueError("batch requires unique known headers including id and kind")
    fields = set(header)
    if not {"id", "kind"} <= fields or not fields <= _ALL_FIELDS or len(fields) != len(header):
        raise ValueError("batch requires unique known headers including id and kind")
    result: list[BatchInput] = []
    seen: set[str] = set()
    for values in reader:
        if len(values) != len(header):
            raise ValueError(f"CSV line {reader.line_num}: incorrect number of fields")
        row = dict(zip(header, values, strict=True))
        identifier = row["id"]
        if not identifier.strip() or identifier in seen:
            raise ValueError(f"CSV line {reader.line_num}: blank or duplicate ID")
        try:
            result.append(_parse_row(row))
        except ValueError as error:
            raise ValueError(f"CSV line {reader.line_num}: {error}") from error
        seen.add(identifier)
    if not result:
        raise ValueError("CSV batch must contain at least one catchment")
    return tuple(result)


def read_feature_batch(lines: Iterable[str]) -> tuple[tuple[int, dict[str, str]], ...]:
    """Validate the table and identifiers before assessing any feature."""
    fields = {"feature_id", "mean_elevation_m", "eaf", "smooth_fraction", "rough_fraction", "input_evidence"}
    reader = csv.reader(lines, strict=True)
    rows: list[tuple[int, dict[str, str]]] = []
    seen: set[str] = set()
    try:
        header = next(reader, None)
        if not header or "feature_id" not in header or set(header) - fields or len(set(header)) != len(header):
            raise ValueError("Feature CSV requires unique known headers including feature_id")
        for values in reader:
            if len(values) != len(header):
                raise ValueError(f"CSV line {reader.line_num}: incorrect number of fields")
            row = dict(zip(header, values, strict=True))
            identifier = row["feature_id"]
            if not identifier.strip() or identifier in seen:
                raise ValueError(f"CSV line {reader.line_num}: blank or duplicate feature ID")
            seen.add(identifier)
            rows.append((reader.line_num, row))
    except csv.Error as error:
        raise ValueError(f"CSV line {reader.line_num}: {error}") from error
    if not rows:
        raise ValueError("Feature CSV requires at least one row")
    return tuple(rows)


_SUMMARY_FIELDS = (
    "line",
    "feature_id",
    "exit_code",
    "status",
    "area_km2",
    "case_id",
    "method",
    "season",
    "zone_id",
    "duration_s",
    "applicability",
    "case_availability",
    "case_calculation",
    "review",
    "raw_depths_mm",
    "adjusted_mm",
    "preliminary_rounded_mm",
    "candidate_mm",
    "adopted_mm",
    "reason",
    "diagnostics",
)


def spreadsheet_text(value: object) -> object:
    """Keep formula-like input inert when a spreadsheet opens the summary."""
    if isinstance(value, str) and value.lstrip().startswith(("'", "=", "+", "-", "@")):
        return "'" + value
    return value


class FeatureSummary:
    """Write one row per duration decision, retaining errors and unresolved cases."""

    def __init__(self, stream: TextIO) -> None:
        self.writer: csv.DictWriter[str] = csv.DictWriter(stream, fieldnames=_SUMMARY_FIELDS)
        self.writer.writeheader()

    def error(self, line: int, identifier: str, code: int, status: str, message: str) -> None:
        """Write a classified failure for one input row."""
        self.writer.writerow(
            dict(
                line=line,
                feature_id=spreadsheet_text(identifier),
                exit_code=code,
                status=status,
                reason=spreadsheet_text(message),
            )
        )

    def assessment(self, line: int, identifier: str, code: int, run: RuleAssessmentRun) -> None:
        """Write the assessment summary for a single feature."""
        common: dict[str, object] = dict(
            line=line, feature_id=spreadsheet_text(identifier), exit_code=code, status="assessed"
        )
        for case in run.result.cases:
            decisions = [
                d for d in run.decisions if (d.method, d.season, d.zone_id) == (case.method, case.season, case.zone_id)
            ]
            depths = {depth.duration_s: depth for depth in case.depths}
            diagnostics = " | ".join(item.message for item in case.diagnostics if item.code != "applicability_decision")
            for decision in decisions or [None]:
                depth = depths.get(decision.duration_s) if decision else None
                self.writer.writerow(
                    {
                        **common,
                        "area_km2": run.catchment.area_km2,
                        "case_id": case.case_id,
                        "method": case.method.value,
                        "season": case.season.kind.value,
                        "zone_id": spreadsheet_text(case.zone_id),
                        "duration_s": decision.duration_s if decision else None,
                        "applicability": (decision.applicability if decision else case.applicability).value,
                        "case_availability": case.availability.value,
                        "case_calculation": case.calculation.value,
                        "review": case.review.value,
                        "raw_depths_mm": json.dumps({r.component: r.depth_mm for r in depth.raw_depths})
                        if depth and depth.raw_depths
                        else None,
                        "adjusted_mm": depth.adjusted_mm if depth else None,
                        "preliminary_rounded_mm": depth.preliminary_rounded_mm if depth else None,
                        "candidate_mm": depth.candidate_mm if depth else None,
                        "adopted_mm": depth.adopted_mm if depth else None,
                        "reason": spreadsheet_text(decision.reason) if decision else None,
                        "diagnostics": spreadsheet_text(diagnostics),
                    }
                )
