"""Offline command-line entry point and project configuration replay."""

import json
import sys
from argparse import ArgumentParser, Namespace
from collections.abc import Sequence
from dataclasses import asdict, replace
from hashlib import sha256
from importlib.metadata import version
from io import StringIO
from math import isfinite
from pathlib import Path
from typing import cast

from pmp_toolkit.core.codec import request_from_json, request_to_json, result_from_json, result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    CalculationStatus,
    Diagnostic,
    Method,
    PackReference,
    Season,
    SeasonKind,
    Severity,
    VectorCatchment,
)
from pmp_toolkit.data.config import ProjectConfig, data_root, pack_reference, read_project_config
from pmp_toolkit.data.contract import (
    AmbiguousResource,
    IncompatibleResource,
    MissingResource,
    NotAdmitted,
    PackError,
    TrustedIndex,
    read_json,
    read_limited,
)
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.raster import RasterCoverageError
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.methods.gsam import AreaInterpolation
from pmp_toolkit.methods.gsdm.engine import FactorPolicy
from pmp_toolkit.rainfall.climate import (
    DepthStage,
    Evidence,
    Period,
    RateChoice,
    TemperatureChoice,
    Warming,
    calculate_assessment_scenario,
)
from pmp_toolkit.rainfall.envelope import TwelveHourPolicy
from pmp_toolkit.rainfall.scenario_data import PROJECTION_ID, RATE_ID, SSPS, load_projections, load_rates
from pmp_toolkit.workflow import (
    CandidateOptions,
    CandidateRun,
    DepthKind,
    FactorRoute,
    RuleAssessmentRun,
    StormRequest,
    assess_polygon,
    calculate_candidate,
    fit_candidate_envelope,
    generate_storm,
    polygon_overrides,
)

_MAX_INPUT = 4 * 1024**2


def _input_bytes(path: Path) -> bytes:
    try:
        return read_limited(path, _MAX_INPUT)
    except (OSError, PackError) as error:
        raise ValueError(f"Cannot read input document: {path}: {error}") from error


class _Arguments(Namespace):
    command: str | None
    data_command: str | None
    config: Path | None
    data_root: Path | None
    index: list[list[str]] | None
    allow_synthetic: bool
    archive: Path
    resource: str | None
    request: Path
    route: str
    qualification: Path | None
    qualification_sha256: str | None
    assessment_route: str | None
    assessment_area_evidence: str | None
    report_docx: Path | None
    result_json: Path | None
    run_json: Path | None
    polygon: Path
    layer: str | None
    id_field: str | None
    feature_ids: list[str] | None
    features_csv: Path | None
    summary_csv: Path | None
    selected_methods: list[str] | None
    selected_seasons: list[str] | None
    mean_elevation_m: float | None
    eaf: float | None
    smooth_fraction: float | None
    rough_fraction: float | None
    input_evidence: str | None
    area_evidence: str
    zone: str | None
    factor_policy: str
    gsam_eligibility_reference: str | None
    gsam_interpolation: str
    wa_transition: bool
    gsam_config: Path | None
    gsam_qualification: Path | None
    gsam_qualification_sha256: str | None
    gsdm_request: Path | None
    no_gsdm_reason: str | None
    case_reference: str
    eligibility_reference: str
    twelve_hour_policy: str
    twelve_hour_reference: str | None
    twelve_hour_depth_mm: float | None
    method: str
    season: str
    area_km2: float
    duration_s: int
    timestep_s: int
    gross_depth_mm: float
    pattern_id: str
    depth_kind: str
    depth_reference: str
    standard_area_km2: float | None
    case_id: str
    depth_stage: str
    baseline: list[int]
    historical_evidence: list[str]
    scenario_id: str
    rate_choice: str
    baseline_offset_c: float
    offset_evidence: list[str] | None
    warming_c: float | None
    warming_reference: list[int] | None
    warming_evidence: list[str] | None
    ssp: str | None
    horizon: list[int] | None
    temperature_choice: str | None
    selected_durations: list[int] | None
    development_only: bool
    approximation_evidence: list[str] | None


def _selection_options(parser: ArgumentParser, *, reading: bool = True) -> None:
    parser.add_argument("--config", type=Path, help="versioned local project JSON configuration")
    parser.add_argument("--data-root", type=Path, help="override the configured data root")
    parser.add_argument(
        "--index",
        nargs=2,
        action="append",
        metavar=("PATH", "SHA256"),
        help="local detached index and independently trusted digest; repeat for multiple profiles",
    )
    if reading:
        parser.add_argument("--allow-synthetic", action="store_true", help="enable fictional test profiles only")


def _selection(args: _Arguments) -> tuple[Path, tuple[TrustedIndex, ...]]:
    config = ProjectConfig() if args.config is None else read_project_config(args.config)
    indices = config.indices
    if args.index is not None:
        indices = tuple(TrustedIndex(Path(path).expanduser().absolute(), digest) for path, digest in args.index)
    return data_root(args.data_root, configured=config.root), indices


