"""Generate synthetic DOCX specimens for manual Word inspection, without an office runtime."""

import argparse
import io
import json
import platform
from dataclasses import asdict, replace
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING

from pmp_toolkit.climate_reporting import monthly_report_data, scenario_report_data, scenario_temporal_report_data
from pmp_toolkit.core.codec import result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    DepthEstimate,
    Diagnostic,
    ManualCatchment,
    Method,
    MethodCaseResult,
    RawDepth,
    ReviewStatus,
    Season,
    SeasonKind,
    Severity,
)
from pmp_toolkit.methods.gsdm.engine import Elevation, GsdmDepth, GsdmInput, Moisture, calculate_manual
from pmp_toolkit.model_reporting import model_export_report_data
from pmp_toolkit.plotting import depth_duration_figure
from pmp_toolkit.rainfall.climate import (
    RATE_NODES_S,
    DepthStage,
    Evidence,
    Period,
    ProjectionRow,
    ProjectionTable,
    RateChoice,
    RateRow,
    RateTable,
    ScenarioRainfallSeries,
    TemperatureChoice,
    calculate_assessment_scenario,
    scale_temporal_series,
)
from pmp_toolkit.rainfall.envelope import adopt_envelope, fit_duration_envelope
from pmp_toolkit.rainfall.model_exports import GrossStorm, SubareaRainfall, render_rorb_stm, render_tuflow_csv
from pmp_toolkit.rainfall.seasonal import gsdm_monthly_depth
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern, rainfall_series
from pmp_toolkit.reporting import ReportFigure, assessment_report_data, envelope_report_data, render_docx

if TYPE_CHECKING:
    from matplotlib.figure import Figure

_NOTE = (
    "SYNTHETIC LAYOUT SPECIMEN. All inputs, eligibility statements and adoption references are invented. "
    "This is not an engineering assessment, source qualification or model acceptance. "
    "The adopted stage demonstrates document fields only."
)
_EVIDENCE = Evidence("Synthetic layout specimen inputs", "Invented 1", "Not a scientific review")
_BASELINE = Period(1961, 1990)


def _json(value: object) -> str:
    return json.dumps(value, allow_nan=False, sort_keys=True, indent=2) + "\n"


def _write(directory: Path, name: str, contents: str | bytes) -> None:
    payload = contents.encode("utf-8") if isinstance(contents, str) else contents
    with (directory / name).open("xb") as output:
        output.write(payload)


def _synthetic_gsdm(duration: int, raw: float) -> GsdmDepth:
    inputs = GsdmInput(
        100,
        duration,
        3600,
        "Invented 100 km² area for layout only",
        "Invented duration limit for layout only",
        Moisture(1.1234567890123457, "Invented manual moisture factor"),
        Elevation(0.9734567890123457, "Invented elevation factor"),
    )
    return calculate_manual(inputs, (RawDepth("combined", raw),), evidence="Invented raw depth; no publisher data")


def _assessment() -> tuple[AssessmentResult, tuple[GsdmDepth, ...], str]:
    calculations = (_synthetic_gsdm(1800, 180.12345678901235), _synthetic_gsdm(3600, 240.12345678901235))
    envelope = fit_duration_envelope(
        tuple(item.depth for item in calculations),
        (DepthEstimate(86400, (RawDepth("synthetic_long", 800),), adjusted_mm=800, preliminary_rounded_mm=800),),
        case_reference="Invented layout case; not a real catchment",
        eligibility_reference="Invented eligibility; not qualified",
    )
    adopted = adopt_envelope(
        envelope,
        {row.duration_s: row.candidate_mm for row in envelope.depths if row.candidate_mm is not None},
        adoption_reference="SYNTHETIC adoption field example; no engineering approval",
    )
    season = Season(SeasonKind.ANNUAL)
    complete = MethodCaseResult(
        "synthetic-complete",
        Method.GSDM,
        season,
        Applicability.APPLICABLE,
        Availability.NOT_REQUIRED,
        CalculationStatus.COMPUTED,
        ReviewStatus.ADOPTED,
        zone_id="invented-complete-zone",
        depths=tuple(row for row in adopted.depths if row.duration_s <= 3600),
        diagnostics=(Diagnostic("synthetic_only", Severity.WARNING, _NOTE),),
        adoption_reference=adopted.adoption_reference,
    )
    partial = MethodCaseResult(
        "synthetic-partial",
        Method.GSDM,
        season,
        Applicability.APPLICABLE,
        Availability.NOT_REQUIRED,
        CalculationStatus.PARTIAL,
        ReviewStatus.REVIEW_REQUIRED,
        zone_id="invented-partial-zone",
        depths=(calculations[0].depth,),
        diagnostics=(Diagnostic("synthetic_missing_duration", Severity.WARNING, "3600 s intentionally absent"),),
    )
    blocked = MethodCaseResult(
        "synthetic-blocked",
        Method.GTSMR,
        season,
        Applicability.UNCERTAIN,
        Availability.MISSING,
        CalculationStatus.BLOCKED,
        ReviewStatus.REVIEW_REQUIRED,
        diagnostics=(Diagnostic("synthetic_blocked", Severity.ERROR, "No qualified geometry or source data supplied"),),
    )
    assessment = AssessmentResult(
        AssessmentRequest(ManualCatchment(100), durations_s=(1800, 3600)),
        (complete, partial, blocked),
        version("pmp-toolkit"),
        (Diagnostic("synthetic_only", Severity.WARNING, _NOTE),),
    )
    return assessment, calculations, envelope_report_data(adopted).manifest_json


