# GSAM qualification (PMP2-F / PMP3-B, #19)

The October 2006 guidebook and held GSAM version 1 media support a local,
explicit candidate workflow. Rule-based calculation requires both an
applicable duration-specific rule and an explicit GSAM calculation option;
the existing national rules do not establish ordinary GSAM eligibility by
themselves. Independent case eligibility and authorised resource selection
remain required. No governing PMP decision is inferred from depth. The retained guidebook SHA-256 is
`4de45df36b7583eca6b38a81b150b8151c6d496b9b10ca088389d3d7143d04b7`.
[BoM October 2006 media guide](https://www.bom.gov.au/water/designRainfalls/pmp/gsam_cd.shtml).

## Integrated ordinary scope

[Toolkit #68](https://github.com/Chain-Frost/pmp-toolkit/pull/68) and
[Datapack #15](https://github.com/Chain-Frost/pmp-datapack/pull/15) were
merged with unchanged reviewed trees. The [independent final disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7381223373),
[installed receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7381279248)
and [post-merge receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7387629064)
establish acceptance for ordinary evidence-bound preliminary GSAM with
the retained authorised-local profiles, not final PMP adoption. The 24 h
inland Victoria control returned 590 mm on both native and manual-factor
routes; the explicit normalized partition and reopened gross exports
closed at the original relative 1e-12 criterion. The merged wheel and
sdist are byte-identical to the accepted GSAM distributions.

Ordinary mapped Inland SA/Vic and Coastal Tas/Vic cases support standard
preliminary durations through 72 h, and Inland/Coastal NSW cases through
96 h, subject to the guide's exact regional area bands and conditions.
The 1–40,000 km² range is an outer bound, not a universal eligibility rule.
The [WA transition route](WA_TRANSITION.md) preserves supported Coastal
GTSMR and blocks unqualified WA Inland GSAM. Ordinary GSAM rules omit the
WA transition from eligible regions and decision coverage, including
partial overlaps. No WA-specific numerical domain is established.
Other transition/overlap cases, final envelopes, GSDM anchors and 12 h
alternatives remain conditional; national automatic GSAM calculation
is not qualified. The [4 December owner confirmation](https://github.com/Chain-Frost/pmp-toolkit/issues/3#issuecomment-7397083620)
covers commercial use, adaptation and onward redistribution of the six
exact additional prepared resources. This supersedes the prior rights
hold without establishing a blanket publisher licence. The
[Datapack ledger](https://github.com/Chain-Frost/pmp-datapack/blob/6cfd9b77afa994aaf8951bb5d8732b84b89b579a/docs/GSAM_PREPARATION.md)
pins the previously qualified `0.1.0-local.gsam.1` profiles.
The independently reviewed public.4 supplement has separate manifests/indices.
The [exact installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962) confirms compatibility with the published dev3 wheel.
Use [GSAM data availability and installation](DATAPACK.md#install-datapack-v12) for the
complete v1.2 profile. The historical
[public.4 procedure](DATAPACK.md#gsam-supplement) requires dev3.
Neither public.3 alone nor the published bounded dev2 wheel provides
ordinary GSAM.

## Operational interpretation

| Component | Guidebook basis and candidate behaviour |
| --- | --- |
| Curves and seasons | §2.2 and the four supplied XLS files. Both summer/annual and April–May autumn run at 24, 36, 48, 72 and, where eligible, 96 h. The plots use linear depth against logarithmic area. Log-area interpolation is explicitly selectable between adjacent available nodes. A worksheet reproduction discrepancy remains. Exact nodes are the default. |
| Adjustment | §2.3 uses annual EPW / 80.80 mm and autumn EPW / 71.00 mm, each multiplied by the supplied mean modified TAF. §3 establishes that `gsam_taf.asc` is already modified. Use the two GSAM grids plus shared annual EPW. HRS4's raw-field transformation remains available for evidenced unmodified input. |
| Preliminary depths | §2.4 retains the seasonal adjusted values, their maximum and the nearest-10-mm preliminary. The candidate rounds only at the preliminary step. |
| Geographic and duration scope | Table 1.1 gives an outer ordinary range of 1–40,000 km² for the listed inland SA/Victoria/NSW and coastal Tasmania/Victoria/NSW domains, subject to regional area bands and conditions. The NSW ordinary long-duration limit is 96 h and the other listed domains stop at 72 h. The media curves include rows outside the ordinary area domain. The native method-zone geometry and existing bounded applicability qualification are reused. A region-specific independent rule review is required to extend automatic assessment. |
| Transition and overlap | §2.1.2 and corrected September 2005 GTSMR §2.1.2 pair Coastal GSAM with Coastal GTSMR in NSW, and Inland GSAM with Coastal GTSMR in WA. The guide calls for both GSAM zone estimates on the inland/coastal overlap. Keep all eligible alternatives and compare resulting PMFs after separate model runs. Table 1.1 does not supply stand-alone WA Inland duration/area limits. |
| Envelope | §2.5 calls for a reviewed curve through eligible fixed GSDM anchors, at or above rounded GSAM preliminary points, increasing with duration, with priority to the 24 h depth. Supply the read-offs explicitly. Deviations over 10 mm are reported. The 12 h read-off requires independently eligible GSDM anchors and area below 1,000 km². The resulting curve remains a review candidate. |
| Spatial | §3 applies the subarea-to-parent mean modified TAF ratio. The existing native partition and gross-depth contracts retain raw rainfall and any mismatch to physical-volume closure. Explicit normalization is a separately evidenced candidate when needed. |
| Temporal | §4.1 and Table 4.1 select the annual design AVM pattern by zone, source duration and nearest standard area. Midpoint ties select the higher area. Native 3 h increments support conservative rebinning through the existing series contract. There is no native 12 h GSAM design AVM. The guide discusses separate 24 h GSAM and short GSDM pattern alternatives and combining modelled PMFs. The existing historical-depth replay requires an explicit eligible source duration. |
| Pre-burst and climate | Pre-burst is stored by the source as antecedent increments relative to burst depth, with an independent clock. It is outside the unit-mass burst data contract. GSAM climate adjustment remains excluded. The [optional complete storm](MODEL_EXPORTS.md#automatic-gsam-pre-burst) uses a separate profile. |
| Reporting and exports | Candidate reports retain both seasonal depths, resource references and native sampling receipts. Reviewed-envelope reports use the shared depth stages. Gross model exports use the existing independently selected parent volume target and report pattern/TAF identities. |

The owner adopted EPSG:4283 metadata for the original PMP datasets.
The new autumn and TAF grids were independently verified for every
native value and mask cell. Original registration and NoData were
preserved. The annual EPW and method-zone payloads are reused from
public.3. The [previous A/B annual verification](https://github.com/Chain-Frost/pmp-toolkit/issues/27#issuecomment-7242997526)
recorded 5,434 and 1,744 centres and residuals of +0.006606 and
+0.019768 mm. The GSDM-equivalent Test B factor does not establish
general GSDM applicability.

Test A's prose in §5.1 labels the autumn divisor 80.80, while Figure 5.3
and §2.3.1 give 71.00, consistent with the reported ratio. Test B's prose
lists coastal PDF names under an inland example. Use the inland
workbooks and the source dataset names, alongside the source worksheet
as the independent printed control.

## Running a local candidate

Select the verified complete profile with its GSAM and vector resources
([data guide](DATAPACK.md#install-datapack-v12)). The
`calculate_candidate` API accepts an explicit annual GSAM request with
a coastal or inland zone, standard durations and a
`CandidateOptions.gsam_eligibility_reference` that identifies the
reviewed, duration-specific evidence for that request. Manual replay
requires independent `summer_epw_mm`, `autumn_epw_mm` and `taf`
overrides. Native replay requires polygon geometry. Use the resolved physical
catchment area for source-table lookup and extract the three native factors
once for the requested durations. If the input CRS differs from EPSG:4283,
the candidate reports an informational area-comparison notice. Users are
responsible for comparing areas in consistent coordinate systems. Select
`AreaInterpolation.LOG_AREA` explicitly to evaluate between workbook
nodes. Keep both season results and distinguish candidate, preliminary,
reviewed-envelope and adopted values in any report.

The workflow verifies each selected grid profile before and after reading
its related factors and reads one depth table for all requested durations.
An unavailable seasonal node or interpolation bracket blocks the affected
duration. The remaining supported calculations are returned as partial with
a diagnostic in seconds. If none succeeds, the case is blocked. Shared grid,
integrity and eligibility failures still prevent calculation of the case.

Supply strictly increasing GSAM depths to `adopt_envelope`. Distinct curve
read-offs may round to the same display value. Keep the original read-offs
for review and adoption. Equal proposed depths fail the GSAM constraint.
The GTSMR envelope retains its existing nondecreasing rule.

The CLI `calculate` command accepts the same explicit annual request and
`--zone coastal` or `--zone inland`, `--gsam-eligibility-reference`
and `--gsam-interpolation exact` or `log-area`. It remains a
preliminary replay with applicability not assessed.

Use `--config` to pin the installed prepared profiles and optionally
`--report-docx` to write an editable preliminary worksheet.

For a rule-based assessment, the Python `assess_with_rules` route accepts
explicit independently qualified spatial `ZoneRule` records for the
reviewed exact region, area band, zone and durations, with verified resource
identities and GSAM case options. Only applicable cases calculate depths;
the evidence reference alone is not qualification. The national
`assess` and `assess-polygon` commands preserve GSAM eligibility and
blocked cases without calculating GSAM: existing role-wide external
domains cannot express every regional area/duration band.
Do not construct a broad national or WA Inland rule from the ordinary area
bound or table coverage alone. Keep transition alternatives separate and
report unsupported specialist cases rather than extrapolating.

Use `review_gsam_envelope` only to check supplied curve read-offs, not
to generate a qualified envelope or infer anchor eligibility. The caller
must independently bind eligible anchors, catchment, build and sources,
or document why no anchors apply. The 12-hour alternative remains
conditional and has no native GSAM AVM pattern. The two retained GSAM
profiles do not establish a combined GSDM/GTSMR resource selection; use
separate pinned alternatives unless a compatible immutable profile is
separately qualified.
Use `generate_storm` with historical annual gross depth and the
matching GSAM zone/duration for an independently selected design burst.
Use `distribute_gsam_from_registry` for TAF partition ratios from the
GSAM resource. It enforces the resolved parent area bound and retains the
eligibility reference, selected depth and native TAF resource receipts.
The 12-hour spatial route also requires area below 1,000 km² and remains
conditional on independently eligible read-offs. Each route carries
evidence to the existing reports and downstream formats.

## Prior arithmetic control

The St Marys 2018 study, Appendix A p. 78, reproduced all ten seasonal
reported intervals with independent Decimal arithmetic and all five
nearest-10-mm preliminary values. The maximum central-input residual
was 0.158230 mm. That check supports worksheet arithmetic and does
not qualify the original BoM depth tables, the catchment domain, or
final envelope.
[St Marys flood study](https://www.bodc.tas.gov.au/wp-content/uploads/2018/06/Flood-Study-Report-St-Marys-Flod-Risk-Investigation.pdf).
## Official A/B replay

The comparison criteria were fixed before numerical replay. The
last displayed digit defines the tolerance for native means
(0.005 mm EPW and 0.0005 TAF) and printed initial depths (0.5 mm).
For seasonal arithmetic, propagate the displayed input precision
through the specified divisors and compare with the displayed output
interval. Compare nearest-10-mm preliminary results exactly. Retain
the published envelope points as independently supplied read-offs.

| Control | Test A | Test B |
| --- | --- | --- |
| Native centre count on each grid | 5,434 | 1,744 |
| Annual EPW residual (mm) | +0.006606 | +0.019768 |
| Autumn EPW residual (mm) | +0.002128 | +0.012136 |
| Modified TAF residual | −0.0001623 | −0.0000860 |
| Native physical area vs worksheet area (km²) | 1,429.877 vs 1,430 | 435.059 vs 436 |
| Seasonal arithmetic with printed inputs | 10/10 precision intervals | 8/8 precision intervals |
| Rounded preliminaries, using full-precision MAF and printed raw depths | 5/5 exact | 2/4 exact |
| Rounded preliminaries, using log-area table lookup and native factors | 4/5 exact | 2/4 exact |
| Design AVM standard area (km²) | 1,000 | 500 |

Direct ASCII sampling independently matched all four new grid/control
means and their centre counts. B autumn exceeds half the displayed digit
by 0.007136 mm. The annual residuals and B area difference are retained.
No geometry or source values were tuned.

At the printed areas, log-area interpolation matched five of 18 initial
depths within 0.5 mm (ordinary linear interpolation matched four).
Every log-area result was above the printed whole-mm value by less than
1 mm, consistent with truncation, but the guide does not prescribe that
rule. A at 96 h crossed the nearest-10 boundary when using the table
result. B at 48 and 72 h crossed rounding boundaries even with printed
raw depths when MAF was computed at full precision. The displayed
three-decimal MAF explains the two B boundary crossings. Neither
hypothesis was imposed to force agreement.

The published A and B envelope readings passed the explicit envelope
checks when replayed with the printed preliminary values, including B's
12 h point and the fixed GSDM anchors. That check uses the published B
short-duration values and does not independently rederive them, or
reconstruct the underlying hand-drawn curve. The native preliminary
differences above prevent treating these as full end-to-end reproductions.

The owner cancelled further investigation of minor initial-depth, MAF,
EPW, area and rounding residuals in [#19](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7374606170).
The original criteria and observations above remain evidence, not
standalone acceptance blockers. No new precision campaign or correction
to force agreement is requested. The bounded ordinary qualification has
passed independent review. Case-specific applicability remains required;
conditional transition, envelope, GSDM-anchor and 12 h routes remain
outside that pass. Scientific qualification and engineering adoption
remain separate.

## Engineering treatment of minor discrepancies

The owner has directed that small differences in catchment area calculated
using different CRS be reported rather than subjected to dedicated precision
testing or corrective geometry processing. Use the resolved area for
calculation and the existing native sampling geometry. Report differing CRS
and the potential area difference without blocking calculation or computing
another area solely for comparison.

In the official controls, the resolved areas differ from the printed areas
by approximately -0.0086% (A) and -0.2158% (B). The EPW residuals are below
0.02 mm and interpolated raw depths are within 1 mm. Three rounded
preliminaries differ by +10 mm near rounding boundaries. The historical
comparison results and predeclared criteria remain recorded above; no
truncation, intermediate factor rounding or data changes are introduced to
force exact matches. Retain the observations in independent review;
the owner cancelled dedicated follow-up for these residuals.
Actual applicability, missing data, mass conservation and source admission
remain separate requirements.
