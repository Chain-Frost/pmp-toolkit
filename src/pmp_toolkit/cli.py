"""Offline command-line entry point and project configuration replay."""

import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, replace
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path

from pmp_toolkit._arguments import Arguments, create_parser
from pmp_toolkit._publication import staged_output
from pmp_toolkit.climate_comparison_reporting import comparison_record, render_comparison_docx
from pmp_toolkit.core.codec import request_from_json, request_to_json, result_from_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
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
    MissingResource,
    PackError,
    TrustedIndex,
    read_json,
    read_limited,
)
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.methods.gsam import AreaInterpolation
from pmp_toolkit.methods.gsdm.engine import FactorPolicy
from pmp_toolkit.rainfall.assessment import assessed_storm_request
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
from pmp_toolkit.rainfall.scenario_comparison import ScenarioInput, compare_assessment_scenarios
from pmp_toolkit.rainfall.scenario_data import PROJECTION_ID, RATE_ID, load_projections, load_rates
from pmp_toolkit.reporting import report_json_record as _json_record
from pmp_toolkit.reporting import write_assessment
from pmp_toolkit.session import AssessmentSession, FeatureTable, assessment_status, error_record, error_status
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
)

_MAX_INPUT = 4 * 1024**2


def _input_bytes(path: Path) -> bytes:
    try:
        return read_limited(path, _MAX_INPUT)
    except (OSError, PackError) as error:
        raise ValueError(f"Cannot read input document: {path}: {error}") from error


def _selection(args: Arguments) -> tuple[Path, tuple[TrustedIndex, ...]]:
    config = ProjectConfig() if args.config is None else read_project_config(args.config)
    indices = config.indices
    if args.index is not None:
        indices = tuple(TrustedIndex(Path(path).expanduser().absolute(), digest) for path, digest in args.index)
    return data_root(args.data_root, configured=config.root), indices


def _print_json(value: object) -> None:
    print(json.dumps(value, sort_keys=True, indent=2, allow_nan=False))


def _data_command(args: Arguments) -> None:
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
        identifiers = registry.resource_ids() if resource_filter is None else (resource_filter,)
        records = registry.source_records(identifiers) if args.data_command == "sources" else None
        for identifier in identifiers:
            reference = registry.reference(identifier)
            item: dict[str, object] = {
                "reference": asdict(reference),
                "metadata": registry.metadata(identifier),
            }
            if records is not None:
                sources, notices = records
                item["sources"] = {source: sources[source] for source in reference.source_ids}
                item["notices"] = {notice: notices[notice] for notice in reference.notice_paths}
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


def _inspect(args: Arguments) -> None:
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


def _open_registries(args: Arguments, requested: tuple[PackReference, ...] = ()) -> RegistrySet:
    root, indices = _selection(args)
    return ProjectConfig(root, indices).open_registries(requested=requested, allow_synthetic=args.allow_synthetic)


def _run_candidate(args: Arguments, request: AssessmentRequest, base: Path) -> CandidateRun:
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


def _candidate_record(run: CandidateRun) -> dict[str, object]:
    return {
        "kind": "preliminary_candidate",
        "schema_version": 1,
        "run": _json_record(asdict(run)),
        "depths": [asdict(depth) for depth in run.depths],
    }


def _calculate(args: Arguments) -> int:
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
        with staged_output(args.report_docx.expanduser()) as output:
            output.write_bytes(document)
    _print_json(_candidate_record(run))
    return 0 if run.calculation is CalculationStatus.COMPUTED else 8


def _qualification_bytes(args: Arguments) -> bytes | None:
    if (args.qualification is None) != (args.qualification_sha256 is None):
        raise ValueError("Supply both the applicability qualification and its independently reviewed digest")
    return None if args.qualification is None else _input_bytes(args.qualification)


def _emit_assessment(run: RuleAssessmentRun, args: Arguments, *, calculate: bool) -> int:
    _print_json(
        write_assessment(
            run,
            report_docx=args.report_docx,
            result_json=args.result_json,
            run_json=args.run_json,
            full_worksheet=args.full_worksheet,
        )
    )
    return assessment_status(run, calculate=calculate)