def _save_figure(directory: Path, name: str, figure: "Figure", caption: str) -> ReportFigure:
    from matplotlib import rc_context  # pyright: ignore[reportUnknownVariableType]

    image = io.BytesIO()
    figure.savefig(image, format="png", dpi=140)  # pyright: ignore[reportUnknownMemberType]
    png = image.getvalue()
    _write(directory, f"{name}.png", png)
    with rc_context({"svg.hashsalt": "pmp-synthetic-report-preview"}):
        svg = io.BytesIO()
        figure.savefig(  # pyright: ignore[reportUnknownMemberType]
            svg, format="svg", metadata={"Date": "2000-01-01T00:00:00Z"}
        )
    _write(directory, f"{name}.svg", svg.getvalue())
    return ReportFigure(caption, png)


def _temporal_figure(series: ScenarioRainfallSeries) -> "Figure":
    from matplotlib.figure import Figure

    figure = Figure(figsize=(7, 4), layout="constrained")
    axes = figure.add_subplot()
    edges = [0, *(row.end_seconds for row in series.intervals)]
    historical = [0, *(row.cumulative_depth_mm for row in series.historical.intervals)]
    scenario = [0, *(row.cumulative_depth_mm for row in series.intervals)]
    # Plotting APIs accept artist kwargs that are incompletely annotated upstream.
    axes.plot(edges, historical, marker="o", label="Historical")  # pyright: ignore[reportUnknownMemberType]
    axes.plot(edges, scenario, marker="s", label="Scenario")  # pyright: ignore[reportUnknownMemberType]
    axes.set_xlabel("Time from event start (s)")  # pyright: ignore[reportUnknownMemberType]
    axes.set_ylabel("Cumulative gross rainfall (mm)")  # pyright: ignore[reportUnknownMemberType]
    axes.set_title("Synthetic rainfall on the original interval edges")  # pyright: ignore[reportUnknownMemberType]
    axes.legend()  # pyright: ignore[reportUnknownMemberType]
    return figure