def _print_json(value: object) -> None:
    print(json.dumps(value, sort_keys=True, indent=2, allow_nan=False))


def _data_command(args: _Arguments) -> None:
    root, indices = _selection(args)
    if not indices:
        raise MissingResource("No explicitly selected or configured trusted index")
    if args.data_command in ("install", "update"):
        if len(indices) != 1:
            raise AmbiguousResource("Installation requires exactly one trusted index")
        trusted = indices[0]
        pack = pack_reference(trusted)
        installed = install_pack(trusted, args.archive.expanduser(), root)
        _print_json(
            {
                "status": "installed",
                "pack": asdict(pack),
                "trusted_index_sha256": trusted.sha256,
                "directory": str(installed),
            }
        )
        return

    # Every selected profile is verified by Registry; RegistrySet validates composition.
    registries = tuple(Registry(root, trusted, allow_synthetic=args.allow_synthetic) for trusted in indices)
    selection = RegistrySet(registries)
    resource_filter = args.resource if args.data_command == "sources" else None
    chosen = selection.resolve(resource_filter) if resource_filter is not None else None
    profiles: list[dict[str, object]] = []
    for registry in registries:
        if chosen is not None and chosen is not registry:
            continue
        resources: list[dict[str, object]] = []
        for identifier in registry.resource_ids():
            if resource_filter is not None and identifier != resource_filter:
                continue
            reference = registry.reference(identifier)
            item: dict[str, object] = {
                "reference": asdict(reference),
                "metadata": registry.metadata(identifier),
            }
            if args.data_command == "sources":
                item["sources"] = {source: registry.source(source) for source in reference.source_ids}
                item["notices"] = {notice: registry.notice(notice) for notice in reference.notice_paths}
            resources.append(item)
        profiles.append(
            {
                "pack": asdict(registry.pack),
                "distribution": registry.distribution,
                "trusted_index_sha256": registry.trusted_index_sha256,
                "resources": resources,
            }
        )
    _print_json({"status": "verified", "data_root": str(root), "profiles": profiles})


def _read_request(path: Path) -> AssessmentRequest:
    try:
        return request_from_json(_input_bytes(path.expanduser()).decode("utf-8"))
    except (UnicodeError, RecursionError) as error:
        raise ValueError("Invalid assessment request JSON") from error


def _inspect(args: _Arguments) -> None:
    request = _read_request(args.request)
    root, indices = _selection(args)
    packs: tuple[PackReference, ...] = ()
    if request.packs or indices:
        selection = ProjectConfig(root, indices).open_registries(
            requested=request.packs, allow_synthetic=args.allow_synthetic
        )
        packs = selection.packs
    # This is wire-contract validation, not geometry resolution or scientific applicability.
    mode = {
        "manual": "manual_input",
        "point_area": "screening",
        "vector": "polygon_input",
        "geometry": "polygon_input",
    }[request.catchment.kind]
    _print_json(
        {
            "status": "validated_request",
            "calculation": "not_run",
            "mode": mode,
            "request": read_json(request_to_json(request).encode("utf-8")),
            "data_root": str(root),
            "data_status": "verified" if packs else "not_selected",
            "packs": [asdict(pack) for pack in packs],
        }
    )


def _open_registries(args: _Arguments, requested: tuple[PackReference, ...] = ()) -> RegistrySet:
    root, indices = _selection(args)
    return ProjectConfig(root, indices).open_registries(requested=requested, allow_synthetic=args.allow_synthetic)


def _run_candidate(args: _Arguments, request: AssessmentRequest, base: Path) -> CandidateRun:
    registries = _open_registries(args, request.packs)
    return calculate_candidate(
        request,
        registries,
        CandidateOptions(
            FactorRoute(args.route),
            args.area_evidence,
            args.zone,
            FactorPolicy(args.factor_policy),
            gsam_eligibility_reference=args.gsam_eligibility_reference,
            gsam_interpolation=AreaInterpolation(args.gsam_interpolation),
        ),
        base=base,
    )


def _json_record(value: object) -> object:
    """Preserve nonfinite raster NoData sentinels as explicit strings, not invalid JSON."""
    if isinstance(value, dict):
        return {
            key: str(item) if key == "nodata" and isinstance(item, float) and not isfinite(item) else _json_record(item)
            for key, item in cast(dict[str, object], value).items()
        }
    if isinstance(value, (list, tuple)):
        return [_json_record(item) for item in cast(list[object] | tuple[object, ...], value)]
    return value


def _candidate_record(run: CandidateRun) -> dict[str, object]:
    return {
        "kind": "preliminary_candidate",
        "schema_version": 1,
        "run": _json_record(asdict(run)),
        "depths": [asdict(depth) for depth in run.depths],
    }


