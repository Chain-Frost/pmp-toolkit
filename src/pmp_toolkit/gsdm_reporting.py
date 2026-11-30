"""Read-only GSDM spatial worksheets and lossless GIS exports.

All rainfall values come from canonical spatial or grid receipts. Geometry
transformations only affect output coordinates, never rainfall or physical area.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import tempfile
from dataclasses import asdict, dataclass
from math import fsum, isclose, isfinite
from pathlib import Path
from typing import TYPE_CHECKING

from pmp_toolkit.reporting import ReportAppendix, ReportCell, ReportTable, report_json_record

if TYPE_CHECKING:
    from numpy import float64
    from numpy.typing import NDArray

    from pmp_toolkit.methods.gsdm.grid import GriddedRainfall
    from pmp_toolkit.methods.gsdm.spatial import GsdmSpatialResult
    from pmp_toolkit.rainfall.spatial import SubareaGrossDepth


@dataclass(frozen=True, slots=True)
class GsdmSpatialReport:
    """Original numerical and geometry objects, plus independent output projections."""

    result: GsdmSpatialResult
    subareas: tuple[SubareaGrossDepth, ...]
    appendix: ReportAppendix
    manifest_json: str
    rings_csv: str
    subareas_csv: str


@dataclass(frozen=True, slots=True)
class GsdmGridReport:
    """Original arrays and spatial context; no resampling or additional scaling."""

    result: GriddedRainfall
    spatial_result: GsdmSpatialResult
    event_reference: str
    appendix: ReportAppendix
    manifest_json: str
    cells_csv: str


_GRID_FIELDS = (
    "full_area_km2",
    "covered_area_km2",
    "raw_volume_mm_km2",
    "gross_volume_mm_km2",
    "raw_depth_mm",
    "gross_depth_mm",
    "full_cell_gross_depth_mm",
)


def _text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonblank")


def _json(value: object) -> str:
    return json.dumps(report_json_record(value), sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"


def _csv(headers: tuple[str, ...], rows: tuple[tuple[ReportCell, ...], ...]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue()


def _close(actual: float, expected: float, name: str) -> None:
    if not isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12):
        raise ValueError(f"{name} differs from the spatial result")


def _spatial_record(result: GsdmSpatialResult, event_reference: str) -> dict[str, object]:
    _text(event_reference, "Event reference")
    return {
        "event_reference": event_reference,
        "event_kind": "scenario" if result.scaling.climate_evidence is not None else "historical",
        "review": "review_required",
        "parent_geometry_sha256": result.parent.geometry_sha256,
        "source_geometry_sha256": result.parent.source_geometry_sha256,
        "source_crs_wkt": result.parent.source_crs_wkt,
        "source_area_km2": result.parent.area_km2,
        "source_area_method": result.parent.area_method,
        "source_files": [asdict(item) for item in result.parent.source_files],
        "calculation_crs_wkt": result.fit.frame_crs_wkt,
        "output_crs_wkt": result.output.crs_wkt,
        "placement": asdict(result.fit.placement),
        "placement_crs_wkt": result.fit.placement_crs_wkt,
        "orientation_reference": result.fit.orientation_reference,
        "area_km2": result.area_km2,
        "input_estimate": asdict(result.input_estimate),
        "spatial_area_estimate": asdict(result.estimate),
        "template_evidence": result.template.evidence,
        "table2": asdict(result.table2),
        "resources": [asdict(item) for item in result.resources],
        "scaling": asdict(result.scaling),
        "normalisation_factor": result.normalisation_factor,
        "raw_depth_mm": result.raw_depth_mm,
        "raw_minus_adjusted_mm": result.raw_minus_adjusted_mm,
        "raw_volume_mm_km2": result.raw_volume_mm_km2,
        "normalised_volume_mm_km2": result.normalised_volume_mm_km2,
        "gross_depth_mm": result.gross_depth_mm,
        "gross_volume_mm_km2": result.gross_volume_mm_km2,
        "contours": [
            {
                "ellipse_id": item.ellipse.identifier,
                "nominal_area_km2": item.ellipse.nominal_area_km2,
                "enclosed_area_km2": item.enclosed_area_km2,
                "uncovered_area_km2": item.uncovered_area_km2,
                "completely_filled": item.completely_filled,
                "encloses_catchment": item.encloses_catchment,
            }
            for item in result.fit.ellipses
        ],
        "outer_index": result.fit.outer_index,
        "note": (
            "Ring depths and volumes are raw spatial values before optional normalisation and climate scaling. "
            "Physical polygon areas and equivalent depths remain distinct from prescribed ring values. "
            "Recorded adoption evidence belongs to the supplied result; reporting does not establish acceptance."
        ),
    }


def gsdm_spatial_report_data(
    result: GsdmSpatialResult,
    *,
    event_reference: str,
    subareas: tuple[SubareaGrossDepth, ...] = (),
) -> GsdmSpatialReport:
    """Project canonical rings and an optional complete subarea receipt.

    Optional subareas must close to the parent and retain its scaling factors.
    Those checks do not independently prove the caller's event association.
    """
    evidence = _spatial_record(result, event_reference)
    if len({row.identifier for row in subareas}) != len(subareas):
        raise ValueError("Duplicate subarea identifiers")
    if subareas:
        if any(
            row.normalisation_factor != result.normalisation_factor
            or row.climate_factor != result.scaling.climate_factor
            for row in subareas
        ):
            raise ValueError("Subarea scaling differs from the spatial result")
        _close(fsum(row.area_km2 for row in subareas), result.area_km2, "Subarea area")
        _close(fsum(row.raw_volume_mm_km2 for row in subareas), result.raw_volume_mm_km2, "Subarea raw volume")
        _close(fsum(row.gross_volume_mm_km2 for row in subareas), result.gross_volume_mm_km2, "Subarea gross volume")
    ring_rows: tuple[tuple[ReportCell, ...], ...] = tuple(
        (
            row.ellipse_id,
            row.source,
            row.area_km2,
            row.enclosed_area_km2,
            row.initial_mean_mm,
            row.adjusted_mean_mm,
            row.enclosed_volume_mm_km2,
            row.volume_mm_km2,
            row.depth_mm,
            physical_area,
            physical_depth,
        )
        for row, physical_area, physical_depth in zip(
            result.rings, result.physical_ring_areas_km2, result.physical_ring_depths_mm, strict=True
        )
    )
    subarea_rows: tuple[tuple[ReportCell, ...], ...] = tuple(
        (
            row.identifier,
            row.geometry_sha256,
            row.area_km2,
            row.raw_depth_mm,
            row.raw_volume_mm_km2,
            row.normalisation_factor,
            row.normalised_volume_mm_km2,
            row.climate_factor,
            row.gross_depth_mm,
            row.gross_volume_mm_km2,
            row.normalised_depth_mm,
        )
        for row in subareas
    )
    tables = [
        ReportTable(
            "Ring coverage and source",
            ("Ring", "Source", "Ring area (km²)", "Enclosed area (km²)", "Physical area (km²)"),
            tuple((row[0], row[1], row[2], row[3], row[9]) for row in ring_rows),
            (22, 22, 38, 39, 39),
        ),
        ReportTable(
            "Ring rainfall before optional scaling",
            ("Ring", "Initial mean (mm)", "Adjusted mean (mm)", "Ring depth (mm)", "Physical depth (mm)"),
            tuple((row[0], row[4], row[5], row[8], row[10]) for row in ring_rows),
            (24, 34, 34, 34, 34),
        ),
        ReportTable(
            "Raw rainfall volumes",
            ("Ring", "Enclosed volume (mm km²)", "Ring volume (mm km²)"),
            tuple((row[0], row[6], row[7]) for row in ring_rows),
            (30, 65, 65),
        ),
    ]
    if subareas:
        tables.extend(
            (
                ReportTable(
                    "Subarea rainfall depths",
                    ("Subarea", "Area (km²)", "Raw (mm)", "Normalised (mm)", "Gross (mm)"),
                    tuple((row[0], row[2], row[3], row[10], row[8]) for row in subarea_rows),
                    (28, 33, 33, 33, 33),
                ),
                ReportTable(
                    "Subarea rainfall volumes",
                    ("Subarea", "Raw (mm km²)", "Normalised (mm km²)", "Gross (mm km²)"),
                    tuple((row[0], row[4], row[6], row[9]) for row in subarea_rows),
                    (35, 40, 42, 43),
                ),
            )
        )
    evidence["subarea_association"] = (
        "Caller supplied; matching scaling and area/volume totals do not prove event or geometry association."
        if subareas
        else "No subarea receipt supplied."
    )
    manifest = {
        "schema_version": 1,
        "kind": "gsdm_spatial_report",
        **evidence,
        "rings": [
            {**asdict(row), "physical_area_km2": area, "physical_depth_mm": depth}
            for row, area, depth in zip(
                result.rings, result.physical_ring_areas_km2, result.physical_ring_depths_mm, strict=True
            )
        ],
        "subareas": [
            {
                **asdict(row),
                "raw_depth_mm": row.raw_depth_mm,
                "normalised_volume_mm_km2": row.normalised_volume_mm_km2,
                "normalised_depth_mm": row.normalised_depth_mm,
                "gross_depth_mm": row.gross_depth_mm,
                "gross_volume_mm_km2": row.gross_volume_mm_km2,
            }
            for row in subareas
        ],
    }
    ring_headers = (
        "ellipse_id",
        "source",
        "area_km2",
        "enclosed_area_km2",
        "initial_mean_mm",
        "adjusted_mean_mm",
        "enclosed_volume_mm_km2",
        "volume_mm_km2",
        "depth_mm",
        "physical_area_km2",
        "physical_depth_mm",
    )
    subarea_headers = (
        "identifier",
        "geometry_sha256",
        "area_km2",
        "raw_depth_mm",
        "raw_volume_mm_km2",
        "normalisation_factor",
        "normalised_volume_mm_km2",
        "climate_factor",
        "gross_depth_mm",
        "gross_volume_mm_km2",
        "normalised_depth_mm",
    )
    return GsdmSpatialReport(
        result,
        subareas,
        ReportAppendix(
            f"GSDM spatial rainfall {result.estimate.inputs.duration_s} s {event_reference}", evidence, tuple(tables)
        ),
        _json(manifest),
        _csv(
            ("event_reference", "duration_s", *ring_headers),
            tuple((event_reference, result.estimate.inputs.duration_s, *row) for row in ring_rows),
        ),
        _csv(
            ("event_reference", "duration_s", *subarea_headers),
            tuple((event_reference, result.estimate.inputs.duration_s, *row) for row in subarea_rows),
        ),
    )


def _grid_arrays(grid: GriddedRainfall) -> tuple[NDArray[float64], ...]:
    return (
        grid.full_area_km2,
        grid.covered_area_km2,
        grid.raw_volume_mm_km2,
        grid.gross_volume_mm_km2,
        grid.raw_depth_mm,
        grid.gross_depth_mm,
        grid.full_cell_gross_depth_mm,
    )


def _validate_grid(grid: GriddedRainfall, spatial: GsdmSpatialResult) -> None:
    import numpy as np

    from pmp_toolkit.gis.catchments import validated_crs

    if grid.duration_s != spatial.estimate.inputs.duration_s:
        raise ValueError("Grid duration differs from the spatial result")
    if (
        grid.normalisation_factor != spatial.normalisation_factor
        or grid.climate_factor != spatial.scaling.climate_factor
    ):
        raise ValueError("Grid scaling differs from the spatial result")
    crs = validated_crs(grid.crs_wkt)
    if grid.spec.crs is not None and crs != validated_crs(grid.spec.crs):
        raise ValueError("Grid specification and receipt CRS differ")
    arrays = _grid_arrays(grid)
    if any(values.dtype != np.float64 or values.shape != (grid.spec.height, grid.spec.width) for values in arrays):
        raise ValueError("Grid arrays require the canonical float64 shape")
    if any(not np.isfinite(values).all() or (values < 0).any() for values in arrays[:4]):
        raise ValueError("Grid areas and volumes must be finite and nonnegative")
    if (grid.full_area_km2 <= 0).any():
        raise ValueError("Full grid cell area must be positive")
    outside = grid.covered_area_km2 == 0
    if any(not np.isnan(values[outside]).all() for values in arrays[4:]):
        raise ValueError("Outside-catchment depths must retain the canonical NoData mask")
    if any(not np.isfinite(values[~outside]).all() or (values[~outside] < 0).any() for values in arrays[4:]):
        raise ValueError("Covered grid depths must be finite and nonnegative")
    if any((values[outside] != 0).any() for values in arrays[2:4]):
        raise ValueError("Outside-catchment volume must be zero")
    _close(float(np.sum(grid.covered_area_km2)), spatial.area_km2, "Grid covered area")
    _close(float(np.sum(grid.raw_volume_mm_km2)), spatial.raw_volume_mm_km2, "Grid raw volume")
    _close(float(np.sum(grid.gross_volume_mm_km2)), spatial.gross_volume_mm_km2, "Grid gross volume")


def gsdm_grid_report_data(
    grid: GriddedRainfall, spatial_result: GsdmSpatialResult, *, event_reference: str
) -> GsdmGridReport:
    """Retain every grid ordinate and its supplied canonical spatial context.

    The parent association is caller supplied and checked for matching duration,
    scaling, area and volume. It is not an independent geometry replay.
    """
    _text(event_reference, "Event reference")
    _validate_grid(grid, spatial_result)
    arrays = _grid_arrays(grid)
    cells: tuple[tuple[ReportCell, ...], ...] = tuple(
        (row, column, *(float(value[row, column]) if isfinite(value[row, column]) else None for value in arrays))
        for row in range(grid.spec.height)
        for column in range(grid.spec.width)
    )
    evidence = {
        "event_reference": event_reference,
        "event_kind": "scenario" if spatial_result.scaling.climate_evidence is not None else "historical",
        "review": "review_required",
        "duration_s": grid.duration_s,
        "grid": asdict(grid.spec),
        "output_crs_wkt": grid.crs_wkt,
        "calculation_crs_wkt": spatial_result.fit.frame_crs_wkt,
        "parent_geometry_sha256": spatial_result.parent.geometry_sha256,
        "resources": [asdict(item) for item in spatial_result.resources],
        "scaling": asdict(spatial_result.scaling),
        "normalisation_factor": grid.normalisation_factor,
        "outside_catchment": "Depths are null in JSON/blank in CSV/NaN in arrays; covered area and volume are zero.",
        "depth_interpretation": (
            "raw_depth_mm and gross_depth_mm are means on the covered cell portion; "
            "full_cell_gross_depth_mm is the conservative equivalent over the full cell."
        ),
        "association": "Caller supplied spatial result; duration, scaling and area/volume totals checked.",
        "array_order": "row 0 is northernmost; column 0 is westernmost; no resampling",
        "cell_data": "Every cell is retained in the independent CSV and JSON outputs; the DOCX contains the summary.",
    }
    table = ReportTable(
        "Grid rainfall summary",
        ("Quantity", "Canonical value"),
        (
            ("Covered area (km²)", spatial_result.area_km2),
            ("Raw volume (mm km²)", spatial_result.raw_volume_mm_km2),
            ("Normalised volume (mm km²)", spatial_result.normalised_volume_mm_km2),
            ("Gross volume (mm km²)", spatial_result.gross_volume_mm_km2),
            ("Rows", grid.spec.height),
            ("Columns", grid.spec.width),
        ),
        (80, 80),
    )
    manifest = {
        "schema_version": 1,
        "kind": "gsdm_grid_report",
        **evidence,
        "arrays": {
            name: [
                [float(value) if isfinite(value) else None for value in values[row]] for row in range(grid.spec.height)
            ]
            for name, values in zip(_GRID_FIELDS, arrays, strict=True)
        },
    }
    return GsdmGridReport(
        grid,
        spatial_result,
        event_reference,
        ReportAppendix(f"GSDM rainfall grid {grid.duration_s} s {event_reference}", evidence, (table,)),
        _json(manifest),
        _csv(("row", "column", *_GRID_FIELDS), cells),
    )


def _destination(destination: Path, suffix: str) -> None:
    if destination.suffix.lower() != suffix:
        raise ValueError(f"Expected a {suffix} destination")
    if destination.exists():
        raise FileExistsError(destination)
    if not destination.parent.is_dir():
        raise ValueError("Destination directory must exist")


def _publish(staged: Path, destination: Path) -> None:
    with staged.open("rb") as source:
        with destination.open("xb") as output:
            try:
                shutil.copyfileobj(source, output)
            except BaseException:
                output.close()
                destination.unlink()
                raise


# Rasterio and pyogrio do not provide complete type information.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownVariableType=false
def write_gsdm_geotiff(report: GsdmGridReport, destination: Path) -> Path:
    """Write seven float64 bands in the exact canonical grid CRS and alignment.

    The grid is never transformed or resampled. Request a different grid CRS
    from the spatial calculation API before constructing this report.
    """
    _destination(destination, ".tif")
    grid = report.result
    _validate_grid(grid, report.spatial_result)
    try:
        import rasterio  # pyright: ignore[reportMissingTypeStubs]
        from rasterio.transform import from_origin  # pyright: ignore[reportMissingTypeStubs]
    except ImportError as error:
        raise RuntimeError("Install pmp-toolkit[gis] to export GeoTIFF") from error
    with tempfile.TemporaryDirectory(prefix="pmp-tiff-", dir=destination.parent) as directory:
        staged = Path(directory) / "rainfall.tif"
        with rasterio.open(
            staged,
            "w",
            driver="GTiff",
            width=grid.spec.width,
            height=grid.spec.height,
            count=len(_GRID_FIELDS),
            dtype="float64",
            crs=grid.crs_wkt,
            transform=from_origin(grid.spec.west, grid.spec.north, grid.spec.x_resolution, grid.spec.y_resolution),
            nodata=float("nan"),
            tiled=True,
            blockxsize=256,
            blockysize=256,
            compress="DEFLATE",
            predictor=3,
        ) as output:
            for index, (name, values) in enumerate(zip(_GRID_FIELDS, _grid_arrays(grid), strict=True), start=1):
                output.write(values, index)
                output.set_band_description(index, name)
                output.update_tags(
                    index,
                    units="km2" if "area" in name else "mm km2" if "volume" in name else "mm",
                    source="canonical GriddedRainfall array; unchanged",
                )
            output.update_tags(
                event_reference=report.event_reference,
                duration_s=str(grid.duration_s),
                review_status="review_required",
                report_manifest_sha256=hashlib.sha256(report.manifest_json.encode("utf-8")).hexdigest(),
                provenance_json=_json(_spatial_record(report.spatial_result, report.event_reference)),
                depth_interpretation="covered-cell means and full-cell equivalent are separate named bands",
            )
        _publish(staged, destination)
    return destination


def write_gsdm_geopackage(
    result: GsdmSpatialResult,
    destination: Path,
    *,
    event_reference: str,
    output_crs: str | None = None,
) -> Path:
    """Export contours, every ring (including empty rings) and the parent polygon.

    Numeric attributes retain canonical physical and prescribed area/depth
    values. An explicit output CRS changes coordinates only.
    """
    _text(event_reference, "Event reference")
    _destination(destination, ".gpkg")
    try:
        import numpy as np
        import shapely
        from pyogrio.raw import write  # pyright: ignore[reportMissingTypeStubs]
        from shapely.geometry import MultiPolygon, Polygon

        from pmp_toolkit.gis.catchments import reproject_polygon, validated_crs
    except ImportError as error:
        raise RuntimeError("Install pmp-toolkit[gis] to export GeoPackage") from error
    source = validated_crs(result.output.crs_wkt)
    target = source if output_crs is None else validated_crs(output_crs)
    rings: list[bytes | None] = []
    for geometry in result.output.rings:
        if geometry is None:
            rings.append(None)
        else:
            projected = reproject_polygon(geometry, source, target)
            multi = MultiPolygon([projected]) if isinstance(projected, Polygon) else projected
            rings.append(shapely.to_wkb(multi))
    contours: list[bytes] = []
    for geometry in result.output.contours:
        projected = reproject_polygon(geometry, source, target)
        multi = MultiPolygon([projected]) if isinstance(projected, Polygon) else projected
        contours.append(shapely.to_wkb(multi))
    parent = reproject_polygon(result.fit.catchment_polygon, validated_crs(result.fit.frame_crs_wkt), target)
    parent_multi = MultiPolygon([parent]) if isinstance(parent, Polygon) else parent
    identity = _spatial_record(result, event_reference)
    identity["output_crs_wkt"] = target.to_wkt()
    identity["original_result_output_crs_wkt"] = result.output.crs_wkt
    metadata = {"provenance_json": _json(identity), "review_status": "review_required"}
    ring_fields = {
        "ellipse_id": np.array([row.ellipse_id for row in result.rings], dtype=object),
        "source": np.array([row.source for row in result.rings], dtype=object),
        "area_km2": np.array([row.area_km2 for row in result.rings], dtype=np.float64),
        "enclosed_area_km2": np.array([row.enclosed_area_km2 for row in result.rings], dtype=np.float64),
        "initial_mean_mm": np.array([row.initial_mean_mm for row in result.rings], dtype=np.float64),
        "adjusted_mean_mm": np.array([row.adjusted_mean_mm for row in result.rings], dtype=np.float64),
        "enclosed_volume_mm_km2": np.array([row.enclosed_volume_mm_km2 for row in result.rings], dtype=np.float64),
        "raw_volume_mm_km2": np.array([row.volume_mm_km2 for row in result.rings], dtype=np.float64),
        "raw_depth_mm": np.array([row.depth_mm for row in result.rings], dtype=np.float64),
        "physical_area_km2": np.array(result.physical_ring_areas_km2, dtype=np.float64),
        "physical_depth_mm": np.array(result.physical_ring_depths_mm, dtype=np.float64),
        "normalisation_factor": np.array([result.normalisation_factor] * len(result.rings), dtype=np.float64),
        "climate_factor": np.array([result.scaling.climate_factor] * len(result.rings), dtype=np.float64),
        "duration_s": np.array([result.estimate.inputs.duration_s] * len(result.rings), dtype=np.int64),
        "event_reference": np.array([event_reference] * len(result.rings), dtype=object),
    }
    contour_fields = {
        "ellipse_id": np.array([item.ellipse.identifier for item in result.fit.ellipses], dtype=object),
        "nominal_area_km2": np.array([item.ellipse.nominal_area_km2 for item in result.fit.ellipses], dtype=np.float64),
        "enclosed_area_km2": np.array([item.enclosed_area_km2 for item in result.fit.ellipses], dtype=np.float64),
        "uncovered_area_km2": np.array([item.uncovered_area_km2 for item in result.fit.ellipses], dtype=np.float64),
        "completely_filled": np.array([item.completely_filled for item in result.fit.ellipses], dtype=np.int32),
        "encloses_catchment": np.array([item.encloses_catchment for item in result.fit.ellipses], dtype=np.int32),
    }
    parent_fields = {
        "geometry_sha256": np.array([result.parent.geometry_sha256], dtype=object),
        "area_km2": np.array([result.area_km2], dtype=np.float64),
        "raw_depth_mm": np.array([result.raw_depth_mm], dtype=np.float64),
        "gross_depth_mm": np.array([result.gross_depth_mm], dtype=np.float64),
        "raw_volume_mm_km2": np.array([result.raw_volume_mm_km2], dtype=np.float64),
        "gross_volume_mm_km2": np.array([result.gross_volume_mm_km2], dtype=np.float64),
        "event_reference": np.array([event_reference], dtype=object),
    }
    with tempfile.TemporaryDirectory(prefix="pmp-gpkg-", dir=destination.parent) as directory:
        staged = Path(directory) / "spatial.gpkg"
        for layer, geometries, fields in (
            ("gsdm_rings", rings, ring_fields),
            ("gsdm_contours", contours, contour_fields),
            ("gsdm_catchment", [shapely.to_wkb(parent_multi)], parent_fields),
        ):
            write(
                staged,
                np.array(geometries, dtype=object),
                list(fields.values()),
                list(fields),
                layer=layer,
                driver="GPKG",
                geometry_type="MultiPolygon",
                crs=target.to_wkt(),
                layer_metadata=metadata,
            )
        _publish(staged, destination)
    return destination
