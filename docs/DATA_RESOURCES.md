# Numerical reference resources

Status: design only. Owner decision: one-time conversion of relevant charts and tables into reusable numerical data, intended to ship with the public Python library subject to source rights and independent scientific qualification. No numerical resources are admitted yet.

## Canonical layout (proposed)
```text
src/pmp_toolkit/data/
  manifest.json
  THIRD_PARTY_NOTICES.md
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
tools/prepare_reference_data/   # development-only reproducible extraction
tests/reference_cases/
```
GSAM follows the same convention later. Geographic zone boundaries, moisture and topographic fields are spatial resources, not arbitrary dictionaries of grid points. GSDM Figures 2 and 3 require spatial source qualification if used as numerical layers; prefer official zone geometry and EPW inputs where applicable. Do not infer national geospatial fields by crude chart tracing.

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
| GTSMR Appendix C and zone files | EPW, DAF, TAF and zones | External geospatial providers; preserve native cell centres, NoData and CRS; no mandatory JSON or raster conversion |

## Resource contract
Use UTF-8 JSON with deterministic serialisation, stable dataset IDs, versioned schema, units, explicit axis arrays and values, domain/missing-data semantics, provenance ID and hash. Prefer ordered numeric arrays for curves and tables, explicit category keys, and stable record IDs for storm patterns. Python readers return typed, immutable validated objects or dictionaries. Avoid JSON object keys that encode floating-point coordinates and duplicate representations of the same data. No fabricated values, hidden rounding or unsupported extrapolation. Keep source precision and uncertainty distinct from calculation precision. A manifest binds each resource to an approved original file hash, source page/figure/table or workbook/sheet/cell locator, extraction procedure/version, interpolation specification, uncertainty/precision, applicable rights/attribution, independent review and resource SHA-256. Record source corrections as explicit version changes, not silent replacements.

## Workflow and acceptance
1. Inventory and hash originals; read exact edition and errata. Keep original bytes unchanged.
2. Prefer original machine-readable data; otherwise independently digitise using calibrated linear/log axes and documented anchor sampling. Exact table transcriptions preserve values, units, missing entries and categories. Distinguish chart-read values from exact transcriptions.
3. Review per-item rights for reproduction, conversion/adaptation and public redistribution separately; check acquisition terms, applicable Commonwealth/BoM notices and any permission. A public numerical file is not automatically authorised by the PDF's distribution condition. Record defensible legal basis for numerical facts independently of protected expression or compilation; ask BoM if uncertain. Hold unresolved resources outside public history/CI/wheel. If needed use the identical external JSON schema locally.
4. Compare entire tables to original and use independently read curve anchors (including withheld intermediate areas, endpoints, point values, terrain/duration boundaries). Predeclare error thresholds in source precision and assess resulting rounded PMP depths. Resolve discrepancies before acceptance. Do not treat interpolation error as zero or reverse-engineer unsupported values.
5. Verify deterministic regeneration, JSON schema/domain validation, resource hashes, attribution, package and installed-wheel lookup. Test no runtime chart interpretation, XLS conversion, original PDF access or network for bundled data; test explicit external providers and missing data rejection. Retain development-only extraction tooling and permitted synthetic fixtures.
6. Integrate each resource with its dependent method and separately review engineering outputs. Do not release until both scientific and redistribution admission are satisfied.

The runtime library must work from a known, reproducible resource version. Normal lookups interpolate only as admitted by the method. Updating a source requires a reviewed new version with traceable differences; no automatic refresh or silent numerical change.
