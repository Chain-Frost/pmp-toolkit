"""Generate synthetic GSDM spatial Word/GIS specimens without scientific qualification."""

# Optional plotting and GIS libraries have incomplete third-party annotations.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false

import argparse
import csv
import io
import json
import platform
import subprocess
import tempfile
from dataclasses import replace
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING

from pmp_toolkit.core.codec import result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    Diagnostic,
    GeometryCatchment,
    Method,
    MethodCaseResult,
    RawDepth,
    ReviewStatus,
    Season,
    SeasonKind,
    Severity,
)
from pmp_toolkit.data.contract import TrustedIndex, file_digest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.gsdm_plotting import gsdm_grid_figure, gsdm_spatial_figure
from pmp_toolkit.gsdm_reporting import (
    gsdm_grid_report_data,
    gsdm_spatial_report_data,
    write_gsdm_geopackage,
    write_gsdm_geotiff,
)
from pmp_toolkit.methods.gsdm.dda import load_dda
from pmp_toolkit.methods.gsdm.engine import Elevation, GsdmInput, Moisture, calculate_gsdm
from pmp_toolkit.methods.gsdm.grid import GridSpec, grid_rainfall
from pmp_toolkit.methods.gsdm.spatial import (
    GsdmSpatialResult,
    Placement,
    SpatialScaling,
    SpatialTemplate,
    Table2Depths,
    Table2Row,
    TemplateEllipse,
    aggregate_subareas,
    calculate_spatial,
)
from pmp_toolkit.reporting import ReportFigure, assessment_report_data, render_docx
from scripts.synthetic_pack import make_pack, stage_synthetic_gsdm

if TYPE_CHECKING:
    from matplotlib.figure import Figure

    from pmp_toolkit.gsdm_reporting import GsdmGridReport

_NOTE = (
    "SYNTHETIC SPATIAL LAYOUT SPECIMEN. The catchment, square contours, depths, factors, eligibility "
    "and scenario are invented controls. They are not BoM ellipse data or a real project assessment. "
    "No scientific qualification, engineering acceptance, data-source admission or model acceptance is claimed."
)
_CRS = "EPSG:28355"
_EVENT = "synthetic-spatial-1h"


def _write(directory: Path, name: str, contents: str | bytes) -> None:
    with (directory / name).open("xb") as output:
        output.write(contents.encode("utf-8") if isinstance(contents, str) else contents)


def _json(value: object) -> str:
    return json.dumps(value, allow_nan=False, indent=2, sort_keys=True) + "\n"


def _save_figure(directory: Path, name: str, figure: "Figure", caption: str) -> ReportFigure:
    from matplotlib import rc_context

    # The object remains an ordinary Figure: callers may edit artists before
    # saving or use the same adapter with their own figure instead.
    image = io.BytesIO()
    figure.savefig(image, format="png", dpi=140)
    _write(directory, f"{name}.png", image.getvalue())
    with rc_context({"svg.hashsalt": "pmp-synthetic-spatial-preview"}):
        vector = io.BytesIO()
        figure.savefig(vector, format="svg", metadata={"Date": "2000-01-01T00:00:00Z"})
    _write(directory, f"{name}.svg", vector.getvalue())
    return ReportFigure(caption, image.getvalue())


