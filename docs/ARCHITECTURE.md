# Architecture

The software is a standalone Python package, distribution `pmp-toolkit`, import `pmp_toolkit`, CLI `pmp-toolkit`. No GUI in initial scope. Python 3.11–3.14 target subject to dependency compatibility; use modern built-in type annotations valid on 3.11. Separate pure numerical code from optional geospatial/reporting dependencies and third-party data.

## Pipeline
1. Validate and normalise polygon/point+area/manual/batch input; retain CRS, IDs, provenance and user overrides. Accept explicit projected coordinates and Python geometry. Geometry validity, holes, multipart, coverage and area checks are mandatory.
2. Characterise catchment and intersect approved method zones. Area from geodesic or appropriate equal-area calculation (e.g. GDA2020 Australian Albers); local metric projection for terrain and geometry. For point+area, use point sampling or explicitly requested approximate footprint; label screening and record assumption. Do not treat outlet as centroid.
3. Determine every applicable method, duration, zone and season. Return applicable, unsupported, missing-data and review-required cases separately. Transition zones need multiple methods and downstream flood assessment, not a maximum-rainfall shortcut.
4. Obtain approved raw DDA tables and catchment factors; calculate each method independently. Keep full precision, published preliminary rounding, proposed envelope and adopted values distinct.
5. Generate admitted temporal and spatial distributions and mass-conserving gross rainfall. Do not apply ARR ARF to already areal PMP or losses. Do not infer PMF or notional AEP.
6. Export deterministic audit reports, CSV/JSON, optional GeoPackage/GeoTIFF and model adapters. NetCDF is optional and subject to interoperability checks.

## Immutable sources and prepared runtime resources

Use original BoM files only for development-time extraction and independent verification; do not modify them. Convert all needed inputs once: charts and tabular inputs to canonical, versioned JSON resources (typed arrays/dictionaries after loading), maps and shapefile vectors to GeoPackage, and original ASCII grids to losslessly compressed tiled GeoTIFF or an independently qualified equivalent. No runtime use of original BoM PDFs, XLS/XLSX, ASC, shapefiles, archives or extraction tooling, including as fallback. This restriction concerns BoM reference resources, not user-supplied catchment GIS or DEM formats.

