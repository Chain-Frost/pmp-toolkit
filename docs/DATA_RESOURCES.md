# Numerical reference resources

Status: design only. Owner decision: convert ALL required BoM reference inputs once into efficient, validated numerical or spatial resources. End users must not need original BoM PDFs, XLS/XLSX, ASC, shapefiles, source archives or development extraction tools. Public distribution of prepared assets is intended, subject to item-specific source rights and independent scientific qualification. No resources are admitted yet.

## Canonical layout (proposed)

The separate datapack project (#28) is the canonical data authority. The following is a proposed repository and artifact layout, subject to the shared schema/provider contract in #4/#6.

```text
hydrology-datapack/
  manifest.json
  THIRD_PARTY_NOTICES.md
  notices/
  provenance/
  schemas/
  data/
    gsdm/
      dda_curves.json
      temporal_cumulative.json
      spatial_ellipse_template.json
      ellipse_depths.json
      monthly_moisture.json
    gtsmr/
      depth_area.json
      temporal_standard_areas.json
      temporal_patterns.json
    spatial/
      gsdm_duration_zones.gpkg
      gsdm_moisture_contours.gpkg
      pmp_method_zones.gpkg
  tools/prepare_reference_data/
  tests/
  docs/
# Versioned GitHub Release assets: prepared bundles, epw_annual.tif,
# epw_winter.tif, daf.tif, taf.tif, manifest and SHA256SUMS/notices.
# Toolkit may bundle pinned compact resources reproducibly; no duplicate authority.
```
GSAM follows the same convention later. Geographic zone boundaries, moisture and topographic fields are spatial resources, not arbitrary dictionaries of grid points. GSDM Figures 2 and 3 and GTSMR Figure 1.1 are candidates for spatial preparation under WP04b (#25). Prefer official zone geometry and EPW inputs where applicable; qualify PDF-derived data separately. Do not infer national geospatial fields by crude chart tracing.

## Conversion inventory
| Method / source | Resource | Preparation |
|---|---|---|
| GSDM June 2003 Figure 4 | DDA curves by terrain/duration and point depths | Prefer official numeric source; otherwise high-resolution/vector extraction or calibrated digitisation; validate independent readings |
| GSDM Table 1 | Cumulative temporal distribution | Transcribe published time and rainfall percentages; verify all entries and endpoints |
| GSDM Figure 6, Table 2 | Ellipse template and enclosed-area mean depths | Qualify template geometry at correct scale; transcribe table separately; do not replace template with invented ellipses |
| GSDM Figure 7 | Monthly moisture adjustments | Digitise applicable published curve only; record supported months and area/latitude eligibility |
| GTSMR 2005 §2.2 source workbooks | Raw depth-area tables for coastal, inland and SW WA winter | Import original XLS values once; verify units, sheets, zones, duration and area axes |
| GTSMR Table 4.1 and Appendix B | Standard pattern area selection and file mapping | Transcribe verified selection intervals; resolve exact ties and filename anomalies against actual data |
| GTSMR source AVM / individual storm workbooks | Temporal patterns | Convert once; preserve storm identity, zone, standard area, duration, time step, fraction/depth convention and availability |
| GTSMR Appendix D | Historical storm depth/PMP percentages | Optional supporting reference metadata; do not misinterpret as rainfall fractions or temporal patterns |
| GSDM Figures 2, 3 | Duration-limit polygons, MAF isolines / qualified field | Prefer official GIS; otherwise georeference, digitise and independently qualify |
| GTSMR Figure 1.1 and supplementary maps | Method, seasonal and transition-zone polygons | Prefer official zones_all.shp; otherwise qualified PDF conversion |
| GTSMR Appendix C: epw_annual.asc, epw_winter.asc, daf.asc, taf.asc | EPW, DAF, TAF GeoTIFF or qualified binary grids | One-time lossless preparation preserving source values, cell centres, mask, orientation and CRS; WP04c (#27) |
| Original BoM zone shapefiles | GeoPackage | One-time conversion preserving feature geometry, attributes, overlaps and CRS; verify independently |

## PDF map to GIS preparation (WP04b / #25)
1. Inventory relevant maps, source edition, scale, extent, coordinate graticule, legend, known projection/datum and official digital alternatives. Acquire official vector/raster assets first and compare to source maps. Do not replace them with a less accurate reconstruction just to standardise formats.
2. For PDF-only maps, extract vector paths where available or render a sufficiently high-resolution image. Fit a documented georeferencing transformation using independent, well-distributed identifiable control points; reserve holdout controls, report residuals in relevant units, and record projection uncertainty. Do not assign a CRS from appearance. If the source lacks sufficient geographic controls, mark it unqualified for automatic geographic lookup.
3. Digitise polygons and isolines with source-faithful topology/attributes. Preserve shared boundaries, genuine overlapping method/season/transition zones, holes, multipart features and uncovered areas; never force mutually exclusive polygons if the method permits overlap. Validate geometry and topology. Use a stable layer/field schema in GeoPackage; store source uncertainty, edition and provenance IDs. If a contour field is reconstructed, qualify the interpolation, resolution, valid domain, uncertainty and NoData separately before creating a GeoTIFF; do not claim it reproduces official grid values. Prefer the official EPW grid for moisture where applicable. GSDM Fig. 6 is a scaled storm geometry template, not a geographic map: use local metre coordinates and retain official dimensions; rotate/place at runtime using the qualified template, not PDF interpretation.
4. Independently review overlay alignment against source and known geographic landmarks/controls, boundary test points and polygon intersections. Predeclare map-scale-appropriate positional and attribute tolerances; preserve the uncertainty band for automatic selection. Check GSDM intermediate zone duration interpolation separately against source guidance. Flag near-boundary, ambiguous and outside-coverage requests, and provide explicit reviewable overrides. Never present a digitised map as a precise surveyed boundary or an original BoM digital layer.
5. Version each GIS resource with source and output hashes, layer/schema/CRS, georeferencing controls and holdouts, extraction method/tool versions, positional error, source scale, interpolation (if relevant), review and source-rights disposition. Retain reproducible scripts or documented manual digitisation/edit history. Track compact cleared resources in the datapack repository and include them in versioned prepared artifacts; optionally bundle pinned copies in the Toolkit wheel. Large rasters remain release assets. Use identical provider contracts for prepared resources derived from original GIS assets or PDF maps; no runtime original GIS source dependency. Public distribution of derived GIS is separately cleared under WP01; retain original notices and do not relicense the source material under SUL.

## National raster conversion and distribution (WP04c / #27)

GTSMR Appendix C identifies annual and winter EPW, DAF and TAF grids, native 0.005 degree spacing, 9605 columns, 6805 rows, -9999 NoData, NW-first row order and approximate geographic bounds. Verify actual original headers and source metadata, including datum/CRS, rather than assuming the guide specifies a complete CRS. The four ASCII files are approximately 1.73 GB in aggregate according to the guide. Do not put ASCII grids or enormous Python dictionaries into the wheel or Git history.

Convert once with reproducible development-only tooling to losslessly compressed, tiled GeoTIFF (prefer a tiled/cloud-optimised layout if verified), or another binary format if measured to be superior. Preserve every parsed source value at declared precision (float64 default unless a smaller exact encoding is demonstrated), native grid centres, orientation, extent, cell size, NoData mask and evidenced CRS. No interpolation, resampling, rounding or filling. Native-resolution window reads must use original values; any overviews are for visualisation only unless separately qualified for calculation. Independently compare the full arrays and masks, verify header/alignment, coordinate-to-cell mapping, edge/NoData cases, and original-vs-prepared catchment averages. Benchmark disk size, windowed I/O, memory and Windows/Linux installed use; document chosen format and trade-offs.

Small cleared resources are tracked in ordinary Git in the separate canonical datapack repository. Large prepared rasters and downloadable bundles are distributed as versioned GitHub Release assets rather than Git history; do not enable Git LFS initially. Measure asset sizes and current provider limits, and split/group artifacts without changing numerical values if necessary. Toolkit may reproducibly bundle small resources from a pinned datapack version, never maintain independent copies. Each pack includes an independently versioned release identifier, resource/profile IDs, file names, byte sizes, SHA-256, source provenance, notices, compatible library/schema versions and installation instructions. #28 owns distribution/packaging; #6 owns runtime provider and installer. Validate a pinned manifest and checksums, use safe extraction with traversal/symlink/resource-limit controls, stage and activate atomically, reject incompatible or partial installations and retain versions for replay. Updates are explicit; no mutable latest reference during calculation. Never overwrite a released version. Install from a prepared artifact, not raw BoM files; pin/check its version and checksums, fail on missing/mismatched assets. No network during calculations. External providers may point to an already prepared local resource directory for authorised restricted assets; never parse original BoM formats in calculation code. The source-preparation tools stay in the datapack development tree. No data pack publishing until rights are established and owner approval obtained.

## Resource contract
Use UTF-8 JSON with deterministic serialisation, stable dataset IDs, versioned schema, units, explicit axis arrays and values, domain/missing-data semantics, provenance ID and hash. Prefer ordered numeric arrays for curves and tables, explicit category keys, and stable record IDs for storm patterns. Python readers return typed, immutable validated objects or dictionaries. Avoid JSON object keys that encode floating-point coordinates and duplicate representations of the same data. No fabricated values, hidden rounding or unsupported extrapolation. Keep source precision and uncertainty distinct from calculation precision. JSON/GIS/raster metadata and the accompanying source notice register are mandatory. See [DATA_NOTICES.md](DATA_NOTICES.md). A manifest binds each resource to an approved original file hash, source page/figure/table or workbook/sheet/cell locator, extraction procedure/version, interpolation specification, uncertainty/precision, applicable rights/attribution, independent review and resource SHA-256. Record source corrections as explicit version changes, not silent replacements.

## Workflow and acceptance
1. Inventory and hash originals; read exact edition and errata. Keep original bytes unchanged.
2. Prefer original machine-readable data; otherwise independently digitise using calibrated linear/log axes and documented anchor sampling. Exact table transcriptions preserve values, units, missing entries and categories. Distinguish chart-read values from exact transcriptions.
3. Review per-item rights for reproduction, conversion/adaptation and public redistribution separately; check acquisition terms, applicable Commonwealth/BoM notices and any permission. A public numerical file is not automatically authorised by the PDF's distribution condition. Record defensible legal basis for numerical facts independently of protected expression or compilation; ask BoM if uncertain. Hold unresolved resources outside public history/CI/wheel. If needed use the identical external prepared-resource schema locally (JSON/GIS/binary grids as applicable).
4. Compare entire tables to original and use independently read curve anchors (including withheld intermediate areas, endpoints, point values, terrain/duration boundaries). Predeclare error thresholds in source precision and assess resulting rounded PMP depths. Resolve discrepancies before acceptance. Do not treat interpolation error as zero or reverse-engineer unsupported values.
5. Verify deterministic regeneration, JSON schema/domain validation, resource hashes, attribution, package and installed-wheel lookup. Test every advertised installed workflow with only the wheel and (if required) prepared data pack in an isolated environment, with original PDF/XLS/ASC/shapefile/archive files absent, preparation-only dependencies absent and network disabled. Test explicit prepared-resource providers and missing/incompatible data rejection. Verify the manifest and notices ship in all distributions and are accessible through the public API/CLI. Retain development-only extraction tooling and permitted synthetic fixtures.
6. Integrate each resource with its dependent method and separately review engineering outputs. Do not release until both scientific and redistribution admission are satisfied.

The runtime library must work from a known, reproducible resource version. Normal lookups interpolate only as admitted by the method. Updating a source or spatial resource requires a reviewed new version with traceable differences; no automatic refresh or silent numerical change.