def _calculate(args: _Arguments) -> int:
    path = args.request.expanduser().absolute()
    run = _run_candidate(args, _read_request(path), path.parent)
    if args.report_docx is not None:
        from pmp_toolkit.reporting import candidate_report_data, render_docx

        if args.report_docx.suffix.lower() != ".docx":
            raise ValueError("Candidate report destination must have a .docx suffix")
        try:
            document = render_docx(candidate_report_data(run))
        except RuntimeError as error:
            raise ValueError(str(error)) from error
        with args.report_docx.expanduser().open("xb") as output:
            output.write(document)
    _print_json(_candidate_record(run))
    return 0 if run.calculation is CalculationStatus.COMPUTED else 8


def _qualification_bytes(args: _Arguments) -> bytes | None:
    if (args.qualification is None) != (args.qualification_sha256 is None):
        raise ValueError("Supply both the applicability qualification and its independently reviewed digest")
    return None if args.qualification is None else _input_bytes(args.qualification)


def _emit_assessment(
    run: RuleAssessmentRun,
    *,
    calculate: bool,
    report_docx: Path | None,
    result_json: Path | None,
    run_json: Path | None = None,
) -> int:
    record = {"kind": "australian_rule_assessment", "schema_version": 1, "run": _json_record(asdict(run))}
    if run_json is not None:
        run_json = run_json.expanduser()
        if run_json.suffix.lower() != ".json":
            raise ValueError("Full assessment destination must have a .json suffix")
        if result_json is not None and run_json.resolve() == result_json.expanduser().resolve():
            raise ValueError("Full assessment and scenario result require separate files")
        if run_json.exists():
            raise FileExistsError(run_json)
    if report_docx is not None:
        from pmp_toolkit.reporting import render_docx, rule_assessment_report_data

        if report_docx.suffix.lower() != ".docx":
            raise ValueError("Assessment report destination must have a .docx suffix")
        try:
            document = render_docx(rule_assessment_report_data(run))
        except RuntimeError as error:
            raise ValueError(str(error)) from error
        with report_docx.expanduser().open("xb") as output:
            output.write(document)
    if result_json is not None:
        if result_json.suffix.lower() != ".json":
            raise ValueError("Canonical assessment destination must have a .json suffix")
        with result_json.expanduser().open("x", encoding="utf-8") as output:
            output.write(result_to_json(run.result))
    if run_json is not None:
        with run_json.open("x", encoding="utf-8") as output:
            json.dump(record, output, sort_keys=True, indent=2, allow_nan=False)
    _print_json(record)
    return _assessment_status(run, calculate=calculate)


def _assessment_status(run: RuleAssessmentRun, *, calculate: bool) -> int:
    applicable = [case for case in run.result.cases if case.applicability is Applicability.APPLICABLE]
    complete = not calculate or all(case.calculation is CalculationStatus.COMPUTED for case in applicable)
    return 0 if applicable and complete else 8


def _wa_transition_requested(args: _Arguments) -> bool:
    if not args.wa_transition and (
        args.gsam_config is not None
        or args.gsam_qualification is not None
        or args.gsam_qualification_sha256 is not None
        or args.gsam_interpolation != AreaInterpolation.EXACT.value
    ):
        raise ValueError("Separate GSAM selection requires --wa-transition")
    return args.wa_transition


def _assess_wa_transition(
    args: _Arguments, request: AssessmentRequest, options: CandidateOptions | None, *, base: Path
) -> int:
    try:
        from pmp_toolkit.gis.bom_rules import assess_wa_transition
    except ImportError as error:
        raise PackError("Install pmp-toolkit[gis] to assess WA transition applicability") from error

    southeast: RegistrySet | None = None
    qualification: bytes | None = None
    gsam_input_error: str | None = None
    try:
        if args.gsam_config is not None:
            southeast = read_project_config(args.gsam_config).open_registries(allow_synthetic=args.allow_synthetic)
        if args.gsam_qualification is not None:
            qualification = _input_bytes(args.gsam_qualification)
    except (ValueError, OSError) as error:
        # Optional GSAM inputs must not discard an independent tropical result.
        # Explicit request pack pins are still checked by assess_wa_transition.
        gsam_input_error = str(error)
        qualification = None
    run = assess_wa_transition(
        request,
        _open_registries(args),
        southeast,
        qualification_bytes=_qualification_bytes(args),
        expected_sha256=args.qualification_sha256,
        gsam_qualification_bytes=qualification,
        gsam_expected_sha256=args.gsam_qualification_sha256,
        default_options=options,
        base=base,
    )
    if gsam_input_error is not None:
        diagnostic = Diagnostic("wa_gsam_input_unavailable", Severity.WARNING, gsam_input_error)
        cases = tuple(
            replace(case, diagnostics=(*case.diagnostics, diagnostic)) if case.method is Method.GSAM else case
            for case in run.result.cases
        )
        run = replace(run, result=replace(run.result, cases=cases))
    status = _emit_assessment(
        run,
        calculate=options is not None,
        report_docx=args.report_docx,
        run_json=args.run_json,
        result_json=args.result_json,
    )
    # A transition assessment can return a useful alternative while another
    # remains unqualified. Emit every result but signal the incomplete request.
    if any(case.applicability is not Applicability.APPLICABLE for case in run.result.cases) or any(
        decision.applicability is not Applicability.APPLICABLE for decision in run.decisions
    ):
        return 8
    return status


