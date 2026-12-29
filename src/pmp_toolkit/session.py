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
    """Return zero for complete applicable cases or eight for an incomplete assessment."""
    applicable = [case for case in run.result.cases if case.applicability is Applicability.APPLICABLE]
    complete = not calculate or all(case.calculation is CalculationStatus.COMPUTED for case in applicable)
    return 0 if applicable and complete else 8


def error_status(error: Exception) -> tuple[int, str]:
    """Map an exception to its CLI exit code and batch status."""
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
    """Capture the error message and any available raster coverage evidence."""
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
        """Return the serialisable record for this feature."""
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
        """CSV row numbers paired with parsed parameter fields."""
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
        """Open a pinned version-1 JSON project using its local installed profiles.

        Parameters
        ----------
        config : Path or str
            Path to the project JSON identifying the installed data.
        allow_synthetic : bool, optional
            Permit synthetic profiles for testing. Defaults to False.

        Returns
        -------
        AssessmentSession
            Offline session that reuses prepared rules across assessments.
        """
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
        """Assess one catchment using the prepared national rules.

        Parameters
        ----------
        path : Path or str
            Catchment vector dataset. Selected features form one union.
        layer : str, optional
            Layer in a multi-layer dataset.
        id_field : str, optional
            Attribute used to match feature identifiers.
        feature_ids : tuple of str, optional
            Identifiers to select from the layer.
        methods : tuple of Method, optional
            Restrict the assessment to these methods. The default considers all methods.
        seasons : tuple of Season, optional
            Restrict the assessment to these seasonal cases. Defaults to annual and winter.
        durations_s : tuple of int, optional
            Storm durations in seconds. Omit to use the qualified durations.
        area_evidence : str, optional
            Evidence for the catchment area. Omit for eligibility checks only.
        mean_elevation_m : float, optional
            Mean catchment elevation in metres for GSDM.
        eaf : float, optional
            Dimensionless elevation adjustment factor in place of mean elevation.
        smooth_fraction, rough_fraction : float, optional
            GSDM terrain area fractions expressed on a zero-to-one scale.
        input_evidence : str, optional
            Evidence required for explicitly supplied GSDM inputs.
        base : Path, optional
            Base directory for relative catchment paths.

        Returns
        -------
        RuleAssessmentRun
            Rule decisions, numerical traces and cases, including blocked cases.
            Computed rainfall depths in millimetres require engineering review.

        Raises
        ------
        ValueError
            If both elevation and EAF are given or a manual factor lacks evidence.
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
        """Assess independent catchments in parameter table order.

        Parameters
        ----------
        path : Path or str
            Vector dataset containing the catchments.
        parameters : Path, str or FeatureTable
            CSV path or parsed rows with feature IDs and optional GSDM evidence.
            Supply elevations in metres and terrain fractions and EAF as dimensionless values.
        id_field : str
            Vector attribute matching text identifiers in the CSV feature_id column.
        layer : str, optional
            Vector layer to read.
        methods : tuple of Method, optional
            Methods to consider for each row.
        seasons : tuple of Season, optional
            Seasonal cases to consider.
        durations_s : tuple of int, optional
            Storm durations in seconds.
        area_evidence : str, optional
            Evidence for area calculations. Omit for eligibility checks only.

        Returns
        -------
        BatchResult
            Ordered assessments and row errors after rechecking the vector source.
            Bad factors and missing identifiers are reported against their rows.

        Raises
        ------
        ValueError
            If the vector ID field is empty.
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
