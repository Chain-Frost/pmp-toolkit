# Numerical review and outstanding differences

This review covers the annual interpolation and the retained PMP depth
comparisons at [v0.1.2](https://github.com/Chain-Frost/pmp-toolkit/commit/e208b066b01c4ec53a6a60fcdb132e52e7cbebd1).
The method records below retain the original tolerances, inputs and campaign
results. Historical BoM cases use existing receipts, without a fresh extraction
or any change to the published values. Signed differences are calculated minus
published at the indicated stage.

## Native GSDM grid boundaries

For native GDA94 (EPSG:4283) polygons the original validated geometry determines
the grid centres, including boundary centres. The EPSG:9473 geometry still
determines physical area. A round trip through that area CRS can change
whether the polygon covers a centre.

The [synthetic control](../../tests/test_native_gsdm.py) compared the released
[v0.1.3](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.3) workflow
and direct native sampling with the same one-hour raw depth of 239.621381 mm
and elevation factor 1. Both use an area of 1.0220343155 km².

| Geometry | Centres | Mean EPW (mm) | Adjusted depth (mm) | Preliminary depth (mm) |
| --- | ---: | ---: | ---: | ---: |
| Reprojected on Linux with PROJ 9.8.1 | 3 | 63.333333 | 145.225079 | 150 |
| Original native polygon | 4 | 60.000000 | 137.581654 | 140 |

Recheck previous native GSDM polygon assessments that used grid-derived EPW,
starting with edges near grid centres. Use the original geometry, the same
pinned resources and the recorded factors. Compare the selected centres,
geometry digest, EPW and all depth stages before reusing the results. Record
any changes against the study. Reprojection errors depend on the geometry
and software environment. The synthetic difference gives no general
correction factor. Manual moisture factors and point screening are unchanged.

## PMP8-C — Annual rainfall interpolation

**Equation implementation passes. Worked-example reproduction fails.**
The [annual API](../RARE_RAINFALL.md) remains experimental for
[#62](https://github.com/Chain-Frost/pmp-toolkit/issues/62). A computed depth
does not establish the credibility of its areal inputs or its suitability for a site.

[ARR Book 8 v4.2, printed pp. 24–25](https://www.arr-software.org/pdfs/ARR_190514_Book8_V4.2.pdf#page=39)
gives equations 8.3.1–6. The independent check uses their base-10 form directly,
including the published exponent. Multiplying that exponent by log₁₀(X₂)
gives a quadratic log depth in the normalised log-frequency coordinate g.
ARR defines Sgc and Sgap on the exponent scale. The slopes of log₁₀(depth)
with respect to log₁₀(Y) are Sgc × log₁₀(X₂) at g = 0 and
(2 Sgap − Sgc) × log₁₀(X₂) at g = 1. For PMP above X₂ and the supported
Sgc/Sgap range of 0.25–2, both slopes are nonnegative. The derivative is linear,
so depth cannot decline anywhere in the interval. The form also gives
X₂ and PMP at the two endpoints. Cancelling log₁₀(X₂) before evaluation
extends this result continuously to X₂ = 1 mm, where the printed exponent
alone is undefined.

[Regression tests](../../tests/test_arr_example.py) use five shapes from
0.25 to 2 and six frequencies from 1 in 2,000 to 1 in 2,048,000. The
independent equation criterion is 1e-9 mm absolute. Separate equal-slope
controls check that a change in scale preserves the curve at 1 mm.
[Domain tests](../../tests/test_rare_rainfall.py) cover the slope, shape,
duration crossings between requested frequencies and refusals.

[Tables 8.8.1–3, printed pp. 94–95](https://www.arr-software.org/pdfs/ARR_190514_Book8_V4.2.pdf#page=109)
cannot be reproduced as a single consistent series with the stated inputs.

- All 12 printed exponents match the Book 2 reconstruction within 0.0005.
  With the printed Table 8.8.3 lower anchors, only one of 12 intermediate
  depths agrees even after propagating half-digit input and output bounds
  with fixed PMP and frequency.
- Combining the Book 2 exponents with historical lower depths places seven
  of 12 within 0.05 mm. The observed maximum of 0.119 mm is a regression
  bound only. The mixed curve misses **all three** PMP endpoints, including
  580.487 mm against 630 mm at 24 h. Reject this procedure. Keep a single
  anchor basis and never reapply an ARF to PMP or interpolated depths.
- The [1998 report check](../RARE_RAINFALL.md#original-report-check)
  reproduces all six displayed ratios from the printed coefficients.
  Recalculating from its stated depths retains 0.26–0.44 mm absolute
  differences. The report supports the method without resolving ARR's example.

The [source investigation](https://github.com/Chain-Frost/pmp-toolkit/issues/62#issuecomment-7902769900)
does not establish spreadsheet lineage. Keep the example criterion open
unless corrected source inputs or the original calculation reconcile it,
or the owner explicitly accepts a revised criterion after independent review.
No fitted correction, alternative probability or tolerance change is justified.

## PMP8-D — PMP depth comparisons

| Case and stage | Evidence and disposition |
| --- | --- |
| GSDM, Sorell 45 min, rounded depth | [Independent estimate](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7238543004) near 175.05 mm rounds to 180 mm against 170 mm published. The source shows 175 mm before rounding. Preserve +10 mm and full input precision. The unprinted value is unknown. [Installed replay](https://github.com/Chain-Frost/pmp-toolkit/issues/8#issuecomment-7254546271) retains two unavailable rough endpoints. |
| GTSMR A annual 72 h, rounded envelope | [Integrated replay](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277336817) gives 1,580 mm, +10 mm. Rounded preliminary input sensitivity explains why the [printed-input check](../DURATION_ENVELOPE.md#validation-and-open-gates) and installed replay have different match counts. Keep the calculated lower bound. |
| GTSMR B winter 36 h, published final | [Independent review](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7257816469) identifies 340 mm below the 350 mm preliminary lower bound. Preserve the violation and refuse that adoption. Never reduce the lower bound to reproduce the published final. |
| GTSMR 12 h, provisional curve | [Three examples](../DURATION_ENVELOPE.md#follow-up-working-depth-policy-and-12-hour-diagnostic-comparison) give linear residuals of +230, −10 and +40 mm. Omit by default. Preserve explicit reviewed curve readings and keep automatic adoption withheld. |
| GSAM A/B, native sampling and rounded preliminary depths | [Qualification record](../GSAM_QUALIFICATION.md#engineering-treatment-of-minor-discrepancies) retains EPW differences below 0.02 mm, raw differences below 1 mm and three +10 mm rounding differences. Retain original criteria and ordinary preliminary scope. The owner ended separate precision investigations. |

The [bounded acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277935764)
stands. Revisit affected comparisons if the source edition, input data,
implementation or supporting evidence changes. Site eligibility, missing
coverage, mass closure and adoption remain independent checks.