The `Chain-Frost/hydrology-datapack` repository (#28) owns the canonical prepared assets, schemas, provenance, preparation and independent verification tooling. Store small cleared JSON and compact GIS assets in ordinary Git where practical; use versioned GitHub Release assets for large grids and downloadable bundles. No Git LFS initially. Toolkit owns the runtime registry, provider and installer (#6/#16), and may reproducibly bundle compact admitted resources under `src/pmp_toolkit/data/` from an exact pinned datapack version, loaded via `importlib.resources`. No manually duplicated data authority. Independently version the data pack and schema and declare compatible Toolkit versions, resource profiles, checksums and licence/disclaimer. The provider installs only prepared artifacts via explicit version pinning, safe extraction, verification and atomic activation; updates are explicit and previous versions remain available for reproducibility. No user conversion; once installed, calculations work offline. An explicit external provider accepts only the same prepared schemas (for separately authorised local-only data or installed packs); missing, incompatible or unadmitted resources fail explicitly. No silent approximation or original-format fallback. Complete data availability is a release gate for each advertised capability.

Prefer official numerical and spatial assets over chart/map digitisation. Distinguish transcription, digitisation, format conversion and reconstruction in provenance; preserve source values, mask, cell alignment and documented CRS. Do not resample or downcast solely to improve storage. Flag uncertain PDF-derived boundaries; preserve overlapping zones. The GSDM storm ellipse template uses local metric coordinates rather than national georeferencing. Every prepared resource binds its source publication/edition/figure/table/file, source and output hashes, conversion method, validation, applicable copyright/licence/disclaimer and rights disposition. Expose these via CLI/API/reports. See [resource specification](DATA_RESOURCES.md).

## Runtime modules

| Module | Responsibility |
| --- | --- |
| `core/` | Immutable contracts, JSON codecs and primitive validation |
| `data/` | Pinned registries, local installation, schemas and resource access |
| `gis/` | Catchments, source identity, vector batches and qualified spatial rules |
| `methods/` | Separate GSDM, GTSMR and GSAM engines |
| `rainfall/` | Envelopes, climate, distributions and gross model exports |
| `workflow.py` | Group duration decisions, assess each case and assemble the auditable run |
| `session.py` | Project selection, session-scoped rule reuse and independent feature assessments |
| `reporting.py` and method-specific reporting modules | Worksheet data, Word rendering, JSON projection and GIS output |
| `_publication.py` | Exclusive file publication and rollback |
| `cli.py` | Parse user inputs and emit command records |

The [session example](PRACTICAL_WORKFLOW.md#reuse-a-python-assessment-session)
uses the same batch implementation as the CLI. The distribution build includes
Python sources, the typing marker and named transport schemas. Keep the
independent archive inventory in `scripts/smoke_wheel.py` current when adding modules.
Canonical conversion tools remain in Hydrology Datapack.

## Scientific boundaries
GSDM: Section 4 of BoM 2003 describes terrain-weighted DDA depth multiplied by moisture and elevation adjustments. Durations <=1 h share terrain values. Point-to-1 km² interpolation and log-depth/linear-duration interpolation are source-specific. 3–6 h geographic limits, area limits and southern seasonal restrictions must be qualified. Terrain classification uses 50 m relief within 400 m and 20 km influence of generally rough terrain; "common" is not an exact DEM threshold. Automated roughness is a reviewable candidate with manual override.

GTSMR: Sections 2–4 of 2003/2005 guidebook describe zone-specific raw depth × MAF × DAF × TAF; annual EPW/120 mm, SW WA winter EPW/82.30 mm; GSDM can use EPW/104.5 mm per §2.6. Do not silently substitute factors. Preserve official grid-point averaging and qualify any area-weighted variant. Standard 24,36,48,72,96,120 h where applicable; 12 h requires a qualified envelope. The envelope is a new numerical candidate, not a prescribed BoM algorithm; preserve GSDM anchors, monotonicity, lower bounds, and 24 h priority. Flag departures and require explicit adoption. GSDM uses its official elliptical template and annular volumes; GTSMR uses TAF ratios with consistent averaging. Temporal pattern selection follows standard areas, source seasons and limitations; SW WA has no AVM. Record alternate 12 h distributions.

GSAM is a separately implemented and qualified ordinary preliminary extension, not derived from GTSMR constants. Use its own authoritative guide, separately pinned and admitted GSAM/vector profiles with authorised access, and independently evidenced case eligibility. See [GSAM qualification](GSAM_QUALIFICATION.md). National automatic calculation and transition/envelope/short-anchor alternatives remain unqualified or conditional. Climate scaling and notional probabilities require independent current ARR source/baseline qualification; no default climate uplift.

## Interface proposals
```text
pmp-toolkit data status
pmp-toolkit data install --version VERSION [--data-root PATH]
pmp-toolkit data install --pack PREPARED_PACK [--data-root PATH]
pmp-toolkit data verify
pmp-toolkit data update --version VERSION
pmp-toolkit data sources [--dataset ID]
pmp-toolkit inspect --catchment FILE --layer LAYER
pmp-toolkit calculate --latitude LAT --longitude LON --area-km2 A --mode screening
pmp-toolkit calculate --config CONFIG --output DIR
pmp-toolkit batch --config CONFIG
pmp-toolkit storm --config CONFIG
pmp-toolkit export --format FORMAT
pmp-toolkit verify
```
These are proposed interfaces, not working commands. Prefer immutable typed request/result records. Results include method, zone, season, duration, all factors and their source IDs, approximation flags, review state, diagnostics and dataset checksums. Use optional NumPy/SciPy, Shapely/PyProj/GeoPandas/Pyogrio/Rasterio, Pandas, Xarray and Matplotlib as appropriate; assess dependency licences and Windows wheels before adoption. Manual path should not require GDAL. Offline by default. Original source preparation belongs only in developer tooling; data install accepts prepared packs, not original BoM archives.

Outputs: pmp_depths.csv, catchment_parameters.csv, manifest.json, temporal_patterns.csv, depth_duration.svg, assessment.docx, optional spatial_rainfall.tif, catchment_parameters.gpkg, rainfall.nc and model-specific outputs. Source restrictions apply to every output. Model-format logic should reuse PyRORB canonical codecs where possible.

