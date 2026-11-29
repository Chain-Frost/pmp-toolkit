"""Optional Matplotlib convenience figures; no scientific calculations."""

from typing import TYPE_CHECKING

from pmp_toolkit.reporting import ReportData

if TYPE_CHECKING:
    from matplotlib.figure import Figure


def depth_duration_figure(report: ReportData, *, record_id: str, stage: str, component: str | None = None) -> "Figure":
    """Return an editable Figure for one explicit case, stage and raw component.

    Missing estimates are gaps, not zeros or interpolated points. No matplotlib
    dependency is needed to construct or inspect ReportData.
    """
    values: dict[int, float | None] = {}
    durations: set[int] = set()
    for row in report.depth_rows:
        if row.record_id != record_id or row.duration_s is None:
            continue
        durations.add(row.duration_s)
        if row.stage == stage and row.component == component:
            if row.duration_s in values:
                raise ValueError("Ambiguous depth series")
            values[row.duration_s] = row.depth_mm
    if not any(value is not None for value in values.values()):
        raise ValueError("No recorded values for the requested case, stage and component")

    try:
        from matplotlib.figure import Figure
    except ImportError as error:
        raise RuntimeError("Install pmp-toolkit[plots] to create default figures") from error

    ordered = sorted(durations)
    depths = [float("nan") if (value := values.get(duration)) is None else value for duration in ordered]
    figure = Figure(figsize=(7, 4), layout="constrained")
    axes = figure.add_subplot()
    # Matplotlib stubs leave artist keyword arguments untyped.
    axes.plot([duration / 3600 for duration in ordered], depths, marker="o")  # pyright: ignore[reportUnknownMemberType]
    axes.set_xlabel("Duration (h)")  # pyright: ignore[reportUnknownMemberType]
    axes.set_ylabel("Rainfall depth (mm)")  # pyright: ignore[reportUnknownMemberType]
    title = f"{record_id}: {stage}" + (f" ({component})" if component is not None else "")
    axes.set_title(title)  # pyright: ignore[reportUnknownMemberType]
    return figure