def _source_revision() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def _verify_outputs(directory: Path, spatial: GsdmSpatialResult, grid: "GsdmGridReport") -> dict[str, object]:
    """Check output fidelity only; no independent rainfall or geometry calculation."""
    import numpy as np
    import rasterio
    from docx import Document
    from docx.shared import Mm
    from pyogrio.raw import read
    from pyproj import CRS
    from rasterio.transform import from_origin

    document = Document(str(directory / "spatial.docx"))
    section = document.sections[0]
    dimensions = (
        section.page_width,
        section.page_height,
        section.left_margin,
        section.right_margin,
        section.top_margin,
        section.bottom_margin,
    )
    if any(
        actual is None or abs(actual - Mm(expected)) > Mm(0.03)
        for actual, expected in zip(dimensions, (210, 297, 25, 25, 15, 15), strict=True)
    ):
        raise ValueError("Unexpected Word page dimensions")
    if len(document.inline_shapes) != 2:
        raise ValueError("Expected two embedded diagnostic maps")
    text = "\n".join(
        [paragraph.text for paragraph in document.paragraphs]
        + [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    )
    if _NOTE not in text or str(spatial.raw_depth_mm) not in text or "Not recorded" not in text:
        raise ValueError("Reopened Word document lost a canonical value, synthetic notice or missing-value label")
    for table in document.tables:
        if sum(column.width or 0 for column in table.columns) > Mm(160.03):
            raise ValueError("Word table exceeds 160 mm")
    if any(shape.width > Mm(160.03) for shape in document.inline_shapes):
        raise ValueError("Word figure exceeds 160 mm")
    with (directory / "rings.csv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    if len(rows) != len(spatial.rings):
        raise ValueError("Ring CSV row count differs")
    for row, canonical in zip(rows, spatial.rings, strict=True):
        if float(row["volume_mm_km2"]) != canonical.volume_mm_km2:
            raise ValueError("Ring CSV changed a canonical volume")
        if canonical.depth_mm is None and row["depth_mm"] != "":
            raise ValueError("Empty ring depth was fabricated")
    with rasterio.open(directory / "rainfall.tif") as dataset:
        spec = grid.result.spec
        if dataset.transform != from_origin(spec.west, spec.north, spec.x_resolution, spec.y_resolution):
            raise ValueError("GeoTIFF alignment differs")
        if CRS(dataset.crs) != CRS(grid.result.crs_wkt) or dataset.dtypes != ("float64",) * 7:
            raise ValueError("GeoTIFF CRS or precision differs")
        for index, field in enumerate(dataset.descriptions, start=1):
            if field is None or not np.array_equal(dataset.read(index), getattr(grid.result, field), equal_nan=True):
                raise ValueError("GeoTIFF changed a canonical array")
    metadata, _, geometries, columns = read(directory / "spatial.gpkg", layer="gsdm_rings")
    fields = dict(zip(metadata["fields"], columns, strict=True))
    if geometries is None or len(geometries) != len(spatial.rings):
        raise ValueError("GeoPackage ring count differs")
    for index, ring in enumerate(spatial.rings):
        if fields["raw_volume_mm_km2"][index] != ring.volume_mm_km2:
            raise ValueError("GeoPackage changed a canonical volume")
        if ring.depth_mm is None and geometries[index] is not None:
            raise ValueError("Empty ring geometry was fabricated")
    return {
        "docx_reopened": True,
        "tables": len(document.tables),
        "figures": len(document.inline_shapes),
        "paper": "A4 portrait; 25 mm horizontal and 15 mm vertical margins",
        "maximum_table_figure_width_mm": 160,
        "canonical_csv_and_gis_values": "verified without recalculation",
        "geotiff_bands": 7,
        "visual_inspection_in_word": "pending",
    }


def generate(directory: Path) -> Path:
    """Create a fresh output directory from public invented canonical controls."""
    packages = ("pmp-toolkit", "python-docx", "matplotlib", "numpy", "shapely", "pyproj", "pyogrio", "rasterio")
    try:
        versions = {package: version(package) for package in packages}
        from shapely.geometry import Polygon, box

        from pmp_toolkit.gis.catchments import resolve_geometry
    except (ImportError, PackageNotFoundError) as error:
        raise RuntimeError("Install the development dependencies or pmp-toolkit[reports,plots,gis]") from error
    directory = directory.resolve()
    if not directory.parent.is_dir():
        raise ValueError("The output directory's parent must already exist")
    directory.mkdir()
    with tempfile.TemporaryDirectory(prefix="pmp-spatial-preview-") as temporary:
        work = Path(temporary)
        staged = work / "staged"
        stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
        index, bundle = make_pack(staged, work)
        trusted = TrustedIndex(index, file_digest(index)["sha256"])
        install_pack(trusted, bundle, work / "installed")
        dda = load_dda(Registry(work / "installed", trusted, allow_synthetic=True))
        pack_index = json.loads(index.read_text(encoding="utf-8"))
        _write(directory, "synthetic-pack-index.json", index.read_bytes())

        x, y = 500_000, 5_800_000
        outer = box(x - 1500, y - 750, x + 1500, y + 750)
        hole = box(x - 500, y - 500, x + 500, y + 500)
        polygon = Polygon(outer.exterior.coords, [hole.exterior.coords])
        parent = resolve_geometry(polygon, _CRS)
        inputs = GsdmInput(
            parent.area_km2,
            3600,
            21600,
            "Invented planar geometry with a square hole",
            "Invented duration eligibility for layout only",
            Moisture(0.8, "Invented manual factor"),
            Elevation(1, "Invented manual factor"),
        )
        template = SpatialTemplate(
            (
                TemplateEllipse("inner-empty", box(-500, -500, 500, 500), 1),
                TemplateEllipse("middle", box(-1000, -1000, 1000, 1000), 4),
                TemplateEllipse("outer", box(-2000, -2000, 2000, 2000), 16),
            ),
            "Invented square contours from existing synthetic controls, not source ellipses",
        )
        table = Table2Depths(
            3600,
            (Table2Row("inner-empty", (RawDepth("combined", 300),)),),
            "Invented Table 2 control; empty inner ring does not use a depth",
        )
        spatial = calculate_spatial(
            parent,
            template,
            Placement(x, y, 0, "Synthetic fixed placement", _CRS),
            calculate_gsdm(inputs, dda),
            dda,
            table,
            scaling=SpatialScaling(climate_factor=1.2, climate_evidence="Invented +20% scenario for layout only"),
        )
        children = (
            ("west", resolve_geometry(polygon.intersection(box(x - 2000, y - 1000, x, y + 1000)), _CRS)),
            ("east", resolve_geometry(polygon.intersection(box(x, y - 1000, x + 2000, y + 1000)), _CRS)),
        )
        subareas = aggregate_subareas(spatial, children)
        report = gsdm_spatial_report_data(spatial, event_reference=_EVENT, subareas=subareas)
        grid = gsdm_grid_report_data(
            grid_rainfall(spatial, GridSpec(x - 2000, y + 1500, 500, 500, 8, 6, _CRS)),
            spatial,
            event_reference=_EVENT,
        )

    diagnostic = Diagnostic("synthetic_layout_only", Severity.WARNING, _NOTE)
    assessment = AssessmentResult(
        AssessmentRequest(GeometryCatchment(polygon.wkt, _CRS), methods=(Method.GSDM,), durations_s=(3600,)),
        (
            MethodCaseResult(
                "synthetic-layout",
                Method.GSDM,
                Season(SeasonKind.ANNUAL),
                Applicability.APPLICABLE,
                Availability.READY,
                CalculationStatus.COMPUTED,
                ReviewStatus.REVIEW_REQUIRED,
                depths=(spatial.estimate.depth,),
                resources=spatial.resources,
                diagnostics=(diagnostic,),
            ),
        ),
        version("pmp-toolkit"),
        (diagnostic,),
    )
    baseline = replace(assessment_report_data(assessment), title="Synthetic GSDM spatial layout specimen")
    ring_figure = gsdm_spatial_figure(spatial, event_reference=_EVENT)
    ring_figure.axes[0].set_title("Synthetic raw ring depths\nEmpty inner ring and catchment hole retained")
    grid_figure = gsdm_grid_figure(grid, field="full_cell_gross_depth_mm")
    grid_figure.axes[0].set_title("Synthetic scenario full-cell equivalent\nCanonical array without further scaling")
    figures = (
        _save_figure(
            directory, "rings", ring_figure, "Invented raw ring depths and square contours; no engineering acceptance"
        ),
        _save_figure(
            directory, "grid", grid_figure, "Invented scenario grid; NoData and partial-cell interpretation retained"
        ),
    )
    _write(
        directory, "spatial.docx", render_docx(baseline, appendices=(report.appendix, grid.appendix), figures=figures)
    )
    for name, contents in (
        ("assessment.json", result_to_json(assessment)),
        ("assessment-depths.csv", baseline.depths_csv),
        ("spatial-manifest.json", report.manifest_json),
        ("rings.csv", report.rings_csv),
        ("subareas.csv", report.subareas_csv),
        ("grid-manifest.json", grid.manifest_json),
        ("grid-cells.csv", grid.cells_csv),
    ):
        _write(directory, name, contents)
    write_gsdm_geotiff(grid, directory / "rainfall.tif")
    write_gsdm_geopackage(spatial, directory / "spatial.gpkg", event_reference=_EVENT)
    verification = _verify_outputs(directory, spatial, grid)
    _write(directory, "READ_ME.txt", _NOTE + "\n\nOpen spatial.docx in Microsoft Word for visual inspection.\n")
    inventory = {
        "schema_version": 1,
        "kind": "synthetic_spatial_report_specimen",
        "synthetic": True,
        "engineering_accepted": False,
        "note": _NOTE,
        "event_reference": _EVENT,
        "source_revision": _source_revision(),
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "python_version": platform.python_version(),
        "package_versions": versions,
        "synthetic_pack_index": pack_index,
        "verification": verification,
        "format_note": "Hashes identify this generation; DOCX/GIS package metadata can differ on regeneration.",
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
    parser.add_argument("output_directory", type=Path, help="new directory for the synthetic Word and GIS specimen")
    args = parser.parse_args()
    try:
        output = generate(args.output_directory)
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f"Spatial preview generation failed: {error}\n")
    print(f"Synthetic spatial DOCX/GIS specimen written to {output}; Word visual inspection remains pending.")


if __name__ == "__main__":
    main()
