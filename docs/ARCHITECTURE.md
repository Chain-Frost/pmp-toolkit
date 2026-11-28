# Proposed architecture

The software is a standalone Python package, distribution `pmp-toolkit`, import `pmp_toolkit`, CLI `pmp-toolkit`. No GUI in initial scope. Python 3.11–3.14 target subject to dependency compatibility; use modern built-in type annotations valid on 3.11. Separate pure numerical code from optional geospatial/reporting dependencies and third-party data.

## Pipeline
1. Validate and normalise polygon/point+area/manual/batch input; retain CRS, IDs, provenance and user overrides. Accept explicit projected coordinates and Python geometry. Geometry validity, holes, multipart, coverage and area checks are mandatory.
2. Characterise catchment and intersect approved method zones. Area from geodesic or appropriate equal-area calculation (e.g. GDA2020 Australian Albers); local metric projection for terrain and geometry. For point+area, use point sampling or explicitly requested approximate footprint; label screening and record assumption. Do not treat outlet as centroid.
3. Determine every applicable method, duration, zone and season. Return applicable, unsupported, missing-data and review-required cases separately. Transition zones need multiple methods and downstream flood assessment, not a maximum-rainfall shortcut.
4. Obtain approved raw DDA tables and catchment factors; calculate each method independently. Keep full precision, published preliminary rounding, proposed envelope and adopted values distinct.
5. Generate admitted temporal and spatial distributions and mass-conserving gross rainfall. Do not apply ARR ARF to already areal PMP or losses. Do not infer PMF or notional AEP.
6. Export deterministic audit reports, CSV/JSON, optional GeoPackage/GeoTIFF and model adapters. NetCDF is optional and subject to interoperability checks.

## Original source files

Read the original BoM file tree directly from an explicit data root; support authorised local copies and, where redistribution rights are confirmed, intact third-party files in a separate reference bundle. Keep original filenames, formats, notices and hashes. XLS readers must not save workbooks; ASCII grids and GIS sidecars are read-only; safe archive extraction preserves member bytes. No mandatory reformatting or derived data publication. Any optional local acceleration cache is separate from immutable sources, explicitly qualified and subject to rights. Outputs go to a separate directory. See [source policy](SOURCES.md). A PDF-only DDA curve still needs manual readings or an independently qualified numerical lookup representation; do not imply that PDF storage alone enables automatic calculation.

## Modules
```text
src/pmp_toolkit/
  core/           # request/result schemas, units, validation, provenance
  inputs/         # vector, coordinates, manual, batch
  datasets/       # registry, manifests, importers, cache
  gis/            # area, CRS, grids, coverage, terrain, zones
  methods/        # selection, gsdm/, gtsmr/, future gsam/ and wctas/
  rainfall/       # envelope, temporal, spatial, seasonal, climate
  workflows/      # assessment, comparison, batch
  exports/        # CSV, JSON, GIS, PyRORB and TUFLOW
  reporting/      # worksheets, plots, maps
  cli.py
tests/{unit,integration,regression,reference_cases,fixtures}/
docs/
examples/
```

## Scientific boundaries
GSDM: Section 4 of BoM 2003 describes terrain-weighted DDA depth multiplied by moisture and elevation adjustments. Durations <=1 h share terrain values. Point-to-1 km² interpolation and log-depth/linear-duration interpolation are source-specific. 3–6 h geographic limits, area limits and southern seasonal restrictions must be qualified. Terrain classification uses 50 m relief within 400 m and 20 km influence of generally rough terrain; "common" is not an exact DEM threshold. Automated roughness is a reviewable candidate with manual override.

GTSMR: Sections 2–4 of 2003/2005 guidebook describe zone-specific raw depth × MAF × DAF × TAF; annual EPW/120 mm, SW WA winter EPW/82.30 mm; GSDM can use EPW/104.5 mm per §2.6. Do not silently substitute factors. Preserve official grid-point averaging and qualify any area-weighted variant. Standard 24,36,48,72,96,120 h where applicable; 12 h requires a qualified envelope. The envelope is a new numerical candidate, not a prescribed BoM algorithm; preserve GSDM anchors, monotonicity, lower bounds, and 24 h priority. Flag departures and require explicit adoption. GSDM uses its official elliptical template and annular volumes; GTSMR uses TAF ratios with consistent averaging. Temporal pattern selection follows standard areas, source seasons and limitations; SW WA has no AVM. Record alternate 12 h distributions.

GSAM is an independent future extension, not derived from GTSMR constants. Use its own authoritative guide and data. Resolve boundary inconsistencies and source errata in WP01. Climate scaling and notional probabilities require independent current ARR source/baseline qualification; no default climate uplift.

## Interface proposals
```text
pmp-toolkit data status
pmp-toolkit data import --source PATH --data-root PATH
pmp-toolkit inspect --catchment FILE --layer LAYER
pmp-toolkit calculate --latitude LAT --longitude LON --area-km2 A --mode screening
pmp-toolkit calculate --config CONFIG --output DIR
pmp-toolkit batch --config CONFIG
pmp-toolkit storm --config CONFIG
pmp-toolkit export --format FORMAT
pmp-toolkit verify
```
These are proposed interfaces, not working commands. Prefer immutable typed request/result records. Results include method, zone, season, duration, all factors and their source IDs, approximation flags, review state, diagnostics and dataset checksums. Use optional NumPy/SciPy, Shapely/PyProj/GeoPandas/Pyogrio/Rasterio, Pandas, Xarray and Matplotlib as appropriate; assess dependency licences and Windows wheels before adoption. Manual path should not require GDAL. Offline by default.

Outputs: pmp_depths.csv, catchment_parameters.csv, manifest.json, temporal_patterns.csv, depth_duration.svg, assessment.html, optional spatial_rainfall.tif, catchment_parameters.gpkg, rainfall.nc and model-specific outputs. Source restrictions apply to every output. Model-format logic should reuse PyRORB canonical codecs where possible.

