# WP06 — GSDM depth candidates

This work implements issue #8 against the typed offline provider in #32 and
the proposed Datapack #4 resource `gsdm.dda` / `gsdm.dda-v1`. No official numeric
curves are committed; only invented test data. The results are candidates,
not engineering-adopted depths, and do not determine geographic or seasonal
eligibility. The manual input path does not require optional GIS libraries.

## Source decisions

The Bureau of Meteorology June 2003
[GSDM manual](https://www.bom.gov.au/water/designRainfalls/document/GSDM.pdf)
§§4.2–4.5, Figure 4 and Appendix 2 establish the calculation method:

- Native durations in minutes: 15, 30, 45, 60, 90, 120, 150, 180, 240, 300, 360.
  Figure 4 has four combined curves and seven smooth/rough pairs. No duration
  extrapolation, even for point areas. The caller supplies the reviewed
  maximum applicable duration and its evidence; #7 owns spatial eligibility.
- Point values remain separate from areal curve samples. Linear depth
  interpolation in ordinary area joins the point to the 1 km² sample;
  for 1–1000 km² interpolate depth linearly against log10(area in km²).
  No polynomial, fitted surface, ellipse-table replacement or extrapolation.
  This is the implementation policy for the independently reviewed samples.
- Approve the conservative missing-edge refusal for #24: use neither an
  unqualified endpoint nor any bracket touching it. An exact available
  sample remains available; a zero-weight terrain is not queried. No
  extrapolation through an unavailable edge, including a duration bracket.
- Evaluate area at the native nodes, then interpolate each needed component
  in log(depth) against linear duration, then terrain-weight the components.
  Use the combined curve as the lower node when crossing 1 h. This ordering
  is an explicit method interpretation to be independently verified in #20.
  At or below 1 h, terrain fractions are not needed and do not affect depth.
- EAF = 1 − max(0, mean elevation − 1500 m) / 6000 m. The worksheet's
  0.85–1 range is enforced; no clipping. Negative mean elevation is valid.
  Explicit manual EAF and MAF require evidence. The Figure 3 map includes
  MAF above 1, despite the narrower printed worksheet range; no blanket
  1.0 cap or automatic adjustment.
- Annual moisture from GTSMR September 2005 §2.6 uses native catchment
  EPW / 104.5 mm, not the GTSMR 120 or 82.30 mm divisors. Use only
  `bom.epw.annual` / `bom.native-grid-v1`, mm units, complete native-centre
  coverage, the owner-adopted EPSG:4283 CRS and Float64 values. Preserve the grid reference and full sampling result. Explicit
  point EPW is screening only. Do not infer polygon averaging from a point,
  or apply winter/monthly scaling; #15 owns the seasonal eligibility and
  adjustment path. #27/#20 must qualify the real raster and boundary rule. EPSG:4283 is the adopted source-CRS assumption ([decision](https://github.com/Chain-Frost/pmp-toolkit/issues/27#issuecomment-7242712454)), not confirmed historical datum evidence. Assign source coordinates without transforming or resampling; input geometry must agree with the resource CRS.
- Default full-precision factors; explicit `worksheet_eaf_2dp` mode reproduces
  Appendix 2's two-decimal EAF (e.g. 1750 m gives approximately 0.958333,
  used as 0.96). MAF is used as supplied or derived; retain both factors,
  full-precision and used-factor adjusted depths. Round adjusted depth once
  to the nearest 10 mm using decimal half-up ties; the source does not
  specify exact ties, so this convention is provisional. Do not round
  intermediate component depths or tune the 45-minute Sorell case. No
  automatic adoption. Manual chart-reading components retain their precision.

The implementation adopts the prepared-payload duration keys exactly.
Structural validity is not a scientific admission. The provider controls
installed resource identity and distribution; consumers must not treat
synthetic or manual inputs as qualified real sources. Resource and input
evidence remain on the candidate, with no default assessment status or
claim of applicability. The caller must establish that the area, duration
limit, terrain, mean elevation, and moisture correspond to the same
catchment. The GIS integration will bind resolved geometry and area identity.

## API

```python
from pmp_toolkit.core.models import RawDepth
from pmp_toolkit.methods.gsdm.engine import (
    Elevation,
    GsdmInput,
    Moisture,
    TerrainFractions,
    calculate_manual,
)

# Invented numbers for arithmetic only
inputs = GsdmInput(
    area_km2=10,
    duration_s=7200,
    maximum_duration_s=10800,
    area_evidence="invented test",
    duration_limit_evidence="invented test",
    terrain=TerrainFractions(0.25, 0.75, "invented test"),
    elevation=Elevation.from_mean(1750, "invented test"),
    moisture=Moisture(0.6, "invented test"),
)
candidate = calculate_manual(
    inputs,
    (RawDepth("smooth", 100), RawDepth("rough", 200)),
    evidence="invented component readings",
)
assert candidate.depth.adopted_mm is None
```

For polygon assessments already in EPSG:4283, sample the validated source
polygon directly. Use the EPSG:9473 geometry for area. See the
[boundary correction and replay guidance](validation/numerical-dispositions.md#native-gsdm-grid-boundaries)
before reusing estimates from v0.1.3 or earlier.

For a selected registry, use `load_dda(registry)` from
`pmp_toolkit.methods.gsdm.dda` and `calculate_gsdm(inputs, dda)` from
`engine`. The existing registry set's `resolve("gsdm.dda")` selects the
explicit resource; no new installation mechanism. For the annual route,
use `annual_moisture(registry, wkt=..., crs=...)` with an already transformed
polygon and the selected annual native grid. The method does not reproject,
resample or derive the area from a different geometry. Use the common
`DepthEstimate` stages and retained factors/inputs to construct a reviewed
case in a later assessment workflow. Manual point screening uses
`Moisture.from_point_epw`. No automatic terrain extraction (#9), CLI,
monthly/winter factors, spatial or temporal storm generation in this PR.

## Acceptance still required

Retain the existing manual-chart 21-duration BoM/Sorell replay evidence.
Use the existing log-area and log-depth/linear-duration policies for new
bound DDA candidate replays with the current compatible Toolkit build,
per the [working policy decision](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7253075667).
Compare raw, adjusted and rounded results separately; record the actual
build and resource hashes and tolerance evidence. No old-wheel restriction
or repeat source extraction is needed. Engineering qualification remains
separate from diagnostic testing. Exercise independent curve anchors, sub-km² joins, interpolated
durations and missing endpoints. Keep the Sorell 45-minute discrepancy
visible rather than forcing a match. Verify annual EPW against the existing
GSAM Test B authorised control; it is supportive, not proof of general
equivalence or applicability. The named BoM/Sorell examples lack verified
geographic polygons. No production data admission or qualification implied.
