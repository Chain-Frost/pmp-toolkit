# GSAM qualification (PMP2-F, #19)

## Status

The two-season worksheet arithmetic is implemented as a bounded, low-level
calculation from explicit raw depths and factors. It is not yet an admitted
GSAM assessment workflow. The existing external/blocked applicability status
is unchanged. No new BoM payload or official worked-example values are shipped.

## Primary and corroborating evidence

- BoM HRS4, *Development of the Generalised Southeast Australia Method*
  (August 1996 development report), printed pp. 23–33:
  https://www.bom.gov.au/water/designRainfalls/document/hrs4web.pdf
- BoM October 2006 GSAM guide/media page:
  https://www.bom.gov.au/water/designRainfalls/pmp/gsam_cd.shtml
- BoM design rainfall overview:
  https://www.bom.gov.au/water/designRainfalls/
- St Marys flood study (2018), Appendix A, printed p. 78, Tables 8-2 to 8-4 (PDF page index 78):
  https://www.bodc.tas.gov.au/wp-content/uploads/2018/06/Flood-Study-Report-St-Marys-Flod-Risk-Investigation.pdf

HRS4 documents four historical seasonal groups. The later two-season worksheet
uses summer/annual and autumn EPW with standard values 80.80 and 71.00 mm.
For each duration, multiply each seasonal raw depth by its own EPW ratio
and the modified mean TAF. Retain both results and their unrounded maximum.
No GTSMR DAF, GSDM divisor, additional elevation factor, or repeat application
of source storm adjustments is appropriate. The modern operational edition
and original source tables must be inspected before generalizing the
two-season worksheet to all GSAM cases.

The HRS4 Table 4 / Figure 17 topographic enhancement modification is piecewise: unity at or below
1; unchanged from 1 to 1.5; half slope above 1.5 until 2.5; capped at 2.
Apply this at native points only if the field is demonstrably unmodified;
the already modified TAF mean is the worksheet input. Do not modify that
mean again. Validate actual field semantics against the 2006 archive.

## Qualification matrix

| Component | Scope/status |
| --- | --- |
| Explicit depth arithmetic | Summer/autumn at 24, 36, 48, 72, 96 h; both seasons mandatory; not proof of eligibility at any site |
| Geography | Existing admitted method-zone vectors/rules; no expanded applicability, no inference from GSDM-equivalent Test B MAF |
| Area/duration | HRS4 distinguishes ordinary 5–40,000 km² from special requests and region-dependent 72/96/120 h limits; corrected GTSMR and 2006 GSAM must govern current applicability. No automatic interpolation or extrapolation |
| Transition | Corrected GTSMR 2005 WA guidance differs from earlier GTSM weighting; coordinate with PMP2-E before enabling |
| Raw depths | Candidate exact-node decoder and RegistrySet manual-factor route implemented; actual source axes and interpolation pending held archive inspection |
| Factors | Native registry route implemented for shared annual EPW and separately admitted GSAM autumn EPW/modified TAF; actual new resources pending |
| Final envelope | Pending source-specific 12 h/short-duration treatment, rounding and duration smoothing qualification; no automatic governing-PMP selection |
| Spatial | HRS4 describes relative TAF distribution; qualify actual field semantics, partition volumes and normalization before enabling |
| Temporal | GSAM zone, duration and area-specific patterns; verify source selection/ties and interval closure before using generic temporal/exports |
| Climate | Not established for GSAM; no automatic climate adjustment |
| Reporting/export | Reuse existing typed result, reporting and gross-rainfall interfaces only after method-specific validation |

## Existing verification and unresolved evidence

