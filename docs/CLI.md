# CLI and project replay (WP14 / #16)

The CLI manages pinned prepared packs, validates common assessment requests,
and supports explicit preliminary candidate, batch, envelope, gross rainfall
and climate scenario replay. The source-backed `assess` command evaluates
applicability using the admitted rules and optionally calculates eligible
candidates. Neither calculation success nor rule eligibility adopts a design
PMP. See [status](STATUS.md) for the bounded scientific domain.

## Offline prepared data

Follow the [v1.4.0 data setup](DATAPACK.md#use-datapack-v140).
Run examples from the extraction directory with the supplied `project.json`.
One profile supplies the PMP baseline and ordinary GSAM resources.
The generic syntax below uses placeholders for other explicitly reviewed profiles;
do not derive trust from the downloaded index itself.

```sh
pmp-toolkit data install profile.zip --index profile.index.json REVIEWED_SHA256
pmp-toolkit data status --index profile.index.json REVIEWED_SHA256
pmp-toolkit data verify --index profile.index.json REVIEWED_SHA256
pmp-toolkit data sources --index profile.index.json REVIEWED_SHA256
pmp-toolkit data sources --index profile.index.json REVIEWED_SHA256 --resource RESOURCE_ID
```

An explicit `data update` with the same arguments as install adds the specified exact
version/profile. It does not modify config pins or select a latest version. The commands
never acquire or convert original BoM files and never contact a network. Installation
validates the archive with the existing installer; reading a synthetic profile requires
`--allow-synthetic`. Synthetic data is not scientific data. The status and verify commands
both validate the selected profiles; source output adds notice text and source records
to resource metadata. A verified pack is not an engineering qualification. Each profile
is reported separately; a filtered resource present in multiple profiles is ambiguous.

## Project replay

A version-1 project JSON document has exactly these fields:

```json
{
  "schema_version": 1,
  "data_root": "datapacks",
  "indices": [
    {"path": "reviewed.index.json", "sha256": "REVIEWED_SHA256"}
  ]
}
```

Use actual trusted digests. Relative root and index paths are relative to the configuration
file. Set data_root to null to use the environment/platform default, and indices to []
to leave selection unset. An explicit --data-root overrides the configured root;
otherwise existing provider precedence applies. Repeated --index PATH SHA256 options
replace the configured index list, rather than merging it. Indices identify exact
pack/profile/manifest pins. An assessment request's explicit pack references override
the configured selection and must match available trusted indices. Only one version and
one pin per profile are supported. No implicit registry scan or network lookup.

```sh
pmp-toolkit data status --config project.json
pmp-toolkit inspect request.json --config project.json
```

Create request.json with the existing typed `AssessmentRequest` and
`request_to_json` codec (see [common contracts](COMMON_CONTRACTS.md)). The inspect
command checks the schema and optionally opens the selected installed profiles.
It emits the canonical request, input mode (including screening for point+area), selected
pack identities and an explicit not_run calculation status. It does not resolve vector
paths, validate geometry/CRS, infer missing factors, or assess applicability. A validated
request is not an accepted calculation. Both input JSON documents have a 4 MiB limit.
Data commands and manual-area calculation do not import optional GIS dependencies.

## Preliminary candidate replay

Use a common-contract request with exactly one method and season. Supply explicit
evidence-backed overrides (parameter ID, value, unit, reason and evidence ID);
global or selected-method overrides are accepted, but conflicting or unused
route-specific overrides are refused. Use an exact installed pack selection.

- GSDM annual: required maximum_duration_s (s), eaf (dimensionless) or
  mean_elevation_m (m); smooth_fraction and rough_fraction (dimensionless)
  for durations above one hour. Manual route requires maf (dimensionless).
  Native route uses the annual EPW grid; point-epw requires epw_mm (mm) and
  a point-area input. Factor policy defaults to full_precision; the explicit
  worksheet_eaf_2dp alternative is available.
- GTSMR: explicit coastal, inland or swwa zone and matching season. Manual
  route requires epw_mm (mm), daf and taf (dimensionless); native route uses
  the native EPW/DAF/TAF grids. No manual/native mixed factor fallback.
- GSAM annual: explicit coastal or inland zone, standard source durations
  and `--gsam-eligibility-reference` identifying reviewed eligibility evidence.
  Manual route requires summer_epw_mm (mm), autumn_epw_mm (mm) and taf
  (dimensionless, already modified); native route uses the three prepared
  grids. Exact-node lookup is the default; explicitly choose
  `--gsam-interpolation log-area` for reviewed adjacent-node interpolation.
  `calculate` may write an editable candidate worksheet with `--report-docx`.
  Use the GSAM and vector resources in the verified complete profile.
  See [GSAM qualification](GSAM_QUALIFICATION.md).
- Manual area avoids optional GIS dependencies. Spatial inputs use the existing
  resolver and library coordinate transformation into EPSG:4283 for native
  averaging; point+area never uses native polygon averaging. Vector paths
  resolve relative to the request or JSONL file. Supply area evidence explicitly.
- Preserve request, route, exact selected pins, geometry identity and engine
  records including native counts/coverage and raw/adjusted/rounded depths.
  Output is a preliminary_candidate receipt, not an AssessmentResult:
  the common contract forbids depth results with unresolved applicability.
  All runs require review; point-area remains uncertain and other inputs
  remain not_assessed. No inferred eligibility, adoption or envelope.
- Unsupported GSDM durations and unsupported raw GTSMR durations are recorded
  as blocked; supported durations are retained where possible. GTSMR engine
  errors (including missing table brackets) refuse the whole requested supported
  duration set. Missing/incompatible/unadmitted data has its existing exit code.

```sh
pmp-toolkit calculate request.json --config project.json --route manual --area-evidence worksheet
pmp-toolkit batch requests.jsonl --config project.json --route manual --area-evidence worksheet
```

A JSONL batch contains one complete request document per physical line.
All requests share CLI route/zone/policy and config; each has its own
catchment, durations and evidence-backed overrides. Retain line order and
individual validation/provider errors. Nested/overlapping catchments can be
evaluated independently; no aggregation, partition or routing inference.

## Editable assessment reports

For one assessment, pass `--report-docx assessment.docx` to `assess` or
`assess-polygon`. The report lists decisions, depths and limitations before
the evidence register. Add `--full-worksheet` to expand every evidence field.
Both views leave the JSON records unchanged. See [reporting](REPORTING.md).

## Independent polygons from a CSV

Use `assess-polygon --features-csv` when several catchments in one layer
share a project and assessment settings. Each row selects one polygon by
its exact ID, including any leading zeros in text IDs. The command loads
the verified national rules once and applies the same eligibility and
calculation checks as a separate `assess-polygon --feature-id` call for
each row. Repeating `--feature-id` without a CSV still selects one union.

For eligibility alone, save a UTF-8 file named `sites.csv` with one column.

```csv
feature_id
001
002
```

```sh
pmp-toolkit assess-polygon catchments.gpkg --config project.json --layer catchments --id-field site_id --features-csv sites.csv --method gsdm --season annual --duration-s 3600 --eligibility-only
```

In Python, `AssessmentSession.assess_batch` returns a `BatchResult`.
Use `batch.record()` for the same JSON object as the CLI and `batch.exit_code`
for its aggregate process status. The v1 document contains `kind`
(`australian_rule_assessment_batch`), `schema_version` (1) and ordered `rows`.
Each row carries `line`, `feature_id`, `exit_code` and either `run` or an error
with `status` and `message`. Coverage failures can also include `coverage`.
A batch status of 8 means at least one row has a nonzero code. Inspect
each row before using its result. This document differs from the single
[assessment result envelope](COMMON_CONTRACTS.md#wire-schema).

Add `--summary-csv summary.csv` to write a new UTF-8 file alongside
the full JSON on stdout. This option requires `--features-csv`. An existing
file is never overwritten. Choose a different file for stdout redirection.

The summary follows input order. Each method, season and zone has one
row per duration decision. An unresolved case without decisions has a
blank duration. An input error has one row with its status and reason.
`exit_code` applies to the feature. An `assessed` status means a run was
returned, even if blocked. Read `applicability` and `reason` for the duration,
and `case_calculation`, `case_availability`, `review` and `diagnostics` for
the whole case. Depth columns retain each stage separately. Raw components
are a JSON object in millimetres. Blank fields indicate absent values.

Import `feature_id` as text to retain leading zeros. Formula-like text and
text beginning with an apostrophe after trimming leading whitespace are
prefixed with one apostrophe in the CSV. Use `line` to recover exact IDs
and full evidence from the JSON.

For calculation, replace `--eligibility-only` with `--area-evidence` and
a reviewed reference for the layer. Supply any GSDM factors in the CSV.
See the [worked batch example](PRACTICAL_WORKFLOW.md#3-multiple-independent-catchments-and-duration-envelopes).

- The CSV limit is 4 MiB. Use unique headers and a unique, nonblank
  `feature_id` in every row. Columns may appear in any order.
- Optional columns are `mean_elevation_m`, `eaf`, `smooth_fraction`,
  `rough_fraction` and `input_evidence`. Use either elevation or EAF per
  row. Supply both fractions when required. Include an evidence locator
  for each row with factors. Empty fields supply no value.
- The polygon file, layer, ID field, method, season, durations, area
  evidence and data selection apply across the table. A CSV cannot be
  combined with `--feature-id`, command-line terrain factors, `--input-evidence`,
  `--wa-transition`, `--report-docx`, `--run-json` or `--result-json`.
- The JSON output has kind `australian_rule_assessment_batch` and an ordered
  `rows` array. Each row retains the CSV line number, `feature_id`, `exit_code`
  and either a full `run` or an error status and message. A missing ID in
  the layer or invalid factor value does not discard neighbouring results.
  Missing required evidence or factors never triggers an inferred value.
- Malformed CSV structure, unknown headers and blank or duplicate identifiers
  fail the whole table with exit 2 before assessment. A completed batch
  exits 8 if any row has a nonzero status. Review each row and its
  duration decisions. For a canonical scenario input or editable report,
  use the single-feature command for the selected ID.

## Duration envelope and gross rainfall

`envelope` replays a GTSMR request containing the selected standard preliminary
durations (include 24 h, not 12 h). Supply exactly one of `--gsdm-request` or
`--no-gsdm-reason`, and explicit case and eligibility references. The requests
must identify the same catchment and season and use the same selected pack
profiles and area evidence. Both must have completed all requested preliminary
durations. The command rejects screening inputs. Eligibility is supplied by
the caller, not independently established by this workflow. Both requests
use the specified manual or native route; factor policy applies to GSDM only.

```sh
pmp-toolkit envelope long.json --config project.json --route manual --zone coastal \
  --area-evidence worksheet --no-gsdm-reason "Outside qualified GSDM scope" \
  --case-reference case-a --eligibility-reference reviewed-case-a
```

The default 12 h policy is omit. For the bounded diagnostic workflow use a supplied
manual depth with `--twelve-hour-reference` and `--twelve-hour-depth-mm` (provided
policy). Explicit interpolate/extrapolate also require a reference, but remain
diagnostic options rather than an automatic recommended method. The existing
engine enforces anchor and monotonic constraints; the result is a provisional fit,
never automatic adoption. See [duration envelope](DURATION_ENVELOPE.md) and #20.

`storm` takes an explicitly chosen gross depth and depth identity, not an
automatically selected stage of the assessment. Select the method, season,
area, duration, pattern ID and timestep. For GTSMR specify the zone and, for
a nearest-area tie, the standard area. The installed temporal catalogue determines
available season/duration groups independently of the preliminary depth table;
no automatic annual/summer substitution is performed. Historical and externally adjusted
scenario depths are distinct receipts; no climate multiplier, ARF or losses
are applied by this command.

```sh
pmp-toolkit storm --config project.json --method gsdm --season annual \
  --area-km2 10 --duration-s 3600 --timestep-s 300 --gross-depth-mm 100 \
  --pattern-id reviewed-pattern --depth-kind historical \
  --depth-reference selected-depth --eligibility-reference reviewed-case
```

The output retains the exact temporal resource reference, selected pattern,
interval edges, depths, explicit depth and eligibility references, and review
status. It does not represent scientific qualification or model-specific export.

## Generate a storm from an assessed polygon

Save the audit with `assess-polygon --run-json run.json`. Inspect the cases
under `run.result.cases`, including any refused alternatives. Use the exact
case ID from that file and a pattern ID from the selected catalogue. The
following placeholders show the annual GSDM route.

```sh
pmp-toolkit storm-from-assessment run.json --config project.json \
  --case-id gsdm:annual:0:zone:short-duration --duration-s 3600 \
  --depth-stage preliminary_rounded_mm --timestep-s 300 \
  --pattern-season annual --pattern-id reviewed-pattern \
  --eligibility-reference "Reviewed case and pattern, worksheet 7"
```

Only use trusted audit files. Replay reopens the original polygon, so keep
the source files accessible. A bare `--result-json` document lacks the
catchment receipt and calculation traces. The audit must match the project
profiles, geometry, source files, GIS environment and selected calculation.
The CLI emits a gross rainfall candidate with a reference to the canonical
result digest, geometry, case, duration and stage. Keep the audit alongside
it. No engineering adoption, climate adjustment or spatial placement occurs.

Annual GSDM uses the annual selection. GTSMR uses an explicit catalogue
season. For a Coastal annual depth, select summer explicitly when required
by the catalogue. Use `--standard-area-km2` for a catalogue tie. Absent
stages, partial cases and screening inputs are refused. Continue using the
[separate scenario workflow](#climate-scenario-replay) for climate adjustments.

## Climate scenario replay

`scenario` reads a canonical common-contract `assessment_result` JSON document
(from `result_to_json`), not a preliminary candidate, envelope or scenario receipt.
Select one complete historical case, the gross depth stage, documented historical
baseline period, evidence and explicit scenario ID. Select an exact pinned rate
resource through the existing local config/index mechanism. Climate profiles may
be separately versioned from the historical assessment: historical resource
references and the original document hash are retained, not replaced by the
selected climate profiles. The CLI validates the historical document structure;
it does not rerun or independently authenticate that historical assessment.

Choose either an explicit global warming value with its reference period and
source evidence, or an exact SSP, horizon and lower/central/upper temperature
choice from the installed projection resource. Select the rainfall-rate bound
independently. Supply the historical-baseline temperature offset in degrees C
(historical temperature minus reference temperature); matching periods require
zero. A different period requires explicit offset evidence.

```sh
pmp-toolkit scenario historical.json --config project.json \
  --case-id reviewed-case --depth-stage adjusted_mm --baseline 1961 1990 \
  --historical-evidence "Historical source" edition "review reference" \
  --scenario-id future --rate-choice central --baseline-offset-c 0 \
  --ssp SSP2-4.5 --horizon 2081 2100 --temperature-choice central
```

Each evidence option takes SOURCE EDITION and optional REVIEW reference.
For manual warming use `--warming-c`, `--warming-reference START END` and
`--warming-evidence` instead of the projection options. Repeat `--duration-s`
to select a subset of existing durations. The existing climate API refuses
unlisted durations unless an explicit development-only approximation and
evidence are supplied. Unreviewed inputs require `--development-only`;
synthetic pack reading additionally requires `--allow-synthetic`. A review
reference is a caller attestation, not independent scientific admission.
The command retains the original historical assessment, all scenario-depth
records, reference offsets, uncertainty choices, resource references and
crossing diagnostics. No automatic adoption, second uplift, loss or storm
rescaling is performed. Model export and reporting remain separate consumers.

### Compare multiple scenarios

Use `scenario-compare` to replay one historical case against several exact
published projections. Each repeated `--scenario` takes six values in this
order: ID, SSP, horizon start year, horizon end year, temperature choice and
rainfall-rate choice. Use `lower`, `central` or `upper` for each choice.

```sh
pmp-toolkit scenario-compare historical.json --config project.json \
  --case-id reviewed-case --depth-stage adjusted_mm --baseline 1961 1990 \
  --historical-evidence "Historical source" edition "review reference" \
  --baseline-offset-c 0 --duration-s 3600 --duration-s 86400 \
  --scenario near SSP2-4.5 2021 2040 lower central \
  --scenario late SSP2-4.5 2081 2100 central upper \
  --report-docx comparison.docx > comparison.json
```

The durations in this example must both exist in the selected case. IDs must
be unique. Rows are sorted by ID. Each retains its projected depths
and crossings or its requested choices and refusal, including invalid years
and unknown temperature or rate choices. The command writes the comparison even when a
scenario is refused and returns exit 8 in that case. The optional Word report
uses the same comparison. The original assessment, data pins, offset evidence
and separate temperature and rate choices remain in the JSON receipt. The
historical percentage change is unavailable when the source depth is zero.

## Exit codes

Successful commands emit JSON to stdout (help/version retain their existing format).
Operation errors emit a JSON status and message to stderr without a success document.
Argument parser errors use its ordinary usage diagnostic. Native-grid coverage refusals
retain provider centre, valid, NoData and invalid counts in the structured error;
no partial raster mean or candidate is substituted.

| Code | Meaning |
| --- | --- |
| 0 | Requested operation succeeded; not a scientific acceptance |
| 2 | Invalid command or input/configuration |
| 3 | Missing selected pack/resource/index |
| 4 | Incompatible resource/selection |
| 5 | Ambiguous selection |
| 6 | Not admitted (including synthetic without explicit opt-in) |
| 7 | Other pack integrity or I/O failure |
| 8 | Partial or blocked candidate, or at least one failed batch row |

Retain the request, config, trusted index digests and exact installed wheel identity for
replay. Output may include local paths and source metadata; do not publish authorised-local
receipts or data without permission. See [runtime data](RUNTIME_DATA.md) for trust,
compatibility and scientific admission requirements.

## Qualified-rule assessment (Python API)

`workflow.assess_with_rules` connects the existing GIS `ZoneRule` and
`evaluate_candidates` interfaces to the common `AssessmentResult` and preliminary
engines. This is an optional-GIS Python API, not a new rule-file format or
national applicability table. Supply qualified rules from the responsible
provider, the exact installed registry selection and a qualification reference.
The adapter checks rule resource identities but cannot authenticate the
scientific qualification or the provider's construction of the rule geometries.

Unspecified methods and seasons discover the dimensions present in the supplied
rules; unspecified durations use each zone's qualified duration axis. The
result preserves all decisions, including absent/uncertain/ineligible durations
and overlapping zones. Absent rules default to not assessed; the provider may
supply an explicit per-method/season absent_zone_availability mapping for missing,
incompatible or unadmitted cases. It never chooses a governing result. Pass explicit
`CandidateOptions` per (Method, Season, zone ID) to calculate eligible cases;
without options an applicable case stays blocked. Method-specific overrides
are applied only to that method; use separate requests for different seasonal
manual factors. Only applicable durations may contain depths. An applicable
case with excluded durations is partial; consult the per-duration decisions.
Manual or point-area screening without a real polygon cannot establish
applicability. For GSAM, supply independently qualified scoped rules and
explicit GSAM options. Conditional durations without a native preliminary
route remain blocked or partial; other applicable ordinary results are
retained. The national `assess` and `assess-polygon` routes do not enable
automatic GSAM calculation. The explicit `--wa-transition` route preserves
eligible Coastal GTSMR while withholding Inland GSAM without separate
WA-specific qualification. See [WA transition assessment](WA_TRANSITION.md);
inspect incomplete status 8 and per-method diagnostics. Existing candidate, envelope and storm
receipt contracts retain separate depth stages.

## Public profile assessment

Install the compatible Toolkit with the GIS extra and extract the
[complete ZIP](DATAPACK.md#use-datapack-v140). The
following request generator uses the current v1 API. Supply a real,
independently reviewed single-feature polygon GeoPackage named
`catchment.gpkg` with layer `catchment` in the working directory. This is
a user-input example, not a published worked-example result.

```python
from pathlib import Path

from pmp_toolkit.core.codec import request_to_json
from pmp_toolkit.core.models import (
    AssessmentRequest,
    Method,
    Season,
    SeasonKind,
    VectorCatchment,
)

request = AssessmentRequest(
    VectorCatchment("catchment.gpkg", layer="catchment"),
    methods=(Method.GSDM, Method.GTSMR),
    seasons=(Season(SeasonKind.ANNUAL),),
)
Path("request.json").write_text(request_to_json(request), encoding="utf-8")
```

```sh
pmp-toolkit inspect request.json --config project.json
pmp-toolkit assess request.json --config project.json
```

The second command uses the bundled rule resource (no sidecar required) and
is eligibility-only. Review the exact per-duration decisions and unsupported
cases; do not infer that all durations, methods or seasons are eligible.
For a supported annual GTSMR case, create a separate request selecting
`methods=(Method.GTSMR,)`, `durations_s=(86400,)` and the same polygon
and season; save it as `long.json`. For a documented physical-area basis:

```sh
pmp-toolkit assess long.json --config project.json --route native --area-evidence surveyed-catchment
```

Replace the evidence locator with the actual catchment-area review record.
Native GTSMR factor extraction requires complete native grid coverage.
For GSDM calculation, add explicit evidenced manual mean elevation or EAF
and, for durations above one hour, smooth/rough fractions as required by
the engine (see [GSDM](GSDM.md) and the preliminary replay above).
Do not invent terrain inputs; automatic DEM extraction/classification
is deferred. The rule loader supplies a conservative automatic duration
limit for applicable requested durations. Manual factor pathways require
the stated overrides and one explicit season. Separate preliminary
candidate replay from source-backed `assess` results.

The output retains assessment and rule decisions plus calculation receipts;
a partial or blocked case is not a silently substituted depth.
Continue with explicitly selected envelopes, temporal/spatial rainfall,
reports and [checked gross model exports](MODEL_EXPORTS.md). No automatic
governing depth or site adoption. See the [practical integrated workflow](PRACTICAL_WORKFLOW.md)
for the direct polygon API/CLI and separate evidence-bound GSAM route.

### Polygon factor evidence

The Python, single-polygon and independent-feature paths require each
input evidence reference to accompany at least one supplied GSDM factor.
Omit the reference for eligibility-only runs. Supply either mean elevation
or EAF. A conflicting pair or an unbound reference is invalid input.
Independent CSV batches retain each bad row with code 2, process the other
rows and return code 8 for a mixed outcome. Missing required calculation
factors still produce blocked cases.
