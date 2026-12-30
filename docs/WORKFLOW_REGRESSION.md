# Polygon assessment regression examples

Use a checkout with the [development dependencies](../CONTRIBUTING.md).
These examples install synthetic profiles into temporary directories and run
offline. Run from the repository root. Pytest retains recent runs in its
standard temporary directory.

```sh
python -m pytest -q tests/test_native_gsdm.py tests/test_gtsmr_registry.py::test_qualified_rule_native_gtsmr_dispatch tests/test_gtsmr_registry.py::test_native_gtsmr_keeps_grid_centre_on_source_boundary tests/test_gsam_registry.py::test_gsam_cli_preliminary_with_pinned_config_and_report
```

## What the controls establish

All rainfall, grids, rules and temporal patterns in these tests are invented.
They check the software chain. The [practical workflow](PRACTICAL_WORKFLOW.md)
describes the separate source-backed assessment route.

| Case | Reproducible check |
|---|---|
| Small GSDM polygon | [GSDM partition](../tests/test_gsdm_model_exports.py) independently integrates a 4.5 km² catchment, then checks raw, normalised and climate-scaled model data. [Spatial reports](../tests/test_gsdm_reporting.py) check the GIS layers and empty contours separately. |
| Coastal annual, Inland annual, SW WA winter GTSMR | The three dispatch cases above check the applicable raw table and seasonal grid, reopen the editable report and GeoPackage, and reconstruct rainfall from both model files. [The polygon workflow](../tests/test_polygon_workflow.py) additionally loads a pattern from a registry and applies an explicit climate scenario. |
| Ordinary GSAM | The CLI control above refuses missing eligibility evidence. With synthetic evidence it compares the reported preliminary value with a native candidate, reuses its modified TAF receipt, then reopens the GeoPackage, direct STM and TUFLOW CSV. |
| WA transition | [Transition tests](../tests/test_wa_transition.py) retain computed Coastal and blocked Inland cases. The [installed polygon check](../.github/scripts/polygon_regression.py) uses separate pinned data and a 610 mm Coastal preliminary control. |
| Boundary or overlapping methods | [Rule workflow](../tests/test_rule_workflow.py) retains multiple eligible alternatives and blocks uncertain footprints. An uncertain decision must never supply a model storm. |
| Mixed batch | [Independent feature rows](../tests/test_feature_batch.py) cover valid, invalid and blocked inputs in one invocation. [Batch exports](../tests/test_model_exports.py) separately check repeated identifiers, clocks, dry periods and refusal of a wrong parent volume. |

## Expected values and tolerances

For the three GTSMR cases, both EPW ratios are 0.5. A DAF of 0.8 and
mean TAF of 1.25 cancel. The preliminary test depth is 100 mm. Native
subarea TAFs of 1 and 1.5 give 80 and 120 mm before explicit normalisation.
A separate GRS80 geodetic area calculation integrates each strip. Compare
the physical areas, normalised depths and interval volumes at relative
tolerance 1e-6, as in the existing independent spatial control. Check STM
weights and CSV reconstruction at 1e-12 relative tolerance. The second
six-hour interval is dry. The TUFLOW terminal zero is outside the event.

The separate GDA94 boundary example puts the 50 mm grid point on a notch
at 140.0075°E. The source polygon covers four centres. Native GTSMR sampling
must preserve that footprint, including its exact TAF receipt. An unnecessary
round trip through the area CRS dropped one centre on the development system,
giving 110 mm preliminary instead of 100 mm. Never require that projection
error on other systems. The equal-area calculation still determines area.

The [GSDM tests](../tests/test_native_gsdm.py) use the same notch. They
require the source WKB digest, four centres, a 60 mm mean and 140 mm
preliminary at one hour. They compare the synthetic raw depth
`240 − 40 log10(area in km²)` and the adjustment by EPW / 104.5 with
relative tolerance 1e-12. Edge and vertex centres count, including hole
boundaries. Hole interiors do not count. A selected masked cell must
prevent the mean. Equivalent ESRI GDA94 WKT must reproduce the four-centre
selection for both methods. The [CSV batch control](../tests/test_feature_batch.py)
requires 4, 3 and 4 centres for the exact, just outside and just inside
boundaries, with a distinct digest for each source polygon.
The [numerical register](validation/numerical-dispositions.md#native-gsdm-grid-boundaries)
identifies previous assessments for review.

For GSAM the synthetic summer and autumn values are 450 and 375 mm. The
selected 450 mm test depth yields four 112.5 mm increments and four dry
increments at a three-hour step. Both reopened formats must preserve those
exact increments. No control adopts a site depth, runs a routing model or
establishes national applicability.

## Installed regional controls

The [installed polygon job](../.github/scripts/polygon_regression.py) uses the
hash-verified v1.4.0 complete ZIP. WA exercises the transition CLI and keeps
the unsupported Inland result blocked. Queensland isolates the Coastal
annual table and native factors from zone eligibility. Neither constructed
100 km² square is an adopted catchment assessment.

To reproduce the Queensland references independently, project the EPSG:4283
grid centres into EPSG:9473 and count those inside each 10,000 m square
extending east and north from the following coordinates.

| Southwest corner (m) | Independent check |
|---|---|
| 1510972.3970667212, −2196583.731940132 | 345 centres per factor. Mean EPW 94.40933588405797 mm, DAF 1 and TAF 1.1812381449275362. |
| 1547231.5813549876, −2156030.206249253 | 248 of 344 annual EPW centres masked. Refuse the calculation. |

For the complete square, use the 100 km², 24 h ordinate of 1327 mm.
Multiply by mean EPW / 120 mm, DAF and TAF. Check the means and adjusted
depth at relative tolerance 1e-12, then require 1230 mm preliminary and
no adopted depth. Check counts exactly. The synthetic regional dispatch
tests separately reopen the BC database, resolve its adjacent CSV, and
compare the two RF mappings and interval volumes against the STM.
