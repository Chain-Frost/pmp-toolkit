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
| coastal_summer.xls | Coastal summer / annual source naming | 24, 36, 48, 72, 96, 120 | 120 |
| inland_summer.xls | Inland annual | 24, 36, 48, 72, 96 | 120 |
| swwa_winter.xls | SW WA winter (May–September) | 24, 36, 48, 72, 96 | 82.30 |

The September 2005 guidebook refers to annual filenames. The held
September 2005 CD labels the corresponding coastal and inland files
`*_summer.xls` and the companion plots `*_summer.pdf`.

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
  "interpolation": "log-area",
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
not prescribe a numerical interpolation axis. The
[owner-directed working policy](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7253075667)
selects linear depth against log10(area) for new candidate profiles and
routine diagnostic replay. Historical exact-only profiles and the explicit
linear-area alternative remain supported; no implicit policy substitution.
For adjacent available source nodes (A1, D1) and (A2, D2), at area A within
the bracket, D(A) = D1 + (D2 - D1) * log(A/A1) / log(A2/A1).
Exact source nodes are unchanged. The existing runtime implements the
policy; the preparation-only [Datapack PR #6](https://github.com/Chain-Frost/pmp-datapack/pull/6)
provides a source-preserving way to prepare new log-area payloads. This
is not a BoM-prescribed algorithm or independent engineering acceptance.
Proceed with candidate testing while #20 reviews engineering qualification.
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
owner adopted GDA94 (EPSG:4283) as the working source CRS on
[29 November 2026](https://github.com/Chain-Frost/pmp-toolkit/issues/27#issuecomment-7242712454).
This is assignment only, not evidence of the original publisher datum.
Use new versioned GDA94-tagged native raster copies and assign GDA94 to
unreferenced original control polygons; retain numeric coordinates,
values and masks. Do not transform the originals or relabel ordinary user
geometry with a different known CRS. The method is CRS-independent and the
provider requires geometry, raster and manifest CRS to agree.
Compose explicit `gtsmr` and `spatial` profiles at the same immutable pack
version using a compatible decoder-inclusive build and trusted indices.
Use current integrated Toolkit for new acceptance tests; record actual
commit, installed version and wheel SHA-256 as run evidence, not permanent
compatibility restrictions.
The provider refuses partial/no-point/NoData coverage; the engine checks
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

## Targeted local validation

All 1,536 exact depth nodes survived serialization from the reviewed
private staging and passed both the Datapack validator and installed
Toolkit decoder. The coastal 24-hour increase survives. Both worked
example areas require interpolation.

The companion BoM PDFs use a logarithmic area axis. At the quarter,
midpoint and three-quarter positions on that axis in every workbook
bracket, the maximum residuals against the PDF curve centre lines were
0.715 mm for log-area and 7.720 mm for linear-area across 4,560
comparisons. At the worked example areas, the maximum absolute raw-depth
residuals against the worksheets were 0.821 mm for log-area and 2.713 mm
for linear-area. These checks favor log-area interpolation between the
original nodes. The working decision above selects log-area for candidate
replay; independent #20 engineering review remains separate.

Using the log-area candidate and published factors, the installed engine
matched 16 of 17 preliminary rounding rows, including all 11 rows for B.
Catchment A at 72 hours is sensitive to factor precision and the assumed
polygon datum. Both publisher control polygons lack a declared datum.
The four Float64 TIFFs were sampled under four explicit datum assumptions
for conditional replay. These historical results remain conditional; apply
the subsequently adopted GDA94 assignment to new copies and repeat only the
affected spatial comparison with the new pinned profiles. The earlier
EPSG:4326 encoding and receipts remain unchanged; no repeat of the full
source extraction or Float64 conversion is required.
The corrected B winter EPW is 45.79 mm in the worksheet and BoM erratum. The obsolete 46.38 mm persists in §5.2(v).
The 36-hour winter final estimate remains 10 mm below the printed
preliminary estimate. Final depth and 12-hour validation belong to #11.

The private replay used the installed calculation API and independent
native-centre sampling with the prepared rasters. The installed provider
and profile workflow was exercised with synthetic resources. Real-pack
installation and provider replay use compatible builds and authorised-local
profiles from #6/#27. The old exact-only receipt remains valid historical
evidence, not a restriction on new candidate testing. The separate exact-head
synthetic GDA94 test composes the two profiles, verifies the selected
resource identities and native means for both seasons, refuses a mismatched
geometry CRS and exact-only off-node lookup, and exercises candidate log-area
lookup with invented values only. #20 owns independent scientific
acceptance and #3 owns public redistribution admission.

Run Ruff, strict Pyright, pytest and wheel/sdist smoke using repository
policy. Tests use invented numbers only.
