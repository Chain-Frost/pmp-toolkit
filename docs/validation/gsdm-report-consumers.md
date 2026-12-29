# GSDM report consumers

This record covers spatial reporting in [PR #45](https://github.com/Chain-Frost/pmp-toolkit/pull/45).
The [combined reporting record](report-consumers.md) covers the full suite,
DOCX layout and completed Word inspection.

Accepted dependency: #44 `3eff0f362852382e529273c4e40c9c60eb290183`.
Reporting base: #45 `cd1fd631996a12ab1e1f8b23a5b0692a9a0f75ca`.
The geographic-partition correction, 396-test CI, installed 3.11/3.14 checks
and independent review remain recorded in
[the spatial acceptance receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/13#issuecomment-7258004080).
The report layer consumes those canonical objects without changing the
accepted geometry algorithm or rainfall calculations.

## Completed consumer changes

- `gsdm_reporting.py`: original typed ring/subarea/grid results, DOCX
  appendices, full-precision JSON/CSV, optional-stage and empty-ring handling,
  explicit resource/geometry/scaling/CRS provenance.
- Lossless seven-band float64 GeoTIFF preserving original grid alignment,
  CRS, numerical arrays and missing-depth semantics. No raster reprojection,
  resampling or downcast.
- GeoPackage catchment, contour and ring layers; empty rings retained as
  null geometry. Optional output CRS affects coordinates only, not physical
  areas, rainfall depths or volumes. Writers refuse overwrites.
- `gsdm_plotting.py`: editable ring and grid Figures using canonical results,
  explicit stage/CRS, retained holes and caller-controlled SVG/PNG output.
- Package allowlists and optional-dependency-free import smoke coverage.

```python
from pmp_toolkit.gsdm_reporting import (
    gsdm_grid_report_data,
    gsdm_spatial_report_data,
    write_gsdm_geopackage,
    write_gsdm_geotiff,
)
from pmp_toolkit.gsdm_plotting import gsdm_grid_figure, gsdm_spatial_figure

spatial = gsdm_spatial_report_data(result, event_reference="event-1", subareas=subareas)
grid = gsdm_grid_report_data(gridded, result, event_reference="event-1")
word_bytes = render_docx(report, appendices=(spatial.appendix, grid.appendix))
write_gsdm_geopackage(result, Path("event-1.gpkg"), event_reference="event-1", output_crs="EPSG:4283")
write_gsdm_geotiff(grid, Path("event-1.tif"))
ring_figure = gsdm_spatial_figure(result, event_reference="event-1")
grid_figure = gsdm_grid_figure(grid, field="full_cell_gross_depth_mm")
```

The grid receipt has no native parent identifier. The report requires an
explicit spatial parent, checks duration/scaling and area/volume totals, and
records that the association was supplied by the caller. Subarea receipts
have no duration field; only their recorded IDs, scaling, areas and volumes
can be checked. Matching totals do not independently prove event identity.

## Verification and integration

Twelve output tests (eight GSDM and four GTSMR) passed on Python 3.11.18,
including an independent reviewer execution; strict Pyright and Ruff passed.
GeoTIFF round trips compare every canonical array exactly; GeoPackage round
trips check both CRS choices, null empty rings and numerical attributes.
DOCX was reopened; map PNGs were visually inspected. Two Rasterio affine
deprecation warnings occurred. No private scientific qualification was rerun.

The same twelve checks passed against corrected #44 before integration,
with no skips or change to the consumed dataclass interfaces. They included
canonical ring and cell ordinates, empty rings, explicit parent association,
GeoTIFF masks, affine transform and CRS, and editable diagnostic plots.
These are the spatial checks cited in the combined record. Count them once.

The [WP15 closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/17#issuecomment-7267435326)
records the merged tree. The [Word inspection](report-consumers.md#completed-word-inspection)
addresses standard-style layout. Neither check establishes engineering adoption.
