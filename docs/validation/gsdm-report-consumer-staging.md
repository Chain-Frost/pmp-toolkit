# Conditional GSDM report consumers

This branch preserves completed WP15 consumers for integration into existing
PR #45 **after PR #44 is corrected and accepted**. It is not an accepted
integration candidate and must not be merged wholesale while it contains
the earlier spatial dependency.

Dependency: #44 `413299ebad95f44fa37a51602ae0e1cf47492e7b`.
Reporting base: #45 `cd1fd631996a12ab1e1f8b23a5b0692a9a0f75ca`.
The open geographic-partition finding belongs to #44; these output changes do
not fix or qualify that scientific geometry behavior.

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

After acceptance of #44, reconcile its final API and source with current
#45, then apply only these reporting source/tests, documentation and packaging
additions. Do not bring the obsolete #44 parent back into accepted history.
Run the bounded output tests and the final candidate's required hosted CI
and independent review. Complete Word visual inspection using the actual
standard-style report; a corporate template is optional later. No new
scientific arithmetic, engineering adoption or release is authorized here.
