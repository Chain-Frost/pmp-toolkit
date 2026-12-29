# Common assessment contracts (WP02 / #4)

**Provisional v1 proposal.** This PR provides pure Python immutable request/result models and strict JSON round trips; it is not a scientific calculation or dataset admission. Review before freezing the public interfaces. The datapack envelope/resource schemas remain coordinated with #6 and #28, not independently defined here.

## Input contract

- Four discriminated catchment inputs: vector file/layer and optional stable IDs; WKT with explicit CRS; coordinate plus area; manual area. Vector feature selection, multipart policy, actual CRS validation, coordinate transforms and polygon area are WP03. An unspecified vector selection must not silently dissolve multiple features. Point/area is screening, not surveyed geometry. Coordinate `x,y` are explicit GIS order (longitude, latitude for geographic data), never an outlet; outlet delineation is future scope. Optional circle or ellipse is an explicit approximation; ellipse major/minor axis ratio >=1, orientation degrees clockwise from local north in [0,180). Zero area is an explicit point estimate subject to method eligibility, not a zero-area polygon.
- SI-aligned explicit field units: area km², rainfall depth mm, durations positive integer seconds. Native duration selection uses None; no default extrapolation. Methods/seasons None means select applicable candidates, not a single automatic winner. Requested sequences are ordered, nonempty and unique if supplied. Monthly season requires a calendar month; eligible season/zone rules are later method-specific logic. GTSMR summer/annual semantics must be resolved from sources, not conflated in these types.
- Manual overrides require parameter ID, finite value, explicit unit, evidence ID and reason, optionally method-scoped. Method-specific factor ranges, precedence and conflicting global vs method overrides require the responsible method's validation; this contract does not admit arbitrary overrides for calculation.
- Optional pinned pack/profile references identify exact `pack_version`, `profile` and `manifest_sha256` (matching the detached index in [Datapack PR #1](https://github.com/Chain-Frost/pmp-datapack/pull/1)). Multiple explicit profiles are allowed; conflicting hashes for the same version/profile reject. Profile dependency and cross-version compatibility are validated by WP04, not inferred here. An empty tuple does not authorise latest/network resolution; the provider must explicitly resolve installed data or report missing/unavailable.

## Result contract

Return distinct method/zone/season cases with stable case IDs; do not drop blocked candidates or combine method results. Independent axes: applicability, resource availability, calculation status and engineering review/adoption. Partial calculations are explicitly distinct from fully computed cases; no fabricated depth for blocked/not-run/failed cases. Each computed/partial case must be applicable; any unresolved boundary requires separate method-level review/decision. A case may have diagnostics and parameter values without depths. A calculated candidate is not an adopted engineering value. Adoption requires explicit reference and adopted values, not an automatic rounding action.

Account for each explicit method in the result. Explicit seasons constrain returned cases. When both are explicit, account for every requested method/season pair, including ineligible or blocked pairs, using a null zone when it is unresolved. Automatic method selection can return no candidate for a season, with diagnostics from the selection workflow. Multiple distinct zones for a pair may each have a case. Explicit durations constrain returned estimates. A computed case covers every requested duration, and every depth estimate includes at least one calculation stage. A partial case can omit durations or carry incomplete stages, with the reason reported by the producing workflow. A dimension left as None is resolved by the applicable method or selection workflow.

Keep raw components (e.g. smooth/rough DDA), adjusted unrounded, preliminary rounded, candidate envelope and explicitly adopted depths separate; not every stage is meaningful for every method. No forced rounding or interpolation at the common boundary. Durations, stages, units and permitted combinations are qualified by each method. Results record the Toolkit distribution version and resource references (pack/profile identity, resource ID/version, payload schema ID, file SHA-256, source IDs and notice paths). Before engineering release WP03/#20 must record the resolved catchment geometry/area, input identity and exact build evidence as well; a user path alone is not reproducibility evidence. Full source/rights/validation records live in canonical pack manifests, not duplicated or asserted by the assessment models. #6 resolves and validates them and reports missing/unadmitted inputs. A digest alone proves identity, not permission or scientific qualification.

## Wire schema

`pmp_toolkit.core.codec` exposes request/result JSON encode/decode with a distinct envelope `schema_version: 1`, `kind: assessment_request|assessment_result`, and `payload`. Payload keys are explicit, including null for unavailable optional values; arrays reconstruct immutable tuples. Reject unknown/missing/duplicate fields, unsupported envelope versions, nonfinite numbers, nonzero values that underflow to zero, numeric booleans and invalid enum values. Output uses sorted keys and no NaN. This assessment schema version is separate from the pack/profile and per-resource schemas. No Python-specific pickle or arbitrary executable data. Validate input size at untrusted file/CLI boundaries in #16; this codec accepts an in-memory JSON string, not an archive reader.

The v1 wire contract uses the declared model types. Extensions through Python model subclasses require a separate contract.

Example (synthetic, no scientific values):

```python
from pmp_toolkit.core.codec import request_from_json, request_to_json
from pmp_toolkit.core.models import AssessmentRequest, ManualCatchment, Method

request = AssessmentRequest(ManualCatchment(10.0), methods=(Method.GSDM,))
assert request_from_json(request_to_json(request)) == request
```

## Cross-repo interface handoff

- The identity projection matches [Datapack PR #1](https://github.com/Chain-Frost/pmp-datapack/pull/1) at `4de631314ec515c3733cfed66097c3d85192378a`. `PackReference` uses index `pack_version`, `profile` and `manifest_sha256`. `ResourceReference` projects resource `id`, `version`, `schema`, `files[path].sha256` and `source_ids`. Resolve and deduplicate notice paths through the manifest's source records. Resource references store the paths in sorted order for consistent comparisons. Results enforce one manifest hash per resolved version/profile and one identity per resource ID in that manifest. This also applies when the request leaves packs unspecified. #6 owns validated manifest and index handling, compatibility, profile dependency resolution, admission and verification. Confirm the provider handoff jointly before freezing the provisional contract.
- #5 owns resolved layer/feature selection, validated CRS, resolved geometry fingerprint, area method and geometry/area used in a run. A path or the raw request alone cannot identify a resolved catchment. Keep the representation provisional until #5 can verify it for vector, WKT, screening and manual inputs. #7 selects applicable method cases. #8/#10/#11/#12/#13/#14/#15 populate stages and implement scientific validation. #16 handles config-file input, reports and path privacy.
- `toolkit_version` records the installed distribution version. #20 release evidence also needs the exact source commit and wheel digest, plus the resolved input and dataset identities. Builds from different commits can share the same development version.
- This PR does not resolve exact 500/1000 km² limits, zone rules, factor ranges, source rights, source digitisation, data-pack security or calculations. Do not claim engineering capability based on these models.

## Declared engineering units

Use the numeric constructors for canonical data. For labelled Python inputs, select a
quantity factory explicitly. The resulting request uses the same v1 fields and validation.

```python
from pmp_toolkit.core.models import AssessmentRequest, ManualCatchment
from pmp_toolkit.core.units import Quantity

area = Quantity(2500, "ha", kind="area")
request = AssessmentRequest.from_quantities(ManualCatchment.from_quantity(area), durations=(Quantity(24, "h"),))
assert request == AssessmentRequest(ManualCatchment(25.0), durations_s=(86400,))
converted = area.to("km2")
assert converted.supplied is area and converted.value_in("km²") == 25
```

| Input | Accepted scales | Canonical representation |
| --- | --- | --- |
| Area | m², ha, km² | km² |
| Duration, timestep, elapsed edge | s, min, h | whole seconds |
| Rainfall depth, EPW, elevation | mm, cm, m, km, in | mm for depths and EPW, m for elevation |
| Volume | L, m³, mm km² | mm km² for raw spatial volumes |
| Terrain proportion or adjustment factor | %, fraction, 1, dimensionless, m/m | dimensionless |
| Intensity (standalone conversion) | mm/s, mm/min, mm/h | never treated as a depth |

The [Ryan Tools conventions](https://github.com/Chain-Frost/ryan-tools/blob/9f240b117fe0be5a4e7b18c416438963cfc30e01/ryan_library/functions/engineering_units.py)
apply to shared labels. See [the supported aliases](../src/pmp_toolkit/core/units.py).
Only listed spellings are accepted. `value_in` accepts a same-scale alias and returns
None for other scales. Use `to` for explicit conversion. Keep its returned declaration
with project evidence when the original units matter. Canonical model objects, CLI flags
and v1 JSON retain their existing units and do not store the original declaration.
[Historical CSV](HISTORICAL.md) retains the original depth text, unit and precision.

Declare `kind` when passing data between workflows. Supported kinds are `area`,
`duration`, `rainfall_depth`, `rainfall_intensity`, `epw`, `elevation`, `volume`,
`terrain_fraction`, `maf`, `daf`, `taf` and `eaf`. With no kind, the receiving
field supplies the meaning. Units alone cannot distinguish rainfall from elevation.
For example, `ManualOverride.from_quantity("rough_fraction", Quantity(25, "%", kind="terrain_fraction"), "survey", "mapped terrain", method=Method.GSDM)`
records 0.25. Method routes, evidence and validity limits still apply.

Use `PointAreaCatchment.from_quantity` for screening. Coordinates retain their CRS.
`StormRequest`, `SubareaGrossDepth`, `SubareaRainfall`, `ParentGrossTarget` and
`GrossStorm` provide keyword-only `from_quantities` factories. Preserve explicit
clock edges and gross depths. No intensity integration, losses, climate adjustment,
resampling, ARF or frequency transformation is inferred from units. Conversion
uses exact scale factors before casting to the target numeric representation.
Ryan Core supplies exact conversions. Toolkit restricts accepted labels and checks quantity kinds.
Pint loads on the first change of scale. Numerical engines continue to use canonical numbers.

### Prepared resource audit (PMP-U6)

Checked against [Datapack's inventory](https://github.com/Chain-Frost/hydrology-datapack/blob/efff8dde394012ebcee0fdf72934d7ee6faf64b0/docs/DISTRIBUTION_CANDIDATE.md)
and [GSAM preparation records](https://github.com/Chain-Frost/hydrology-datapack/blob/efff8dde394012ebcee0fdf72934d7ee6faf64b0/docs/GSAM_PREPARATION.md).
Prepared manifest labels remain strict. User aliases do not authorize reinterpretation.

| Reader | Required declaration |
| --- | --- |
| GSDM, GTSMR, GSAM depth tables and EPW grids | mm |
| GSDM template and Table 2 | m and mm respectively |
| TAF and DAF grids | dimensionless |
| PMP temporal pattern loader | dimensionless fractions, checked before selection |
| GSAM pre-burst | percent of burst |
| ARR scenario rates, projections and monthly changes | %/degC, degC and % respectively |

The published complete 1.2.0 manifest distributed with v1.3.0
(SHA-256 `53acfa976a87447a603f170580648f37b17e5665279fcd258a5734a2ae8e6363`)
declares `dimensionless fractions` for GSDM/GTSMR and `fraction` for GSAM.
The loader also accepts the synthetic fixture label `dimensionless`.
The audit checked all 27 manifest entries against the pinned index and exercised
the three temporal labels in synthetic installs. Packaging and
source-to-manifest verification are tracked in [Datapack #39](https://github.com/Chain-Frost/hydrology-datapack/issues/39).

### Ryan package interoperability

Ryan Core owns dimensional conversion, strict real and integer validation,
streaming vector fingerprints and exclusive publication of a new installed
profile. A concurrent installer must supply a fully verified matching profile.
Existing report transactions retain their multi-file cleanup rules.

Toolkit annual rainfall probabilities are fractions. Ryan Hydrology event
labels use percentages. Use the explicit conversion before calling
`estimate_rainfall`. For example, 1 in 100,000 is 0.001 percent and 0.00001
as a fraction. A conversion does not confer method eligibility.

```python
from ryan_hydrology.functions.hydrology.event_frequency import (
    aep_from_one_in_x,
    aep_percent_to_fraction,
)

aep = aep_percent_to_fraction(aep_from_one_in_x(100_000))
```

Ryan Hydrology is only needed for this interchange example and development
checks. Keep gross rainfall depths, clock edges and source evidence intact.
AEP conversion has no effect on durations, areas, rainfall factors or losses.

For Ryan Spatial comparisons, use `Affine(*result.affine).to_gdal()` to pass
the transform in GDAL order. Preserve the original CRS, pixel origins and
NoData. Grid compatibility alone does not establish complete catchment
coverage. Native PMP sampling also requires unscaled values and an explicit
matching CRS. The Toolkit GIS extra remains independent of native GDAL bindings.
