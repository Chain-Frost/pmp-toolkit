# WP13: explicit climate and seasonal candidates

Issue #15. The standalone calculation is independent of baseline engine execution.
It does not admit data, establish eligibility, adopt results, change the historical
case, change losses, or infer rainfall shape. No climate or monthly rate table
is bundled. No new runtime dependencies.

## Climate

Use `pmp_toolkit.rainfall.climate`. Construct a HistoricalDepth from an explicitly
selected available gross historical DepthEstimate stage, case/method/season,
represented baseline period and source. Supply the complete RateTable of ten
duration classes and lower/central/upper percent-per-degree rates with source
edition and review locator. Supply Warming with global warming, reference period,
explicit baseline offset (historical period temperature minus reference period
temperature), and separate evidence for any different reference period. A caller
may record SSP and horizon together; no scenario is inferred. A nonnegative
incremental future warming is required in this increment. Select one rate
explicitly. Keep rate uncertainty separate from warming uncertainty; a caller
can run different warming cases rather than implying a joint confidence interval.

ARR Book 1 v4.2 chapter 6 §6.4.1 Eq. 1.6.1, Tables 1.6.1/1.6.5,
§6.7 and the August 2024 FAQ (see RESEARCH_EXISTING_PMP.md §11) establish
the compound factor. Duration classes at <=1 h and >=24 h are defined bands,
not extrapolation; unsupported intermediate durations including 2.5 h refuse by default.
The historical period is explicit; 1961–1990 is a possible documented baseline
under the FAQ, not a default. No source values are supplied implicitly. Unreviewed
inputs require explicit development-only mode; a caller's review reference is
not proof of #3/#20 admission. ScenarioDepth retains the original object,
source row/selection, offset, factor and unrounded scenario depth.
ScenarioDepth is not accepted as a HistoricalDepth. Explicitly mislabelling
already-adjusted values as historical cannot be detected from numbers alone.

scale_storm uses the same factor on historical gross temporal increments or
spatial depths, verifies sum or area-weighted mean against the selected historical
stage, and checks scenario closure; spatial volume is retained in m³. Preserve
the existing interval edges and geometry with the caller's storm; this arithmetic
does not reconstruct those objects or apply another ARF. envelope_crossings
reports adjacent decreases without modifying the values. The comparison below
reuses the case-level calculation and keeps crossings visible.

## Seasonal

BoM GSDM June 2003 §7 and Figure 7 cover April–November, south of 30°S,
and limit winter estimates to 500 km². gsdm_monthly_depth requires an explicitly
selected annual GSDM depth, whole-catchment northernmost latitude, area and
eligibility evidence, and an explicit monthly percentage and source. Conservatively
apply the 500 km² cap to all supported plotted months pending review of the
shoulder-month domain. No extrapolation or annual fallback for December–March.
No monthly adjustment is allowed on a winter or monthly case. Return the original
annual record and the separate unrounded monthly result.

GTSMR already implements the SW WA winter raw table, EPW divisor 82.30 mm,
and season-specific grid identity; no change to baseline engines here.
GSDM winter EPW / 104.5 mm is a distinct source-supported route (GTSMR
September 2005 §2.6). The explicit winter_moisture adapter selects only the
winter grid and preserves its native mean, resource and eligibility reference.
GsdmInput enforces the 500 km² cap and refuses zero-area polygon averaging;
the winter mean must represent a whole catchment south of 30°S, using the
existing Float64 complete-coverage native-grid contract. Callers must verify
area and geographic/duration eligibility against the same geometry; the annual
workflow remains annual-only. Do not combine the winter route with Figure 7.
Native winter admission, boundary verification and actual replay remain open. Figure 7
staged private factors require #24/#3 review and installed replay; do not copy
them into public Git. No engineering release or acceptance is claimed.


## Prepared resource handoff (#3/#6/#24)

The registry loaders in `pmp_toolkit.rainfall.scenario_data` retain the manifest
resource hash, exact pack/profile, source IDs, notice paths and review locator.
Synthetic resources always require explicit development-only calculations.
No source value or permission is inferred from structural validation.

| Resource ID | Schema | Manifest units | Payload |
| --- | --- | --- | --- |
| arr.climate.rainfall-rates | arr.climate.rainfall-rates-v1 | %/degC | rows: duration_s, lower, central, upper |
| arr.climate.global-warming | arr.climate.global-warming-v1 | degC | reference_period; rows: ssp, horizon, lower_c, central_c, upper_c |
| gsdm.monthly-moisture | gsdm.monthly-moisture-v1 | % | rows: month, moisture_percent |

Periods are objects with integer start_year/end_year. ARR rates must use the
ten ordered duration classes already listed in RESEARCH_EXISTING_PMP.md §11.
Projection payloads must cover the complete four-pathway, three-horizon Table
1.6.2 grid with the 1961–1990 reference. Monthly factors must cover eight ordered
April–November graph nodes, retaining the actual source reading precision.
No additional keys, duplicate/missing axes, implicit percentage conversion,
month extrapolation or interpolation are accepted. The separate manual inputs
remain available for independently documented alternative sources.