def _assess(args: _Arguments) -> int:
    try:
        from pmp_toolkit.gis.bom_rules import assess_australian
    except ImportError as error:
        raise PackError("Install pmp-toolkit[gis] to assess national applicability") from error

    path = args.request.expanduser().absolute()
    request = _read_request(path)
    route, evidence = args.assessment_route, args.assessment_area_evidence
    if (route is None) != (evidence is None):
        raise ValueError("Supply both a factor route and area evidence, or neither for eligibility only")
    options = CandidateOptions(FactorRoute(route), evidence) if route is not None and evidence is not None else None
    if _wa_transition_requested(args):
        if route is not None and evidence is not None:
            options = CandidateOptions(
                FactorRoute(route), evidence, gsam_interpolation=AreaInterpolation(args.gsam_interpolation)
            )
        return _assess_wa_transition(args, request, options, base=path.parent)
    qualification = _qualification_bytes(args)
    run = assess_australian(
        request,
        _open_registries(args, request.packs),
        qualification,
        expected_sha256=args.qualification_sha256,
        default_options=options,
        base=path.parent,
    )
    return _emit_assessment(
        run,
        calculate=options is not None,
        report_docx=args.report_docx,
        run_json=args.run_json,
        result_json=args.result_json,
    )


def _assess_features(args: _Arguments, path: Path) -> int:
    """Reuse a single national rule selection without merging independent polygons."""
    from pmp_toolkit.gis.batch import FeatureSummary, read_feature_batch

    if not args.id_field:
        raise ValueError("--features-csv requires --id-field")
    if (
        _wa_transition_requested(args)
        or args.report_docx is not None
        or args.result_json is not None
        or args.run_json is not None
    ):
        raise ValueError("WA transition and single-assessment output files cannot be used with --features-csv")
    if any(
        value is not None
        for value in (args.mean_elevation_m, args.eaf, args.smooth_fraction, args.rough_fraction, args.input_evidence)
    ):
        raise ValueError("Supply GSDM factors and input evidence per row in --features-csv")
    features = read_feature_batch(StringIO(_input_bytes(path.expanduser()).decode("utf-8-sig"), newline=""))
    vector = VectorCatchment(str(args.polygon.expanduser().absolute()), args.layer, args.id_field)
    template = AssessmentRequest(
        vector,
        methods=tuple(Method(value) for value in args.selected_methods or ()) or None,
        seasons=tuple(Season(SeasonKind(value)) for value in args.selected_seasons or ()) or None,
        durations_s=tuple(args.selected_durations or ()) or None,
    )
    evidence = args.assessment_area_evidence
    options = None if evidence is None else CandidateOptions(FactorRoute.NATIVE, evidence)
    try:
        from pmp_toolkit.gis.bom_rules import prepare_australian_assessment
    except ImportError as error:
        raise PackError("Install pmp-toolkit[gis] to assess independent features") from error
    assess = prepare_australian_assessment(
        _open_registries(args),
        _qualification_bytes(args),
        expected_sha256=args.qualification_sha256,
        durations_s=template.durations_s,
        default_options=options,
    )
    rows: list[dict[str, object]] = []
    failures = False
    buffer = StringIO(newline="")
    summary = FeatureSummary(buffer) if args.summary_csv is not None else None
    for number, fields in features:
        identifier = fields["feature_id"]
        row: dict[str, object] = {"line": number, "feature_id": identifier}
        try:
            if fields.get("mean_elevation_m") and fields.get("eaf"):
                raise ValueError("Supply mean_elevation_m or eaf, not both")
            overrides = polygon_overrides(
                area_evidence=evidence,
                mean_elevation_m=_optional_number(fields, "mean_elevation_m"),
                eaf=_optional_number(fields, "eaf"),
                smooth_fraction=_optional_number(fields, "smooth_fraction"),
                rough_fraction=_optional_number(fields, "rough_fraction"),
                input_evidence=fields.get("input_evidence") or None,
            )
            if fields.get("input_evidence") and not overrides:
                raise ValueError("Input evidence requires an explicit GSDM factor")
            request = replace(template, catchment=replace(vector, feature_ids=(identifier,)), overrides=overrides)
            run = assess(request)
            code = _assessment_status(run, calculate=options is not None)
            row["run"] = _json_record(asdict(run))
            if summary is not None:
                summary.assessment(number, identifier, code, run)
        except (ValueError, OSError, RecursionError) as error:
            code, status = _error_status(error)
            row.update(_error_record(status, error))
            if summary is not None:
                summary.error(number, identifier, code, status, str(error))
        row["exit_code"] = code
        failures |= code != 0
        rows.append(row)
    if args.summary_csv is not None:
        with args.summary_csv.expanduser().open("x", encoding="utf-8", newline="") as stream:
            stream.write(buffer.getvalue())
    _print_json({"kind": "australian_rule_assessment_batch", "schema_version": 1, "rows": rows})
    return 8 if failures else 0


