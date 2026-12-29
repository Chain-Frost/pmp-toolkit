"""Offline polygon assessment with session-scoped rule reuse and independent batch rows."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from io import StringIO
from pathlib import Path
from types import MappingProxyType
from typing import Self

from pmp_toolkit._publication import staged_output
from pmp_toolkit.core.models import Applicability, AssessmentRequest, CalculationStatus, Method, Season, VectorCatchment
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.data.contract import (
    AmbiguousResource,
    IncompatibleResource,
    MissingResource,
    NotAdmitted,
    PackError,
    read_limited,
)
from pmp_toolkit.data.raster import RasterCoverageError
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.gis.batch import FeatureSummary, read_feature_batch
from pmp_toolkit.reporting import report_json_record
from pmp_toolkit.workflow import CandidateOptions, FactorRoute, RuleAssessmentRun, polygon_overrides


def assessment_status(run: RuleAssessmentRun, *, calculate: bool) -> int:
    applicable = [case for case in run.result.cases if case.applicability is Applicability.APPLICABLE]
    complete = not calculate or all(case.calculation is CalculationStatus.COMPUTED for case in applicable)
    return 0 if applicable and complete else 8


def error_status(error: Exception) -> tuple[int, str]:
    if isinstance(error, MissingResource):
        return 3, "missing"
    if isinstance(error, IncompatibleResource):
        return 4, "incompatible"
    if isinstance(error, AmbiguousResource):
        return 5, "ambiguous"
    if isinstance(error, NotAdmitted):
        return 6, "not_admitted"
    if isinstance(error, (PackError, OSError)):
        return 7, "data_error"
    return 2, "invalid_input"


def error_record(status: str, error: Exception) -> dict[str, object]:
    record: dict[str, object] = {"status": status, "message": str(error)}
    if isinstance(error, RasterCoverageError):
        record["coverage"] = {
            "status": "unavailable",
            "centre_count": error.centre_count,
            "valid_count": error.valid_count,
            "nodata_count": error.nodata_count,
            "invalid_count": error.invalid_count,
        }
    return record


def _optional_number(fields: Mapping[str, str], name: str) -> float | None:
    value = fields.get(name)
    if not value:
        return None
    try:
        return float(value)
    except ValueError as error:
        raise ValueError(f"Invalid numeric value for {name}") from error


@dataclass(frozen=True, slots=True)
class FeatureResult:
    """One CSV line and its assessment trace or classified error.

    A trace can retain blocked cases. Inspect the row exit code and the
    case statuses before using calculated depths.
    """

    line: int
    feature_id: str
    exit_code: int
    run: RuleAssessmentRun | None
    error: dict[str, object] | None = None

    def record(self) -> dict[str, object]:
        row: dict[str, object] = {"line": self.line, "feature_id": self.feature_id, "exit_code": self.exit_code}
        if self.run is not None:
            row["run"] = report_json_record(asdict(self.run))
        elif self.error is not None:
            row.update(self.error)
        return row


@dataclass(frozen=True, slots=True)
class BatchResult:
    """Independent rows in input order, available only after source verification."""

    rows: tuple[FeatureResult, ...]

    @property
    def exit_code(self) -> int:
        """Match the CLI while retaining each individual row's status."""
        return 8 if any(row.exit_code for row in self.rows) else 0

    def record(self) -> dict[str, object]:
        """Return the versioned assess-polygon --features-csv JSON document."""
        return {
            "kind": "australian_rule_assessment_batch",
            "schema_version": 1,
            "rows": [row.record() for row in self.rows],
        }

    def write_summary(self, destination: Path | str) -> None:
        """Write the same spreadsheet-safe CSV as assess-polygon --summary-csv."""
        with (
            staged_output(Path(destination).expanduser()) as path,
            path.open("x", encoding="utf-8", newline="") as stream,
        ):
            summary = FeatureSummary(stream)
            for row in self.rows:
                if row.run is not None:
                    summary.assessment(row.line, row.feature_id, row.exit_code, row.run)
                elif row.error is not None:
                    summary.error(
                        row.line, row.feature_id, row.exit_code, str(row.error["status"]), str(row.error["message"])
                    )


class FeatureTable:
    """Feature parameters parsed before opening external registries."""

    def __init__(self, parameters: Path | str) -> None:
        source = Path(parameters).expanduser()
        try:
            data = read_limited(source, 4 * 1024**2)
        except (OSError, PackError) as error:
            raise ValueError(f"Cannot read input document: {source}: {error}") from error
        parsed = read_feature_batch(StringIO(data.decode("utf-8-sig"), newline=""))
        self._rows = tuple((line, MappingProxyType(fields)) for line, fields in parsed)

    @property
    def rows(self) -> tuple[tuple[int, Mapping[str, str]], ...]:
        return self._rows