def generate(directory: Path) -> Path:
    """Create a fresh specimen directory; no existing output is overwritten."""
    packages = ("pmp-toolkit", "python-docx", "matplotlib", "pyrorb")
    try:
        versions = {package: version(package) for package in packages}
        from docx import Document
        from matplotlib.figure import Figure
    except (ImportError, PackageNotFoundError) as error:
        raise RuntimeError("Install the development dependencies or pmp-toolkit[reports,plots,models]") from error
    Figure()  # Load the optional plotting implementation before creating output.
    directory = directory.resolve()
    if not directory.parent.is_dir():
        raise ValueError("The output directory's parent must already exist")
    directory.mkdir()
    assessment, calculations, envelope_manifest = _assessment()
    report = replace(assessment_report_data(assessment), title="Synthetic PMP assessment layout specimen")
    figure = depth_duration_figure(report, record_id="synthetic-complete", stage="adjusted")
    assessment_figure = _save_figure(
        directory,
        "depth-duration",
        figure,
        "Synthetic adjusted depth values from canonical GSDM receipts; no source qualification",
    )
    _write(directory, "assessment.docx", render_docx(report, figures=(assessment_figure,)))
    _write(directory, "assessment.json", result_to_json(assessment))
    _write(directory, "assessment-manifest.json", report.manifest_json)
    _write(directory, "assessment-depths.csv", report.depths_csv)
    _write(directory, "gsdm-receipts.json", _json([asdict(item) for item in calculations]))
    _write(directory, "envelope-manifest.json", envelope_manifest)

    projection = ProjectionRow("invented-pathway", Period(2081, 2100), 1, 2, 3)
    warming = ProjectionTable(_BASELINE, (projection,), _EVIDENCE).warming(
        "synthetic-future", projection.ssp, projection.horizon, TemperatureChoice.UPPER, baseline_offset_c=0
    )
    rates = RateTable(tuple(RateRow(duration, 2.1234567890123457, 8, 12) for duration in RATE_NODES_S), _EVIDENCE)
    scenario = calculate_assessment_scenario(
        assessment,
        "synthetic-complete",
        DepthStage.CANDIDATE,
        _BASELINE,
        _EVIDENCE,
        warming,
        rates,
        RateChoice.LOWER,
        durations_s=(3600,),
        development_only=True,
    )
    climate = scenario_report_data(scenario, event_reference="synthetic-scenario")
    monthly = monthly_report_data(
        gsdm_monthly_depth(
            scenario.depths[0].historical,
            month=7,
            area_km2=100,
            northernmost_latitude_deg=-31,
            eligibility_reference="Invented latitude and area; no surveyed geometry",
            moisture_percent=61.23456789012345,
            factor_evidence=_EVIDENCE,
            development_only=True,
        ),
        event_reference="synthetic-july",
    )
    pattern = TemporalPattern(
        "synthetic-pattern", "gsdm", None, None, "Invented dry middle interval", (0, 0.25, 0.75, 1), (0, 0.5, 0.5, 1)
    )
    selection = SelectedPattern(Method.GSDM, None, None, 3600, 100, pattern)
    historical = rainfall_series(selection, scenario.depths[0].historical.depth_mm, 1000)
    series = scale_temporal_series(scenario.depths[0], historical)
    temporal = scenario_temporal_report_data(series, event_reference="synthetic-shortened-clock")
    temporal_figure = _save_figure(
        directory,
        "scenario-temporal",
        _temporal_figure(series),
        "Synthetic historical and scenario cumulative depths; dry intervals and shortened final interval retained",
    )

    # A separately generated uniform-clock specimen is required by the model
    # codecs. This is not a resampling of the shortened-clock temporal result.
    uniform_historical = rainfall_series(selection, scenario.depths[0].historical.depth_mm, 900)
    uniform = scale_temporal_series(scenario.depths[0], uniform_historical)
    storm = GrossStorm(
        "synthetic-future-uniform",
        "scenario",
        "synthetic-future candidate stage; separate native 900 s temporal selection",
        (0, *(row.end_seconds for row in uniform.intervals)),
        (
            SubareaRainfall(
                "synthetic-subarea", 100, uniform.gross_depth_mm, tuple(row.depth_mm for row in uniform.intervals)
            ),
        ),
    )
    rorb = render_rorb_stm(storm, ("synthetic-subarea",), 8, title="Synthetic report specimen only")
    tuflow = render_tuflow_csv(storm, (("synthetic-subarea", "SYNTHETIC_GROSS"),))
    models = model_export_report_data(storm, rorb=rorb, tuflow=tuflow)
    _write(
        directory,
        "scenario.docx",
        render_docx(
            replace(climate.report, title="Synthetic PMP scenario layout specimen"),
            appendices=(climate.appendix, monthly.appendix, temporal.appendix, models.appendix),
            figures=(temporal_figure,),
        ),
    )
    for name, contents in (
        ("scenario-manifest.json", climate.manifest_json),
        ("scenario-depths.csv", climate.depths_csv),
        ("scenario-all-stages.csv", climate.report.depths_csv),
        ("monthly-manifest.json", monthly.manifest_json),
        ("monthly-depths.csv", monthly.depths_csv),
        ("temporal-manifest.json", temporal.manifest_json),
        ("temporal-intervals.csv", temporal.intervals_csv),
        ("model-uniform-series.json", _json(asdict(uniform))),
        ("model-manifest.json", models.manifest_json),
        ("model-intervals.csv", models.intervals_csv),
        ("model-mappings.csv", models.mappings_csv),
        ("synthetic-storm.stm", rorb.payload),
        ("synthetic-tuflow.csv", tuflow.to_csv()),
    ):
        _write(directory, name, contents)

    reopened: dict[str, object] = {}
    for name in ("assessment.docx", "scenario.docx"):
        document = Document(str(directory / name))
        reopened[name] = {
            "tables": len(document.tables),
            "figures": len(document.inline_shapes),
            "paragraphs": len(document.paragraphs),
            "visual_inspection_in_word": "pending",
        }
    inventory = {
        "schema_version": 1,
        "kind": "synthetic_report_specimens",
        "synthetic": True,
        "engineering_accepted": False,
        "note": _NOTE,
        "python_version": platform.python_version(),
        "package_versions": versions,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "docx_reopening": reopened,
        "format_note": "File hashes identify this generation. DOCX archive metadata may differ on regeneration.",
        "files": [
            {"path": path.name, "bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}
            for path in sorted(directory.iterdir())
            if path.is_file()
        ],
    }
    _write(directory, "inventory.json", _json(inventory))
    return directory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_directory", type=Path, help="new directory for synthetic Word review specimens")
    args = parser.parse_args()
    try:
        output = generate(args.output_directory)
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f"Preview generation failed: {error}\n")
    print(f"Synthetic DOCX specimens written to {output}; visual inspection in Word remains pending.")


if __name__ == "__main__":
    main()