def _optional_number(fields: dict[str, str], name: str) -> float | None:
    value = fields.get(name)
    if not value:
        return None
    try:
        return float(value)
    except ValueError as error:
        raise ValueError(f"Invalid numeric value for {name}") from error


def _assess_polygon(args: _Arguments) -> int:
    if args.features_csv is not None:
        return _assess_features(args, args.features_csv)
    if args.summary_csv is not None:
        raise ValueError("--summary-csv requires --features-csv")
    if _wa_transition_requested(args):
        if any(
            value is not None
            for value in (
                args.mean_elevation_m,
                args.eaf,
                args.smooth_fraction,
                args.rough_fraction,
                args.input_evidence,
            )
        ):
            raise ValueError("WA transition does not use GSDM terrain inputs")
        request = AssessmentRequest(
            VectorCatchment(
                str(args.polygon.expanduser().absolute()), args.layer, args.id_field, tuple(args.feature_ids or ())
            ),
            methods=tuple(Method(value) for value in args.selected_methods or ()) or None,
            seasons=tuple(Season(SeasonKind(value)) for value in args.selected_seasons or ()) or None,
            durations_s=tuple(args.selected_durations or ()) or None,
        )
        options = (
            None
            if args.assessment_area_evidence is None
            else CandidateOptions(
                FactorRoute.NATIVE,
                args.assessment_area_evidence,
                gsam_interpolation=AreaInterpolation(args.gsam_interpolation),
            )
        )
        return _assess_wa_transition(args, request, options, base=Path("."))
    qualification = _qualification_bytes(args)
    run = assess_polygon(
        args.polygon.expanduser().absolute(),
        _open_registries(args),
        area_evidence=args.assessment_area_evidence,
        layer=args.layer,
        id_field=args.id_field,
        feature_ids=tuple(args.feature_ids or ()),
        methods=tuple(Method(value) for value in args.selected_methods or ()) or None,
        seasons=tuple(Season(SeasonKind(value)) for value in args.selected_seasons or ()) or None,
        durations_s=tuple(args.selected_durations or ()) or None,
        mean_elevation_m=args.mean_elevation_m,
        eaf=args.eaf,
        smooth_fraction=args.smooth_fraction,
        rough_fraction=args.rough_fraction,
        input_evidence=args.input_evidence,
        qualification_bytes=qualification,
        expected_sha256=args.qualification_sha256,
    )
    return _emit_assessment(
        run,
        calculate=args.assessment_area_evidence is not None,
        report_docx=args.report_docx,
        run_json=args.run_json,
        result_json=args.result_json,
    )


def _batch(args: _Arguments) -> int:
    """One common-contract request per JSONL line; each line is independently replayed."""
    path = args.request.expanduser().absolute()
    lines = _input_bytes(path).splitlines()
    if not lines:
        raise ValueError("Batch requires at least one JSONL request")
    rows: list[dict[str, object]] = []
    failures = False
    for number, line in enumerate(lines, start=1):
        try:
            request = request_from_json(line.decode("utf-8"))
            run = _run_candidate(args, request, path.parent)
            rows.append({"line": number, "candidate": _candidate_record(run)})
            failures |= run.calculation is not CalculationStatus.COMPUTED
        except (ValueError, OSError, RecursionError) as error:
            code, status = _error_status(error)
            rows.append({"line": number, "exit_code": code, **_error_record(status, error)})
            failures = True
    _print_json({"kind": "preliminary_candidate_batch", "schema_version": 1, "rows": rows})
    return 8 if failures else 0


def _envelope(args: _Arguments) -> None:
    long_path = args.request.expanduser().absolute()
    request = _read_request(long_path)
    registries = _open_registries(args, request.packs)
    route = FactorRoute(args.route)
    long = calculate_candidate(
        request, registries, CandidateOptions(route, args.area_evidence, args.zone), base=long_path.parent
    )
    short = None
    if args.gsdm_request is not None:
        path = args.gsdm_request.expanduser().absolute()
        short = calculate_candidate(
            _read_request(path),
            registries,
            CandidateOptions(route, args.area_evidence, factor_policy=FactorPolicy(args.factor_policy)),
            base=path.parent,
        )
    elif args.factor_policy != FactorPolicy.FULL_PRECISION.value:
        raise ValueError("GSDM factor policy requires GSDM anchors")
    fitted = fit_candidate_envelope(
        long,
        short,
        case_reference=args.case_reference,
        eligibility_reference=args.eligibility_reference,
        no_gsdm_reason=args.no_gsdm_reason,
        twelve_hour_policy=TwelveHourPolicy(args.twelve_hour_policy),
        twelve_hour_reference=args.twelve_hour_reference,
        twelve_hour_depth_mm=args.twelve_hour_depth_mm,
    )
    _print_json({"kind": "duration_envelope_candidate", "schema_version": 1, "run": _json_record(asdict(fitted))})