class AssessmentSession:
    """Reuse pinned registries and prepared national rules within one project."""

    def __init__(
        self, registries: RegistrySet, *, qualification_bytes: bytes | None = None, expected_sha256: str | None = None
    ) -> None:
        self._registries = registries
        self._qualification = qualification_bytes
        self._digest = expected_sha256
        self._prepared: dict[
            tuple[tuple[int, ...] | None, str | None, Path], Callable[[AssessmentRequest], RuleAssessmentRun]
        ] = {}

    @classmethod
    def open(cls, config: Path | str, *, allow_synthetic: bool = False) -> Self:
        """Open a pinned version-1 JSON project using its local installed profiles."""
        return cls(read_project_config(Path(config)).open_registries(allow_synthetic=allow_synthetic))

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self._prepared.clear()

    def assess_polygon(
        self,
        path: Path | str,
        *,
        layer: str | None = None,
        id_field: str | None = None,
        feature_ids: tuple[str, ...] = (),
        methods: tuple[Method, ...] | None = None,
        seasons: tuple[Season, ...] | None = None,
        durations_s: tuple[int, ...] | None = None,
        area_evidence: str | None = None,
        mean_elevation_m: float | None = None,
        eaf: float | None = None,
        smooth_fraction: float | None = None,
        rough_fraction: float | None = None,
        input_evidence: str | None = None,
        base: Path = Path("."),
    ) -> RuleAssessmentRun:
        """Return the rule decisions and assessment cases for one catchment.

        Multiple selected features describe one combined catchment. Relative
        vector paths resolve against base. Durations are whole seconds. Defaults
        consider all methods, annual and winter seasons, and rule durations.

        Supply area_evidence to request native calculation. For GSDM, supply
        mean elevation in metres or a dimensionless EAF, plus terrain fractions
        as required. User-supplied factors require input_evidence. With area
        evidence omitted, the run contains only eligibility results.
        """
        request = AssessmentRequest(
            VectorCatchment(str(path), layer, id_field, feature_ids),
            methods=methods,
            seasons=seasons,
            durations_s=durations_s,
            overrides=polygon_overrides(
                area_evidence=area_evidence,
                mean_elevation_m=mean_elevation_m,
                eaf=eaf,
                smooth_fraction=smooth_fraction,
                rough_fraction=rough_fraction,
                input_evidence=input_evidence,
            ),
            packs=self._registries.packs,
        )
        key = (durations_s, area_evidence, base)
        if key not in self._prepared:
            try:
                from pmp_toolkit.gis.bom_rules import prepare_australian_assessment
            except ImportError as error:
                raise IncompatibleResource("Install pmp-toolkit[gis] to assess national applicability") from error
            options = None if area_evidence is None else CandidateOptions(FactorRoute.NATIVE, area_evidence)
            self._prepared[key] = prepare_australian_assessment(
                self._registries,
                self._qualification,
                expected_sha256=self._digest,
                durations_s=durations_s,
                default_options=options,
                base=base,
            )
        return self._prepared[key](request)

    def assess_batch(
        self,
        path: Path | str,
        *,
        parameters: Path | str | FeatureTable,
        id_field: str,
        layer: str | None = None,
        methods: tuple[Method, ...] | None = None,
        seasons: tuple[Season, ...] | None = None,
        durations_s: tuple[int, ...] | None = None,
        area_evidence: str | None = None,
    ) -> BatchResult:
        """Return independent feature results in CSV order.

        The CSV feature_id values match text identifiers in id_field. Its
        optional GSDM inputs use metres for elevation, dimensionless fractions
        for terrain proportions and a dimensionless EAF. Missing features or
        invalid row inputs can produce individual error records. The vector
        source is verified again before the batch is returned.
        """
        if not id_field:
            raise ValueError("Feature batches require an ID field")
        table = parameters if isinstance(parameters, FeatureTable) else FeatureTable(parameters)
        vector = VectorCatchment(str(Path(path).expanduser().absolute()), layer, id_field)
        template = AssessmentRequest(vector, methods=methods, seasons=seasons, durations_s=durations_s)
        evidence = area_evidence
        options = None if evidence is None else CandidateOptions(FactorRoute.NATIVE, evidence)
        try:
            from pmp_toolkit.gis.bom_rules import prepare_australian_assessment
            from pmp_toolkit.gis.vector import VectorBatch
        except ImportError as error:
            raise PackError("Install pmp-toolkit[gis] to assess independent features") from error
        vector_batch = VectorBatch(vector)
        assess = prepare_australian_assessment(
            self._registries,
            self._qualification,
            expected_sha256=self._digest,
            durations_s=template.durations_s,
            default_options=options,
            vector_batch=vector_batch,
        )
        rows: list[FeatureResult] = []
        for number, fields in table.rows:
            identifier = fields["feature_id"]
            try:
                overrides = polygon_overrides(
                    area_evidence=evidence,
                    mean_elevation_m=_optional_number(fields, "mean_elevation_m"),
                    eaf=_optional_number(fields, "eaf"),
                    smooth_fraction=_optional_number(fields, "smooth_fraction"),
                    rough_fraction=_optional_number(fields, "rough_fraction"),
                    input_evidence=fields.get("input_evidence") or None,
                )
                request = replace(template, catchment=replace(vector, feature_ids=(identifier,)), overrides=overrides)
                run = assess(request)
                code = assessment_status(run, calculate=options is not None)
                rows.append(FeatureResult(number, identifier, code, run))
            except (ValueError, OSError, RecursionError) as error:
                code, status = error_status(error)
                rows.append(FeatureResult(number, identifier, code, None, error_record(status, error)))
        vector_batch.verify()
        return BatchResult(tuple(rows))
