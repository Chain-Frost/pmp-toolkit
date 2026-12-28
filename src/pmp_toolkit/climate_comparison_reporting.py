"""Offline comparison receipts and editable Word tables for climate sensitivities."""

from dataclasses import asdict

from pmp_toolkit.core.codec import result_to_record
from pmp_toolkit.rainfall.scenario_comparison import ScenarioComparison, ScenarioInput, ScenarioSelection
from pmp_toolkit.reporting import ReportAppendix, ReportTable, assessment_report_data, render_docx


def comparison_record(comparison: ScenarioComparison) -> dict[str, object]:
    """Keep the historical result in its canonical, separately versioned envelope."""
    record = asdict(comparison)
    record["assessment"] = result_to_record(comparison.assessment)
    return record


def _horizon_label(selection: ScenarioSelection | ScenarioInput) -> str:
    if isinstance(selection, ScenarioInput):
        return f"{selection.start_year}–{selection.end_year}"
    return f"{selection.horizon.start_year}–{selection.horizon.end_year}"


def comparison_appendix(comparison: ScenarioComparison) -> ReportAppendix:
    """Project the typed result into editable evidence and depth tables."""
    record = comparison_record(comparison)
    del record["assessment"]
    record["interpretation"] = (
        "Scenario depths require engineering review. Temperature and rainfall-rate choices "
        "describe separate sensitivities. A zero historical depth has no percentage change."
    )
    selections = tuple(
        (
            row.selection.scenario_id,
            row.selection.ssp,
            _horizon_label(row.selection),
            row.selection.temperature_choice,
            row.selection.rate_choice,
            row.refusal or "Calculated",
        )
        for row in comparison.rows
    )
    changes = tuple(
        (
            row.selection.scenario_id,
            item.scenario.historical.estimate.duration_s,
            item.scenario.incremental_warming_c,
            item.scenario.multiplier,
            item.historical_depth_mm,
            item.scenario.depth_mm,
            item.change_mm,
            item.change_percent,
        )
        for row in comparison.rows
        for item in row.depths
    )
    return ReportAppendix(
        "ARR climate scenario comparison",
        record,
        (
            ReportTable(
                "Scenario choices and refusals",
                ("Scenario", "SSP", "Horizon", "Temperature", "Rate", "Result"),
                selections,
                (24, 19, 24, 23, 17, 51),
            ),
            ReportTable(
                "Historical and scenario rainfall depths",
                (
                    "Scenario",
                    "Duration (s)",
                    "Warming (°C)",
                    "Factor",
                    "Historical (mm)",
                    "Scenario (mm)",
                    "Δ (mm)",
                    "Δ (%)",
                ),
                changes,
                (24, 19, 19, 13, 23, 23, 19, 18),
            ),
        ),
    )


def render_comparison_docx(comparison: ScenarioComparison) -> bytes:
    """Render the original assessment and the separate scenario appendix."""
    historical = assessment_report_data(comparison.assessment)
    return render_docx(historical, appendices=(comparison_appendix(comparison),))