def _storm(args: _Arguments) -> None:
    request = StormRequest(
        Method(args.method),
        SeasonKind(args.season),
        args.area_km2,
        args.duration_s,
        args.timestep_s,
        args.gross_depth_mm,
        args.pattern_id,
        DepthKind(args.depth_kind),
        args.depth_reference,
        args.eligibility_reference,
        args.zone,
        args.standard_area_km2,
    )
    run = generate_storm(request, _open_registries(args))
    _print_json({"kind": "gross_rainfall_candidate", "schema_version": 1, "run": _json_record(asdict(run))})


def _scenario_evidence(values: list[str], name: str) -> Evidence:
    if len(values) not in (2, 3):
        raise ValueError(f"{name} requires SOURCE EDITION and optional REVIEW")
    return Evidence(values[0], values[1], values[2] if len(values) == 3 else None)


def _scenario_warming(args: _Arguments, registries: RegistrySet) -> Warming:
    offset = None if args.offset_evidence is None else _scenario_evidence(args.offset_evidence, "Offset evidence")
    if args.warming_c is not None:
        if args.horizon is not None or args.temperature_choice is not None:
            raise ValueError("Projection horizon and temperature choice require SSP selection")
        if args.warming_reference is None or args.warming_evidence is None:
            raise ValueError("Manual warming requires reference period and evidence")
        return Warming(
            args.scenario_id,
            args.warming_c,
            Period(*args.warming_reference),
            args.baseline_offset_c,
            _scenario_evidence(args.warming_evidence, "Warming evidence"),
            offset,
        )
    if args.ssp is None or args.horizon is None or args.temperature_choice is None:
        raise ValueError("Projection requires explicit SSP, horizon and temperature choice")
    if args.warming_reference is not None or args.warming_evidence is not None:
        raise ValueError("Manual warming reference and evidence cannot override the projection resource")
    projections = load_projections(registries.resolve(PROJECTION_ID))
    return projections.warming(
        args.scenario_id,
        args.ssp,
        Period(*args.horizon),
        TemperatureChoice(args.temperature_choice),
        baseline_offset_c=args.baseline_offset_c,
        offset_evidence=offset,
    )