def _wa_transition_requested(args: Arguments) -> bool:
    if not args.wa_transition and (
        args.gsam_config is not None
        or args.gsam_qualification is not None
        or args.gsam_qualification_sha256 is not None
        or args.gsam_interpolation != AreaInterpolation.EXACT.value
    ):
        raise ValueError("Separate GSAM selection requires --wa-transition")
    return args.wa_transition


def _assess_wa_transition(
    args: Arguments, request: AssessmentRequest, options: CandidateOptions | None, *, base: Path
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
    status = _emit_assessment(run, args, calculate=options is not None)
    # A transition assessment can return a useful alternative while another
    # remains unqualified. Emit every result but signal the incomplete request.
    if any(case.applicability is not Applicability.APPLICABLE for case in run.result.cases) or any(
        decision.applicability is not Applicability.APPLICABLE for decision in run.decisions
    ):
        return 8
    return status


def _assess(args: Arguments) -> int:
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
    return _emit_assessment(run, args, calculate=options is not None)


def _assess_features(args: Arguments, path: Path) -> int:
    """Reuse a single national rule selection without merging independent polygons."""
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
    table = FeatureTable(path)
    session = AssessmentSession(
        _open_registries(args),
        qualification_bytes=_qualification_bytes(args),
        expected_sha256=args.qualification_sha256,
    )
    methods, seasons, durations = _dimensions(args)
    batch = session.assess_batch(
        args.polygon,
        parameters=table,
        id_field=args.id_field,
        layer=args.layer,
        methods=methods,
        seasons=seasons,
        durations_s=durations,
        area_evidence=args.assessment_area_evidence,
    )
    if args.summary_csv is not None:
        batch.write_summary(args.summary_csv)
    _print_json(batch.record())
    return batch.exit_code


def _dimensions(
    args: Arguments,
) -> tuple[tuple[Method, ...] | None, tuple[Season, ...] | None, tuple[int, ...] | None]:
    return (
        tuple(Method(value) for value in args.selected_methods or ()) or None,
        tuple(Season(SeasonKind(value)) for value in args.selected_seasons or ()) or None,
        tuple(args.selected_durations or ()) or None,
    )


def _assess_polygon(args: Arguments) -> int:
    if args.features_csv is not None:
        return _assess_features(args, args.features_csv)
    if args.summary_csv is not None:
        raise ValueError("--summary-csv requires --features-csv")
    methods, seasons, durations = _dimensions(args)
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
            methods=methods,
            seasons=seasons,
            durations_s=durations,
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
        methods=methods,
        seasons=seasons,
        durations_s=durations,
        mean_elevation_m=args.mean_elevation_m,
        eaf=args.eaf,
        smooth_fraction=args.smooth_fraction,
        rough_fraction=args.rough_fraction,
        input_evidence=args.input_evidence,
        qualification_bytes=qualification,
        expected_sha256=args.qualification_sha256,
    )
    return _emit_assessment(run, args, calculate=args.assessment_area_evidence is not None)


def _batch(args: Arguments) -> int:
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
            code, status = error_status(error)
            rows.append({"line": number, "exit_code": code, **error_record(status, error)})
            failures = True
    _print_json({"kind": "preliminary_candidate_batch", "schema_version": 1, "rows": rows})
    return 8 if failures else 0


def _envelope(args: Arguments) -> None:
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


def _storm(args: Arguments) -> None:
    registries = _open_registries(args)
    if args.command == "storm-from-assessment":
        request = assessed_storm_request(
            _input_bytes(args.request.expanduser()),
            registries,
            case_id=args.case_id,
            duration_s=args.duration_s,
            depth_stage=DepthStage(args.depth_stage),
            pattern_id=args.pattern_id,
            pattern_season=SeasonKind(args.season),
            timestep_s=args.timestep_s,
            eligibility_reference=args.eligibility_reference,
            standard_area_km2=args.standard_area_km2,
        )
    else:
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
    run = generate_storm(request, registries)
    _print_json({"kind": "gross_rainfall_candidate", "schema_version": 1, "run": _json_record(asdict(run))})


