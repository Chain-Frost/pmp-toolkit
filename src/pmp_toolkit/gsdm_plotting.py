"""Optional editable diagnostic maps of canonical GSDM rainfall objects."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pmp_toolkit.spatial_plotting import diagnostic_figure, map_axes_identity, polygon_path

if TYPE_CHECKING:
    from matplotlib.figure import Figure

    from pmp_toolkit.gsdm_reporting import GsdmGridReport
    from pmp_toolkit.methods.gsdm.spatial import GsdmSpatialResult

# Matplotlib and Shapely provide incomplete artist and geometry annotations.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false


def gsdm_spatial_figure(result: GsdmSpatialResult, *, event_reference: str) -> Figure:
    """Plot unscaled physical ring depths in the receipt's explicit output CRS.

    Empty rings and holes remain empty. No normalization or climate multiplier
    is applied here. Use a grid figure for the canonical gross depth arrays.
    """
    if not event_reference.strip():
        raise ValueError("Event reference must be nonblank")
    figure = diagnostic_figure()
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize
    from matplotlib.patches import PathPatch

    from pmp_toolkit.gis.catchments import reproject_polygon, validated_crs

    target = validated_crs(result.output.crs_wkt)
    values = [value for value in result.physical_ring_depths_mm if value is not None]
    if not values:
        raise ValueError("No recorded ring depths")
    scale = ScalarMappable(norm=Normalize(min(values), max(values)), cmap="Blues")
    axes = figure.add_subplot()
    for polygon, depth in zip(result.output.rings, result.physical_ring_depths_mm, strict=True):
        if polygon is not None and depth is not None:
            # Matplotlib supports scalars, but its stub only declares ndarrays.
            color = scale.to_rgba(depth)  # pyright: ignore[reportArgumentType]
            axes.add_patch(PathPatch(polygon_path(polygon), facecolor=color, edgecolor="0.35", linewidth=0.5))
    for contour in result.output.contours:
        axes.add_patch(
            PathPatch(polygon_path(contour), facecolor="none", edgecolor="0.5", linewidth=0.4, linestyle="--")
        )
    parent = reproject_polygon(result.fit.catchment_polygon, validated_crs(result.fit.frame_crs_wkt), target)
    axes.add_patch(PathPatch(polygon_path(parent), facecolor="none", edgecolor="black", linewidth=1))
    axes.autoscale_view()
    map_axes_identity(axes, target, f"GSDM raw physical ring depth\n{event_reference}")
    figure.colorbar(scale, ax=axes, label="Raw depth on physical ring (mm)")
    return figure


def gsdm_grid_figure(
    report: GsdmGridReport,
    *,
    field: Literal["raw_depth_mm", "gross_depth_mm", "full_cell_gross_depth_mm"],
) -> Figure:
    """Plot one explicitly chosen depth interpretation without changing arrays."""
    if field not in ("raw_depth_mm", "gross_depth_mm", "full_cell_gross_depth_mm"):
        raise ValueError("Choose a recorded grid depth field")
    figure = diagnostic_figure()

    from pmp_toolkit.gis.catchments import validated_crs

    grid = report.result
    values = {
        "raw_depth_mm": grid.raw_depth_mm,
        "gross_depth_mm": grid.gross_depth_mm,
        "full_cell_gross_depth_mm": grid.full_cell_gross_depth_mm,
    }[field]
    axes = figure.add_subplot()
    artist = axes.imshow(
        values,
        origin="upper",
        extent=(
            grid.spec.west,
            grid.spec.west + grid.spec.width * grid.spec.x_resolution,
            grid.spec.north - grid.spec.height * grid.spec.y_resolution,
            grid.spec.north,
        ),
        interpolation="nearest",
        cmap="Blues",
    )
    map_axes_identity(axes, validated_crs(grid.crs_wkt), f"{field}\n{report.event_reference}")
    figure.colorbar(artist, ax=axes, label="Rainfall depth (mm)")
    return figure
