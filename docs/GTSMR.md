# GTSMR preliminary depth engine (WP08 / #10)

Implementation follows BoM, *Guidebook to the Estimation of Probable Maximum
Precipitation: Generalised Tropical Storm Method*, September 2005, Table 1.1,
sections 2.1–2.4 and Appendix C; HRS8 (2003), sections 4.1–4.2.
[Official catalogue](https://www.bom.gov.au/water/designRainfalls/) ·
[Guidebook correction](https://www.bom.gov.au/water/designRainfalls/pmp/gtsmr_cd.shtml).
No official numerical source table, private fixture or raster is committed.

## Domain

| Prepared source table | Accepted resolved case | Raw durations (hours) | EPW divisor (mm) |
| --- | --- | --- | --- |
| coastal_annual.xls | Coastal summer / annual source naming | 24, 36, 48, 72, 96, 120 | 120 |
| inland_annual.xls | Inland annual | 24, 36, 48, 72, 96 | 120 |
| swwa_winter.xls | SW WA winter (May–September) | 24, 36, 48, 72, 96 | 82.30 |

Area is 1–150,000 km² inclusive, further restricted by each source axis.
Coastal annual and summer refer to the same distributed table, not an
independently qualified coastal winter estimate; use both applicable
coastal and SW WA cases where applicable. Coastal winter outside SW WA
requires special BoM material and is not supported. Geography, mixed-zone
policy and transitions remain #7. No extrapolation, duration interpolation,
12-hour raw estimate or point estimate. The final envelope and adoption
remain separate work; the preliminary result never populates those stages.

## Prepared numerical contract (proposal for #24/#6)

Resource IDs: `gtsmr.depth-area.coastal-annual`,
`gtsmr.depth-area.inland-annual`, `gtsmr.depth-area.swwa-winter`.
All use `gtsmr.depth-area-v1`, proposed profile `gtsmr`. Each payload:
```json
{
  "table_kind": "inland-annual",
  "interpolation": "exact-only",
  "policy_evidence": "review locator for this source edition and interpolation",
  "curves": [
    {
      "duration_s": 86400,
      "samples": [
        {"area_km2": 1, "depth_mm": 200, "missing_reason": null},
        {"area_km2": 100, "depth_mm": 100, "missing_reason": null}
      ]
    }
  ]
}
```
This invented excerpt is intentionally incomplete: supply every listed
standard duration in ascending order. Preserve source area/depth precision,
ordered distinct nodes and source anomalies. A missing depth is null with
a nonblank reason; no bridging across a missing bracket. No smoothing,
fitting or monotonicisation of the reported coastal depth-area increase.
An increasing source segment is retained and flagged per requested
duration; lookup records the two actual source nodes.

Section 2.2 allows reading curves or extracting workbook values, but does
not prescribe a numerical interpolation axis. Exact-only is the conservative
proposed initial policy. Explicit linear-depth/linear-area and
linear-depth/log10-area candidates are implemented, selected by the payload
policy with an evidence locator; neither is represented as a BoM-prescribed
algorithm. #24/#20 must compare against independently read source curves
and both worked examples before admitting a non-exact policy. Do not
label a candidate as qualified solely because the decoder accepts it.
The registry validates pinned manifest/source/rights identity; the method
validates the payload and refuses mismatched table kind. No implicit latest
resource, original workbook, chart or fallback.

## Factor and result API

`calculate_preliminary` is a pure function for explicit typed data and
factors; direct construction does not establish source admission or
geographic applicability. `load_table` calls the WP04 typed JSON provider.
`calculate_with_manual_factors` uses the pinned table and explicit EPW,
DAF and TAF values with individual evidence and a mandatory manual reason.
`calculate_from_registry` uses the proposed Datapack #4 grid IDs:
`bom.epw.annual`, `bom.gtsmr.epw.winter`, `bom.gtsmr.daf`,
`bom.gtsmr.taf`, schema `bom.native-grid-v1`. The caller supplies
validated area and polygon WKT already in the native raster CRS. The
provider refuses partial/no-point/NoData coverage; the engine checks
units, Float64 storage and grid alignment/centre counts across factors.
No resampling or point fallback. Preserve every native mean record
(including geometry fingerprint, centre count, coverage, actual aggregation
and resource identity), table reference, EPW season/divisor, DAF/TAF,
source bracket and policy locator. No arbitrary factor default.

EPW > 0; MAF in [0.4,1.1], DAF in [0.7,1], TAF in [1,2] as
printed on Worksheet 2 (Figures 5.3 and 5.8; see also HRS8 and guidebook
glossary). The engine conservatively refuses values beyond these worksheet
ranges, with no clipping or tolerance-based adjustment; out-of-range source
values require review.
Preliminary unrounded depth = raw × (EPW/divisor) × DAF × TAF.
No intermediate rounding; nearest 10 mm on the adjusted binary64 value,
with exact halfway ties upward as an explicit implementation decision
pending worked-example review. Return common `DepthEstimate` with distinct
raw, adjusted and preliminary-rounded values. Never infer final/adopted
depths from these values. The workflow must establish applicability,
record review status and propagate the resource and factor trace into the
assessment/report; no new common-schema version is introduced here.

## Remaining acceptance

- #24: agree payload IDs/shape, serialize the already privately staged
  official workbook samples, validate source parity and missing/edge
  policy; do not repeat the completed source extraction. Confirm
  interpolation against independent graph/worksheet controls and preserve
  the published coastal increase.
- #27/#6: use the already converted four Float64 native rasters with
  qualified source/profile, exact version and rights. Toolkit current
  development version is synthetic-only; no weakening of this gate.
- #20/#10: independently replay guidebook A and B using verified local
  tables, polygon CRS and native grid means; retain published-precision
  differences and reconcile corrected B winter moisture using the May
  2004 erratum incorporated in September 2005. Compare preliminary
  columns, not the separate final enveloped depths. Note the residual
  inconsistency in §5.2(v) of the September 2005 reprint: its prose says
  46.38 mm winter EPW, whereas the formula, corrected worksheet and BoM
  erratum use 45.79 mm. Use the erratum and worksheet, not the obsolete
  prose; do not substitute the published rounded MAF for computed precision.
  Final depth/12-hour
  validation belongs to the envelope work. Confirm rounding ties,
  interpolation and source-domain edges. Do not tune to published values.
- #3: separate authorised local use and public redistribution admission.
  No real data shipped and no engineering acceptance claimed.

Run Ruff, strict Pyright, pytest and wheel/sdist smoke using repository
policy. Tests use invented numbers only.
