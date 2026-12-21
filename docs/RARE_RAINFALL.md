# Annual rare-to-extreme rainfall

**Experimental Python API ([#62](https://github.com/Chain-Frost/pmp-toolkit/issues/62)).**
The equation checks pass. The published ARR example remains unresolved.
Keep these estimates out of adopted designs, automatic PMP envelopes and flood calculations.

## Calculate 1 in 100,000 rainfall offline

This example uses invented areal inputs in millimetres. Supply annual depths for the
same catchment, climate basis and duration at all three frequencies. The caller
must verify that the 1 in 2,000 estimate is credible and the annual areal PMP is
qualified for this use. The API records evidence references and cannot verify their contents.

```python
from pmp_toolkit.rainfall.rare import AnnualRainfall, DurationAnchors, estimate_rainfall

basis = AnnualRainfall("example", 2000, "historical")
rows = (
    DurationAnchors(24, 100, 110, 400, "synthetic areal", "synthetic PMP"),
    DurationAnchors(48, 150, 165, 600, "synthetic areal", "synthetic PMP"),
)
for item in estimate_rainfall(basis, rows, (1 / 100_000, 1 / 1_000_000)):
    print(item.anchors.duration_hours, item.aep, item.depth_mm, item.blocked_reason)
```

The regional PMP AEP here is 1 in 500,000. Both 1 in 100,000 requests return a
depth. Both 1 in 1,000,000 requests return a reason and no depth. Each result
retains the basis, source anchors, shape ratio and diagnostics in duration-major
input order. Use AEP fractions, never percentages. No rounding is applied.

For point input, use `DurationAnchors.from_point(hours, point, pmp_mm, ifd_ref, pmp_ref)`
with `PointRainfall(mm_1000, mm_2000, arf_1000, arf_2000, arf_reference)`.
Supply applicable BoM point estimates and verified ARFs from the upstream workflow.
The conversion multiplies each lower depth once and leaves PMP alone.
[ARR Book 2 Table 2.4.1](https://www.arr-software.org/pdfs/ARR_190514_Book2_V4.2.pdf#page=84)
requires unity at 1 km². Use independently supported areal inputs above 30,000 km²
or above 1,000 km² for durations up to 12 hours. This module supplies no IFD
data, ARF equations, seasonal conversions or climate adjustments.

## Calculation boundaries

[ARR Book 8 v4.2](https://www.arr-software.org/pdfs/ARR_190514_Book8_V4.2.pdf#page=35)
§3.4.2 Figure 8.3.2 gives a regional annual PMP probability of 1e-7 through
100 km² and area in km² divided by 1e9 thereafter. Stay inside the plotted
1–100,000 km² range. The subjective 75% band spans a factor of ten each way
and the notional outer limits a factor of 100. These describe uncertainty in
frequency. No alternate PMP depths or weighted scenarios are generated.
An evidenced site estimate requires both `site_pmp_aep` and `site_reference`.
The selected probability must lie in [1e-7, 1e-4].

Use only directly supported duration rows (hours 0.5, 1, 2, 3, 6, 12, 24, 36,
48, 72, 96, 120, 144 or 168). This is an input filter. Each duration still
needs its own source checks, especially under §3.6 for short and intermediate
durations. The underlying study tested 25–15,000 km². Review the small South
Australian GSAM limitations in §3.5.2.3 separately.

For [§3.5.2 equations 8.3.1–6](https://www.arr-software.org/pdfs/ARR_190514_Book8_V4.2.pdf#page=39),
let X1, X2 and P be the 1 in 1,000, 1 in 2,000 and PMP depths. Write
L = ln(0.0005 / PMP_AEP), t = ln(0.0005 / AEP) / L, B = L ln(X2/X1) / ln(2)
and H = ln(P/X2). Cancelling the common logarithm scale gives
ln(X/X2) = t(1−t)B + t²H. This preserves both endpoints and the initial log slope.
The shape B/H must be in [0.25, 2] with four binary64 ulps for boundary
roundoff. The derivative is linear with nonnegative endpoint values.
Check adjacent durations at all anchors and the interior minimum of each
log-depth difference. Any crossing withholds the otherwise valid series.
Invalid depths or shapes block their row. Out-of-range AEPs block their own
requests. Malformed evidence, duplicate durations and unsupported request
structures raise ValueError. No automatic smoothing or extrapolation is used.

## Independent checks and unresolved discrepancy

- [Siriwardena and Weinmann (1998), CRCCH 98/9, Appendix B Table B3](https://ewater.org.au/archive/crcch/overview/archive/pubs/pdfs/technical199809.pdf#page=60)
  matches all 12 intermediate estimates within half a printed millimetre.
- [ARR §8.2 Tables 8.8.1–3](https://www.arr-software.org/pdfs/ARR_190514_Book8_V4.2.pdf#page=109)
  use different lower depths. With Table 8.8.3 inputs and its stated 1 in
  2,280,000 endpoint, all 12 estimates match an independent power-product
  evaluation within 1e-9 mm. Only the 48 h, 1 in 10,000 estimate agrees
  with print after propagating ±0.05 mm for each lower input and output.
  The largest residual is +24.644 mm at 24 h, 1 in 500,000.
  Mixing the two tables closely approximates the printed intermediate results
  but violates endpoint consistency. The cause remains unconfirmed.
- [Coastal A acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277336817)
  supplies two annual candidate depths for an offline test with synthetic lower
  inputs. This checks software integration only.

| Duration | Table 8.8.3 at 1 in 100,000 (mm) | Equation replay (mm) |
| --- | ---: | ---: |
| 12 h | 296.0 | 302.566 |
| 24 h | 370.9 | 380.982 |
| 48 h | 516.4 | 522.177 |
