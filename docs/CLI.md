# CLI and project replay (WP14 / #16)

The pre-alpha CLI manages locally prepared packs and validates the common assessment
request wire contract. The CLI also supports explicitly selected preliminary
candidate replay and independent JSONL batch requests; this is not a formal applicability
assessment or an adopted PMP estimate. Provisional envelopes and gross rainfall series
can be replayed explicitly, alongside separately selected climate scenario replay.

## Offline prepared data

Obtain the prepared profile archive, detached index and independently reviewed index
SHA-256. The digest below is a placeholder; do not derive trust from the downloaded
index itself.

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
pmp-toolkit scenario historical.json --config climate-project.json \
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
applicability. Existing candidate, envelope and storm receipt shapes are unchanged.

## Remaining WP14 scope

CLI automatic applicability requires the source-backed rule mapping/loader from
#7/#25. Climate replay is available with explicitly selected historical cases
and appropriate admitted inputs. Reporting and model-specific exports remain
separate consumers.
Coordinate completed scenario contracts (#15), reports (#17) and exports (#18). Do not introduce another
installer, scientific calculator or data authority.