def _scenario(args: _Arguments) -> None:
    document = _input_bytes(args.request.expanduser())
    try:
        assessment = result_from_json(document.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        raise ValueError(f"Invalid historical assessment document: {error}") from error
    # Historical resource identities are retained from the validated document.
    # Climate profiles are independently selected; do not silently replace historical pins.
    registries = _open_registries(args)
    warming = _scenario_warming(args, registries)
    rates = load_rates(registries.resolve(RATE_ID))
    approximation = (
        None
        if args.approximation_evidence is None
        else _scenario_evidence(args.approximation_evidence, "Approximation evidence")
    )
    scenario = calculate_assessment_scenario(
        assessment,
        args.case_id,
        DepthStage(args.depth_stage),
        Period(*args.baseline),
        _scenario_evidence(args.historical_evidence, "Historical evidence"),
        warming,
        rates,
        RateChoice(args.rate_choice),
        durations_s=None if args.selected_durations is None else tuple(args.selected_durations),
        development_only=args.development_only,
        approximation_evidence=approximation,
    )
    _print_json(
        {
            "kind": "assessment_scenario",
            "schema_version": 1,
            "toolkit_version": version("pmp-toolkit"),
            "historical_document_sha256": sha256(document).hexdigest(),
            "climate_packs": [asdict(pack) for pack in registries.packs],
            "run": _json_record(asdict(scenario)),
        }
    )


def _scenario_options(parser: ArgumentParser) -> None:
    _selection_options(parser)
    parser.add_argument("request", type=Path, help="canonical assessment_result JSON, not a preliminary receipt")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--depth-stage", choices=[stage.value for stage in DepthStage], required=True)
    parser.add_argument("--baseline", nargs=2, type=int, required=True, metavar=("START", "END"))
    parser.add_argument("--historical-evidence", nargs="+", required=True, metavar="SOURCE_EDITION_REVIEW")
    parser.add_argument("--scenario-id", required=True)
    parser.add_argument("--rate-choice", choices=[choice.value for choice in RateChoice], required=True)
    parser.add_argument("--baseline-offset-c", type=float, required=True)
    parser.add_argument("--offset-evidence", nargs="+", metavar="SOURCE_EDITION_REVIEW")
    warming = parser.add_mutually_exclusive_group(required=True)
    warming.add_argument("--warming-c", type=float)
    warming.add_argument("--ssp", choices=SSPS)
    parser.add_argument("--warming-reference", nargs=2, type=int, metavar=("START", "END"))
    parser.add_argument("--warming-evidence", nargs="+", metavar="SOURCE_EDITION_REVIEW")
    parser.add_argument("--horizon", nargs=2, type=int, metavar=("START", "END"))
    parser.add_argument("--temperature-choice", choices=[choice.value for choice in TemperatureChoice])
    parser.add_argument("--duration-s", dest="selected_durations", type=int, action="append")
    parser.add_argument("--development-only", action="store_true")
    parser.add_argument("--approximation-evidence", nargs="+", metavar="SOURCE_EDITION_REVIEW")


def _candidate_options(parser: ArgumentParser) -> None:
    _selection_options(parser)
    parser.add_argument("--route", choices=[route.value for route in FactorRoute], required=True)
    parser.add_argument("--area-evidence", required=True, help="explicit evidence locator for the catchment area")
    parser.add_argument("--zone", help="explicit GTSMR or GSAM zone: coastal, inland or swwa")
    _gsam_options(parser)
    parser.add_argument(
        "--factor-policy",
        choices=[policy.value for policy in FactorPolicy],
        default=FactorPolicy.FULL_PRECISION.value,
    )


def _gsam_options(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--gsam-eligibility-reference",
        help="explicit duration-specific GSAM eligibility evidence; not an automatic qualification",
    )
    parser.add_argument(
        "--gsam-interpolation",
        choices=[policy.value for policy in AreaInterpolation],
        default=AreaInterpolation.EXACT.value,
    )


def _rule_options(parser: ArgumentParser) -> None:
    _selection_options(parser)
    parser.add_argument("--qualification", type=Path, help="explicitly reviewed vector-rule mapping")
    parser.add_argument("--qualification-sha256", help="independently reviewed qualification digest")
    parser.add_argument("--report-docx", type=Path, help="optional new editable assessment report")
    parser.add_argument(
        "--run-json",
        type=Path,
        help="save full assessment evidence including resolved catchment, decisions and candidate traces",
    )
    parser.add_argument("--result-json", type=Path, help="optional new canonical result for scenario replay")


def _wa_transition_options(parser: ArgumentParser) -> None:
    parser.add_argument("--wa-transition", action="store_true", help="assess only the WA transition alternatives")
    parser.add_argument("--gsam-config", type=Path, help="separately pinned GSAM project configuration")
    parser.add_argument("--gsam-qualification", type=Path, help="independently reviewed WA GSAM vector-bound sidecar")
    parser.add_argument("--gsam-qualification-sha256", help="independently reviewed WA GSAM sidecar digest")
    parser.add_argument(
        "--gsam-interpolation",
        choices=[policy.value for policy in AreaInterpolation],
        default=AreaInterpolation.EXACT.value,
    )


def _parser() -> ArgumentParser:
    parser = ArgumentParser(
        prog="pmp-toolkit",
        description="Australian PMP Toolkit. Preliminary rainfall estimates require engineering review.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('pmp-toolkit')}")
    commands = parser.add_subparsers(dest="command")
    data = commands.add_parser("data", help="manage explicitly pinned local prepared packs")
    data_commands = data.add_subparsers(dest="data_command", required=True)
    for name in ("install", "update"):
        command = data_commands.add_parser(name, help="install an exact local pack without changing project pins")
        command.add_argument("archive", type=Path, help="prepared profile ZIP")
        _selection_options(command, reading=False)
    for name in ("status", "verify", "sources"):
        command = data_commands.add_parser(name, help="verify selected installed profiles")
        _selection_options(command)
        if name == "sources":
            command.add_argument("--resource", help="select an unambiguous resource ID")
    inspect = commands.add_parser("inspect", help="validate an assessment request; no calculation")
    inspect.add_argument("request", type=Path, help="common-contract assessment request JSON")
    _selection_options(inspect)
    calculate = commands.add_parser("calculate", help="replay a preliminary candidate; eligibility is not assessed")
    calculate.add_argument("request", type=Path)
    _candidate_options(calculate)
    calculate.add_argument("--report-docx", type=Path, help="optional new editable preliminary candidate report")
    assess = commands.add_parser("assess", help="evaluate all source-qualified Australian PMP cases")
    assess.add_argument("request", type=Path)
    _rule_options(assess)
    _wa_transition_options(assess)
    assess.add_argument(
        "--route", dest="assessment_route", choices=[FactorRoute.MANUAL.value, FactorRoute.NATIVE.value]
    )
    assess.add_argument("--area-evidence", dest="assessment_area_evidence")
    polygon = commands.add_parser("assess-polygon", help="assess a polygon file without a request JSON")
    polygon.add_argument("polygon", type=Path, help="GeoPackage, Shapefile or GeoJSON catchment")
    _rule_options(polygon)
    _wa_transition_options(polygon)
    mode = polygon.add_mutually_exclusive_group(required=True)
    mode.add_argument("--area-evidence", dest="assessment_area_evidence", help="calculate with native polygon factors")
    mode.add_argument("--eligibility-only", action="store_true", help="assess applicability without calculating depths")
    polygon.add_argument("--summary-csv", type=Path, help="write a new CSV of independent feature decisions and depths")
    polygon.add_argument("--layer")
    polygon.add_argument("--id-field")
    selection = polygon.add_mutually_exclusive_group()
    selection.add_argument("--feature-id", dest="feature_ids", action="append", help="repeat to select a union")
    selection.add_argument(
        "--features-csv", type=Path, help="assess one independent feature per CSV row using --id-field"
    )
    polygon.add_argument(
        "--method", dest="selected_methods", action="append", choices=[method.value for method in Method]
    )
    polygon.add_argument("--season", dest="selected_seasons", action="append", choices=["annual", "summer", "winter"])
    polygon.add_argument("--duration-s", dest="selected_durations", action="append", type=int)
    elevation = polygon.add_mutually_exclusive_group()
    elevation.add_argument("--mean-elevation-m", type=float)
    elevation.add_argument("--eaf", type=float)
    polygon.add_argument("--smooth-fraction", type=float)
    polygon.add_argument("--rough-fraction", type=float)
    polygon.add_argument("--input-evidence", help="evidence locator for explicitly supplied GSDM factors")
    batch = commands.add_parser("batch", help="replay independent preliminary requests from JSONL")
    batch.add_argument("request", type=Path)
    _candidate_options(batch)
    envelope = commands.add_parser("envelope", help="fit a provisional duration envelope from explicit requests")
    envelope.add_argument("request", type=Path, help="GTSMR preliminary request")
    _candidate_options(envelope)
    short = envelope.add_mutually_exclusive_group(required=True)
    short.add_argument("--gsdm-request", type=Path, help="matching GSDM preliminary request")
    short.add_argument("--no-gsdm-reason", help="explicit reason for omitting GSDM anchors")
    envelope.add_argument("--case-reference", required=True)
    envelope.add_argument("--eligibility-reference", required=True)
    envelope.add_argument(
        "--twelve-hour-policy",
        choices=[policy.value for policy in TwelveHourPolicy],
        default=TwelveHourPolicy.OMIT.value,
    )
    envelope.add_argument("--twelve-hour-reference")
    envelope.add_argument("--twelve-hour-depth-mm", type=float)
    storm = commands.add_parser("storm", help="distribute selected gross depth using a pinned pattern")
    _selection_options(storm)
    storm.add_argument("--method", choices=[Method.GSDM.value, Method.GTSMR.value, Method.GSAM.value], required=True)
    storm.add_argument("--zone", help="explicit GTSMR or GSAM zone")
    storm.add_argument("--season", choices=["annual", "summer", "winter"], required=True)
    storm.add_argument("--area-km2", type=float, required=True)
    storm.add_argument("--duration-s", type=int, required=True)
    storm.add_argument("--timestep-s", type=int, required=True)
    storm.add_argument("--gross-depth-mm", type=float, required=True)
    storm.add_argument("--pattern-id", required=True)
    storm.add_argument("--standard-area-km2", type=float)
    storm.add_argument("--depth-kind", choices=[kind.value for kind in DepthKind], required=True)
    storm.add_argument("--depth-reference", required=True)
    storm.add_argument("--eligibility-reference", required=True)
    scenario = commands.add_parser("scenario", help="replay climate adjustment from a historical assessment")
    _scenario_options(scenario)
    return parser


def _error_status(error: Exception) -> tuple[int, str]:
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


def _error_record(status: str, error: Exception) -> dict[str, object]:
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


def _error(code: int, status: str, error: Exception) -> int:
    print(json.dumps(_error_record(status, error), sort_keys=True), file=sys.stderr)
    return code


def main(argv: Sequence[str] | None = None) -> int:
    """Run an offline CLI operation and return its stable exit code."""
    parser = _parser()
    args = _Arguments()
    parser.parse_args(argv, namespace=args)
    try:
        if args.command == "data":
            _data_command(args)
        elif args.command == "inspect":
            _inspect(args)
        elif args.command == "calculate":
            return _calculate(args)
        elif args.command == "assess":
            return _assess(args)
        elif args.command == "assess-polygon":
            return _assess_polygon(args)
        elif args.command == "batch":
            return _batch(args)
        elif args.command == "envelope":
            _envelope(args)
        elif args.command == "storm":
            _storm(args)
        elif args.command == "scenario":
            _scenario(args)
        else:
            parser.print_help()
    except (ValueError, OSError, RecursionError) as error:
        code, status = _error_status(error)
        return _error(code, status, error)
    return 0
