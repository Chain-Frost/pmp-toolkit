"""Define CLI arguments and the parsed namespace independently of command execution."""

from argparse import ArgumentParser, Namespace
from importlib.metadata import version
from pathlib import Path

from pmp_toolkit.core.models import (
    Method,
)
from pmp_toolkit.methods.gsam import AreaInterpolation
from pmp_toolkit.methods.gsdm.engine import FactorPolicy
from pmp_toolkit.rainfall.climate import (
    DepthStage,
    RateChoice,
    TemperatureChoice,
)
from pmp_toolkit.rainfall.envelope import TwelveHourPolicy
from pmp_toolkit.rainfall.scenario_data import SSPS
from pmp_toolkit.workflow import (
    DepthKind,
    FactorRoute,
)


class Arguments(Namespace):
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
    full_worksheet: bool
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
    scenario_choices: list[list[str]]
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


def _historical_scenario_options(parser: ArgumentParser) -> None:
    _selection_options(parser)
    parser.add_argument("request", type=Path, help="canonical assessment_result JSON, not a preliminary receipt")
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--depth-stage", choices=[stage.value for stage in DepthStage], required=True)
    parser.add_argument("--baseline", nargs=2, type=int, required=True, metavar=("START", "END"))
    parser.add_argument("--historical-evidence", nargs="+", required=True, metavar="SOURCE_EDITION_REVIEW")
    parser.add_argument("--baseline-offset-c", type=float, required=True)
    parser.add_argument("--offset-evidence", nargs="+", metavar="SOURCE_EDITION_REVIEW")
    parser.add_argument("--duration-s", dest="selected_durations", type=int, action="append")
    parser.add_argument("--development-only", action="store_true")
    parser.add_argument("--approximation-evidence", nargs="+", metavar="SOURCE_EDITION_REVIEW")


def _scenario_options(parser: ArgumentParser) -> None:
    _historical_scenario_options(parser)
    parser.add_argument("--scenario-id", required=True)
    parser.add_argument("--rate-choice", choices=[choice.value for choice in RateChoice], required=True)
    warming = parser.add_mutually_exclusive_group(required=True)
    warming.add_argument("--warming-c", type=float)
    warming.add_argument("--ssp", choices=SSPS)
    parser.add_argument("--warming-reference", nargs=2, type=int, metavar=("START", "END"))
    parser.add_argument("--warming-evidence", nargs="+", metavar="SOURCE_EDITION_REVIEW")
    parser.add_argument("--horizon", nargs=2, type=int, metavar=("START", "END"))
    parser.add_argument("--temperature-choice", choices=[choice.value for choice in TemperatureChoice])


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
    parser.add_argument("--full-worksheet", action="store_true", help="expand all evidence fields in --report-docx")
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


def create_parser() -> ArgumentParser:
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
    assessed = commands.add_parser("storm-from-assessment", help="use one depth from a polygon assessment audit")
    _selection_options(assessed)
    assessed.add_argument("request", type=Path, help="trusted audit saved by assess-polygon --run-json")
    assessed.add_argument("--case-id", required=True)
    assessed.add_argument("--depth-stage", choices=[stage.value for stage in DepthStage], required=True)
    assessed.add_argument("--duration-s", type=int, required=True)
    assessed.add_argument("--timestep-s", type=int, required=True)
    assessed.add_argument("--pattern-id", required=True)
    assessed.add_argument("--pattern-season", dest="season", choices=["annual", "summer", "winter"], required=True)
    assessed.add_argument("--standard-area-km2", type=float)
    assessed.add_argument("--eligibility-reference", required=True)
    scenario = commands.add_parser("scenario", help="replay climate adjustment from a historical assessment")
    _scenario_options(scenario)
    comparison = commands.add_parser(
        "scenario-compare", help="compare explicit climate scenarios for one historical case"
    )
    _historical_scenario_options(comparison)
    comparison.add_argument(
        "--scenario",
        dest="scenario_choices",
        nargs=6,
        action="append",
        required=True,
        metavar=("ID", "SSP", "START", "END", "TEMPERATURE", "RATE"),
        help="repeat for each exact projection and rainfall-rate choice",
    )
    comparison.add_argument("--report-docx", type=Path, help="optional editable comparison report")
    return parser