Reuse #27 native-centre verification and installed EPSG:4283 replay:
https://github.com/Chain-Frost/pmp-toolkit/issues/27#issuecomment-7239559768
and https://github.com/Chain-Frost/pmp-toolkit/issues/27#issuecomment-7242997526.
Test A selected 5,434 centres; Test B 1,744. Published annual EPW residuals
are +0.006606 and +0.019768 mm, respectively. No selected NoData and independent
native-centre selections agreed. Do not tune boundaries or change averaging to
force agreement. At 80.8 mm these residuals correspond to approximately
0.00008176 and 0.00024465 in summer MAF. The resulting depth sensitivity is
raw depth times modified TAF times the MAF difference. This is not evidence
of general GSDM applicability.

Owner's EPSG:4283 assignment-only decision covers the original PMP grids,
including GSAM autumn EPW and TAF when prepared. Do not warp or resample.

## Remaining acceptance

Inspect the existing held October 2006 guide, raw tables, autumn and TAF grids,
patterns and official Test A/B inputs/results. Bind exact hashes and source
locators. Do not repeat completed annual EPW acquisition, conversion or native
centre campaigns. Prepare missing resources in Datapack using its existing
tools and source-specific admission. Independently reproduce both official
examples with predeclared source-precision-aware tolerances; explain residuals
and distinguish unrounded, preliminary, envelope and adopted values. Verify
unsupported domain handling and spatial/temporal mass closure. Demonstrate
installed offline workflows and seek independent review before enabling GSAM
in the public assessment API or CLI. The bounded GSDM/GTSMR release is
independent of this work.

## Candidate exact-node pack route

The proposed Datapack schema is `gsam.depth-area-v1`, resource IDs
`gsam.depth-area.coastal` and `gsam.depth-area.inland`. The loader uses
the existing explicitly selected RegistrySet and returns its ResourceReference.
It requires a caller-provided eligibility reference and a conservative
5–40,000 km² area bound, plus both exact seasonal nodes. The raw node schema
can retain historic winter/spring source rows without using them in the
two-season calculation. It is not an admission of their applicability.
Missing rows and non-exact lookups fail. A revised contract may be needed
after inspecting the actual 2006 files; no real payload is asserted to
conform yet. This is not a public assessment workflow.

```python
from pmp_toolkit.methods.gsam import CatchmentFactors, calculate_preliminary

factors = CatchmentFactors(60.6, 35.5, 1.5, "synthetic summer", "synthetic autumn", "synthetic TAF")
result = calculate_preliminary(86400, 400, 500, factors, raw_depth_evidence="synthetic example")
assert result.depth.adjusted_mm is not None
assert abs(result.depth.adjusted_mm - 450) < 1e-10
```

## Independent worksheet arithmetic comparison

St Marys (2018), printed p. 78 Tables 8-2–8-4, was independently recalculated
using Decimal arithmetic and the displayed inputs. For each of ten seasonal
depths, propagate half of the last displayed input digit (0.005 mm for the
raw depth and EPW, 0.000005 for TAF), treating the standard EPW divisors as
the prescribed constants, and compare with the printed output interval
(±0.005 mm). All ten intervals overlap. The central-input absolute residual
maxima are 0.112263 mm (summer) and 0.158230 mm (autumn), rounded upwards.
The reported five nearest-10-mm preliminary maxima reproduce. This is an
independent arithmetic check, not a validation of the underlying GSAM
reference data, eligibility (especially the 96 h Tasmanian worksheet row),
or final envelope. The actual third-party worksheet table is not included.

The candidate native-factor route uses the existing native centre sampler for
`bom.epw.annual`, proposed `bom.gsam.epw.autumn` and proposed
`bom.gsam.taf`, with explicit units and adopted EPSG:4283, Float64, complete
coverage, and matching catchment identity. The native route resolves physical
area from the submitted polygon using the existing GIS contract. Resource references and native
receipts are returned. Each grid retains its actual registration; do not
assume coincident centres across different source products. The prepared
TAF must be verified as the already modified PMP field. No real GSAM autumn
or TAF assets are admitted by this draft; actual source inspection must
confirm this contract before the public assessment gate is opened.
