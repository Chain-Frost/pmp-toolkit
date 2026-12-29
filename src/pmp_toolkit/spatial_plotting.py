"""Optional editable diagnostic maps of canonical rainfall objects."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure
    from matplotlib.path import Path as PlotPath
    from pyproj import CRS
    from shapely.geometry import MultiPolygon, Polygon

    from pmp_toolkit.rainfall.gtsmr_spatial import NativeTAFDistribution


# Matplotlib and Shapely provide incomplete artist and geometry annotations.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false


def polygon_path(polygon: Polygon | MultiPolygon) -> PlotPath:
    """Create a compound path preserving holes rather than filling them."""
    import numpy as np
    from matplotlib.path import Path
    from shapely.geometry import MultiPolygon
    from shapely.geometry.polygon import orient

    parts = polygon.geoms if isinstance(polygon, MultiPolygon) else (polygon,)
    paths: list[PlotPath] = []
    for part in parts:
        directed = orient(part, sign=1.0)
        for ring in (directed.exterior, *directed.interiors):
            vertices = np.asarray(ring.coords, dtype=float)
            codes = np.full(len(vertices), Path.LINETO, dtype=np.uint8)
            codes[0] = Path.MOVETO
            codes[-1] = Path.CLOSEPOLY
            paths.append(Path(vertices, codes))
    return Path.make_compound_path(*paths)


def diagnostic_figure() -> Figure:
    """Create a Matplotlib figure for spatial diagnostics."""
    try:
        from matplotlib.figure import Figure
    except ImportError as error:
        raise RuntimeError("Install pmp-toolkit[plots] to create diagnostic maps") from error
    return Figure(figsize=(6.2, 5.2), layout="constrained")


def map_axes_identity(axes: Axes, crs: CRS, title: str) -> None:
    """Label the map axes with their coordinate system and title."""
    from matplotlib.ticker import MaxNLocator

    axes.set_title(title)
    if crs.is_geographic:
        axes.set_xlabel("Longitude (degrees)")
        axes.set_ylabel("Latitude (degrees)")
    else:
        axes.set_xlabel(f"X ({crs.axis_info[0].unit_name})")
        axes.set_ylabel(f"Y ({crs.axis_info[1].unit_name})")
    axes.set_aspect("equal", adjustable="box")
    axes.xaxis.set_major_locator(MaxNLocator(nbins=5))
    axes.yaxis.set_major_locator(MaxNLocator(nbins=5))
    axes.text(0, -0.23, f"Output CRS: {crs.to_string()}", transform=axes.transAxes, wrap=True)


def gtsmr_spatial_figure(
    result: NativeTAFDistribution,
    *,
    event_reference: str,
    stage: Literal["raw", "normalized"],
    output_crs: str | None = None,
) -> Figure:
    """Plot existing GTSMR subarea depths with explicit stage and output CRS.

    Raw refers to the selected event, which can itself be historical or
    scenario rainfall. Unrequested normalization is rejected, never shown as zero.
    """
    if not event_reference.strip():
        raise ValueError("Event reference must be nonblank")
    if stage not in ("raw", "normalized"):
        raise ValueError("Choose raw or normalized depth")
    figure = diagnostic_figure()
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize
    from matplotlib.patches import PathPatch

    from pmp_toolkit.gis.catchments import AREA_CRS, reproject_polygon, validated_crs

    source = result.catchment.geometry.source_crs_wkt
    if source is None:
        raise ValueError("Missing input CRS")
    target = validated_crs(source if output_crs is None else output_crs)
    selected = result.distribution.selected_depth
    depths = [row.raw_depth_mm if stage == "raw" else row.normalized_depth_mm for row in result.distribution.subareas]
    if not depths or any(value is None for value in depths):
        raise ValueError("No recorded depths for the selected stage")
    values = [value for value in depths if value is not None]
    scale = ScalarMappable(norm=Normalize(min(values), max(values)), cmap="Blues")
    axes = figure.add_subplot()
    for row, (identifier, receipt), depth in zip(result.distribution.subareas, result.subareas, values, strict=True):
        geometry = receipt.geometry
        if row.identifier != identifier or row.area_km2 != geometry.area_km2 or geometry.geometry is None:
            raise ValueError("Subarea calculation and geometry receipts differ")
        projected = reproject_polygon(geometry.geometry, AREA_CRS, target)
        color = scale.to_rgba(depth)  # pyright: ignore[reportArgumentType]
        axes.add_patch(PathPatch(polygon_path(projected), facecolor=color, edgecolor="black", linewidth=0.5))
    axes.autoscale_view()
    event_kind = "historical" if selected.scenario_reference is None else "scenario"
    use = "diagnostic" if stage == "raw" else "candidate requiring review"
    map_axes_identity(axes, target, f"GTSMR {event_kind} {stage} depth ({use})\n{event_reference}")
    figure.colorbar(scale, ax=axes, label="Rainfall depth (mm)")
    return figure