Source desk verification: ARR Book 1 v4.2 printed pp. 165, 166 and 174 were
checked against rendered publisher pages on 29 November 2026. Table 1.6.1
explicitly includes one hour; the appendix supplies standard intermediate
rates but no explicit equation for unlisted durations. The source copyright
page identifies CC BY 4.0 with exceptions for marked third-party content,
attributed to © Commonwealth of Australia (Geoscience Australia) 2019.
Table 1.6.2 explicitly adapts IPCC AR6 material; review the actual applicable
third-party terms as well as ARR before admission. Do not conflate the
approximately 66% rainfall-rate range with the 90% temperature range.
GSDM June 2003 p. 16 confirms the Figure 7 month axis, geographic scope and
winter area limit; the source does not specify an enlarged shoulder-month
limit. Keep the current conservative domain until reviewed. The existing
private Figure 7 digitisation is already independently compared (#24); do
not repeat the extraction. Use the existing source-bound staging, exact
source digests and notices. Actual source admission remains #3/#24/#20.

`ProjectionTable.warming` selects an exact SSP/horizon and a TemperatureChoice
separate from RateChoice. Retain the entire selected lower/central/upper
projection row as well as the selected value, source and baseline offset.
There is no default pathway, projection interpolation, joint confidence
interval or inferred temperature reference. `calculate_assessment_scenario`
consumes one explicitly selected complete historical AssessmentResult case;
optionally select a nonempty subset of existing durations, otherwise use
all durations. Keep the original assessment and its method/season/zone,
resource and adoption provenance intact. An unreviewed assessment requires
development mode. No mutation of the common schema, no automatic scenario
adoption and no rerun of baseline engines. Scenario crossings remain visible.


## Compare climate scenarios

`pmp_toolkit.rainfall.scenario_comparison.compare_assessment_scenarios` compares
explicit `ScenarioSelection` entries across one historical case and optional
duration subset. Each entry selects a published SSP and horizon and independent
temperature and rainfall-rate choices. The result holds the original
assessment, selected stage and all climate source references. Each successful
row retains its `ScenarioDepth` results, change in mm and percent, and crossings.
A refused row retains its selection and diagnostic while other scenarios
remain usable. Use an individual successful `ScenarioDepth` with
`scale_temporal_series` and the original unscaled rainfall series when preparing
a separate scenario storm. This preserves its clock and checks mass closure.

See the [batch replay](CLI.md#compare-multiple-scenarios) for the CLI and editable
Word comparison. The combinations are sensitivity cases and carry no joint
probability or automatic adoption.

## Unlisted duration research candidate

The optional `approximation_evidence` argument selects piecewise linear
interpolation of each rainfall-rate bound against log(duration) strictly
between neighbouring published nodes. It requires explicit development-only
mode even with a supplied review locator, never extrapolates and retains
both source rows and the interpolation fraction. Published nodes and defined
outer duration bands are unchanged. It is not a published ARR formula.

A separate desk calculation from the rendered ARR v4.2 Table 1.6.5 and
Table 1.6.1 endpoints withheld each of the eight intermediate nodes, then
interpolated the adjacent retained nodes. The maximum absolute errors for
lower/central/upper rates in percentage points per degree were respectively
0.2000/0.2667/0.5200 for linear duration and 0.0680/0.1114/0.1500 for log
duration. For 2.5 h, the central rate was 12.3 (linear) or approximately
12.24966 (log); a 380 mm hypothetical depth and 2.4°C incremental warming
gave 501.990 and 501.450 mm respectively. This is an approximation sensitivity
check, not independent scientific acceptance or proof of the underlying
publisher equation. Do not tune to a storm result. Require #20 disposition
before enabling non-development interpolation.

DCCEEW's [2026 ready reckoner](https://www.dcceew.gov.au/climate-change/policy/climate-science/climate-change-flood-risk)
is explicitly a screening tool, not a replacement for detailed ARR
assessment. A web fetch of the linked rainfall XLSX returned unsupported
content type and a direct download attempt could not resolve the host;
no workbook formula was inspected or claimed. Retain this as a possible
secondary comparison, not a prerequisite to the reviewed approximation.

`scale_temporal_series` accepts an existing unscaled RainfallSeries and
one matching scenario, verifies event duration, method/season, contiguous
integer-second intervals, pattern fractions, cumulative depth and total
gross rainfall. The result preserves the original selection, edges, fractions
and dry intervals; the full-duration factor is applied to existing depths
once, including a shortened final interval. A ScenarioRainfallSeries is not
an accepted historical input. No temporal front-loading, losses or baseline
re-execution.
