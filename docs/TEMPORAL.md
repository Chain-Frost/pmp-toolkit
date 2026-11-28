# WP10 — Temporal patterns and gross rainfall (proposal)

Issue #12; prepared data coordination #6/#24. No original BoM values are included.
The numerical kernel is independent of the GIS/depth engines and consumes an
explicit already-selected gross depth in mm. It does not establish PMP depth,
geographic applicability, engineering adoption, or AEP neutrality.

## Proposed v1 payload

Resource IDs: `gsdm.temporal` (profile gsdm), `gtsmr.temporal.coastal`,
`gtsmr.temporal.inland`, `gtsmr.temporal.swwa` (profile gtsmr).
All use schema ID `pmp.temporal-v1` and the existing registry manifest, rights,
verification, notice and hash contract. Resource identity must agree with the
payload method/zone. Source locator identifies the original table/workbook,
sheet/range, storm and any preparation of a duration alternative; the manifest
identifies source publications and bytes.

JSON example (invented only):

```json
{
  "method": "gsdm",
  "zone": null,
  "groups": [
    {
      "season": null,
      "duration_seconds": null,
      "standard_areas_km2": [],
      "patterns": [
        {
          "pattern_id": "fixture",
          "kind": "gsdm",
          "standard_area_km2": null,
          "source_duration_seconds": null,
          "source_locator": "invented fixture",
          "time_fractions": [0, 0.25, 0.5, 0.75, 1],
          "cumulative_fractions": [0, 0.25, 0.25, 0.75, 1]
        }
      ]
    }
  ]
}
```

- GSDM Table 1: one duration-normalised curve, no standard area. A null source
  duration denotes a normalised source axis, not a zero-duration storm.
  The caller must first establish applicable duration, region, area and season;
  only the broad 15 min–6 h and 0–1000 km² outer limits are checked here.
- GTSMR: exact source season and target duration groups; explicit complete
  standard-area axis for that group, including areas at which a requested
  individual storm is not available. Every record has an exact standard area and
  identity. Native AVM and individual records retain their source duration.
  No AVM for SW WA winter; no automatic summer/winter substitution. The source
  mapping of summer-named files to annual use requires review.
- Use the nearest ordinary-area standard area without area interpolation,
  as described in BoM HRS8 (2003), section 4.5, printed p.41.
  An exact midpoint requires an explicit choice of either nearest standard area
  using the optional standard_area_km2 parameter. A missing pattern at
  that area is refused, not substituted at a different area.
- 12-hour patterns are distinct, explicitly prepared alternatives: preserve
  source duration (null only for normalised sources), identity and exact
  preparation locator. Do not resize a native 24-hour storm automatically.
  Only independently qualified alternatives may be placed in the 12-hour group.
  Exact alternative eligibility, area axes and source seasons remain #24
  review items; no scientific assertion is made by structural validation.
- Fractions are dimensionless [0,1], with both endpoints explicit. Preserve
  original source precision; convert percentage axes once during preparation.
  Refuse incomplete, descending, nonfinite, duplicate-time or unclosed
  patterns, rather than normalising, clipping or filling missing data.
  Preserve dry intervals. Do not infer a pattern from an AVM or vice versa.

## Calculation

`load_pattern` selects from a verified installed profile and retains its resource
reference; `decode_temporal` and `select_pattern` also support explicitly supplied
synthetic data for isolated verification. Direct calls do not establish admission.

`rainfall_series` evaluates the piecewise-linear cumulative representation
at integer-second output edges and differences successive fractions, then
multiplies by the supplied gross depth. The last interval may be shorter than
the requested timestep. Every row stores the explicit start/end, incremental
fraction/depth and cumulative depth. Sum of increments closes to gross depth
within binary64 relative tolerance 1e-12. No artificial dry tail, losses, ARF,
rounding, extrapolation, duration scaling or automatic front-loading.

For #15 climate scenarios, pass the historical or separately calculated
scenario gross depth (full-event multiplier applied once upstream). The same
selection produces the same fractions and time edges; this API cannot apply
a second climate factor. Record the historical/scenario depth identity in the
calling workflow.

## Qualification still needed

Datapack: agree exact group keys and complete axes, serialize existing reviewed
private Table 1 and storm workbook staging, verify every fraction and mapping
including dry/missing sections and 12-hour variants, and create a pinned
authorised-local profile. No repeat extraction or public payload distribution
without rights. #20: replay representative native patterns and independently
check selected areas, seasons, first/last intervals and model timing using
known gross depths. Keep source data and hashes with the private receipt.
No dependency on proprietary software.
