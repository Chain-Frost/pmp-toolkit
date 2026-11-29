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
not extrapolation; unsupported intermediate durations including 2.5 h refuse.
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
reports adjacent decreases without modifying the values. Cross-method envelope
reconciliation, integrated assessment provenance and export/report integration
are subsequent work; this API compares a single case and scenario only.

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