def _scenario_evidence(values: list[str], name: str) -> Evidence:
    if len(values) not in (2, 3):
        raise ValueError(f"{name} requires SOURCE EDITION and optional REVIEW")
    return Evidence(values[0], values[1], values[2] if len(values) == 3 else None)


def _scenario_warming(args: Arguments, registries: RegistrySet) -> Warming:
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


def _historical_assessment(path: Path) -> tuple[bytes, AssessmentResult]:
    document = _input_bytes(path.expanduser())
    try:
        return document, result_from_json(document.decode("utf-8"))
    except (ValueError, RecursionError) as error:
        raise ValueError(f"Invalid historical assessment document: {error}") from error


def _scenario_approximation(args: Arguments) -> Evidence | None:
    if args.approximation_evidence is None:
        return None
    return _scenario_evidence(args.approximation_evidence, "Approximation evidence")


def _scenario(args: Arguments) -> None:
    document, assessment = _historical_assessment(args.request)
    # Historical resource identities are retained from the validated document.
    # Climate profiles are independently selected; do not silently replace historical pins.
    registries = _open_registries(args)
    warming = _scenario_warming(args, registries)
    rates = load_rates(registries.resolve(RATE_ID))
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
        approximation_evidence=_scenario_approximation(args),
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


def _scenario_compare(args: Arguments) -> int:
    document, assessment = _historical_assessment(args.request)
    selections = tuple(
        ScenarioInput(scenario_id, ssp, start, end, temperature, rate)
        for scenario_id, ssp, start, end, temperature, rate in args.scenario_choices
    )
    registries = _open_registries(args)
    offset = None if args.offset_evidence is None else _scenario_evidence(args.offset_evidence, "Offset evidence")
    comparison = compare_assessment_scenarios(
        assessment,
        args.case_id,
        DepthStage(args.depth_stage),
        Period(*args.baseline),
        _scenario_evidence(args.historical_evidence, "Historical evidence"),
        load_projections(registries.resolve(PROJECTION_ID)),
        load_rates(registries.resolve(RATE_ID)),
        selections,
        baseline_offset_c=args.baseline_offset_c,
        offset_evidence=offset,
        durations_s=None if args.selected_durations is None else tuple(args.selected_durations),
        development_only=args.development_only,
        approximation_evidence=_scenario_approximation(args),
    )
    if args.report_docx is not None:
        destination = args.report_docx.expanduser()
        if destination.suffix.lower() != ".docx":
            raise ValueError("Comparison report destination must have a .docx suffix")
        with staged_output(destination) as staged:
            try:
                staged.write_bytes(render_comparison_docx(comparison))
            except RuntimeError as error:
                raise ValueError(str(error)) from error
    _print_json(
        {
            "kind": "assessment_scenario_comparison",
            "schema_version": 1,
            "toolkit_version": version("pmp-toolkit"),
            "historical_document_sha256": sha256(document).hexdigest(),
            "climate_packs": [asdict(pack) for pack in registries.packs],
            "run": _json_record(comparison_record(comparison)),
        }
    )
    return 8 if any(row.refusal is not None for row in comparison.rows) else 0


def _error(code: int, status: str, error: Exception) -> int:
    print(json.dumps(error_record(status, error), sort_keys=True), file=sys.stderr)
    return code


def main(argv: Sequence[str] | None = None) -> int:
    """Run an offline CLI operation and return its stable exit code."""
    parser = create_parser()
    args = Arguments()
    parser.parse_args(argv, namespace=args)
    try:
        if args.command in ("assess", "assess-polygon") and args.full_worksheet and args.report_docx is None:
            raise ValueError("--full-worksheet requires --report-docx")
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
        elif args.command in ("storm", "storm-from-assessment"):
            _storm(args)
        elif args.command == "scenario":
            _scenario(args)
        elif args.command == "scenario-compare":
            return _scenario_compare(args)
        else:
            parser.print_help()
    except (ValueError, OSError, RecursionError) as error:
        code, status = error_status(error)
        return _error(code, status, error)
    return 0
