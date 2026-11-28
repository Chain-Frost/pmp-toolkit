# Common assessment contracts (WP02 / #4)

**Provisional v1 proposal.** This PR provides pure Python immutable request/result models and strict JSON round trips; it is not a scientific calculation or dataset admission. Review before freezing the public interfaces. The datapack envelope/resource schemas remain coordinated with #6 and #28, not independently defined here.

## Input contract

- Four discriminated catchment inputs: vector file/layer and optional stable IDs; WKT with explicit CRS; coordinate plus area; manual area. Vector feature selection, multipart policy, actual CRS validation, coordinate transforms and polygon area are WP03. An unspecified vector selection must not silently dissolve multiple features. Point/area is screening, not surveyed geometry. Coordinate `x,y` are explicit GIS order (longitude, latitude for geographic data), never an outlet; outlet delineation is future scope. Optional circle or ellipse is an explicit approximation; ellipse major/minor axis ratio >=1, orientation degrees clockwise from local north in [0,180). Zero area is an explicit point estimate subject to method eligibility, not a zero-area polygon.
- SI-aligned explicit field units: area km², rainfall depth mm, durations positive integer seconds. Native duration selection uses None; no default extrapolation. Methods/seasons None means select applicable candidates, not a single automatic winner. Requested sequences are ordered, nonempty and unique if supplied. Monthly season requires a calendar month; eligible season/zone rules are later method-specific logic. GTSMR summer/annual semantics must be resolved from sources, not conflated in these types.
- Manual overrides require parameter ID, finite value, explicit unit, evidence ID and reason, optionally method-scoped. Method-specific factor ranges, precedence and conflicting global vs method overrides require the responsible method's validation; this contract does not admit arbitrary overrides for calculation.
- Optional pinned pack/profile references identify exact `pack_version`, `profile` and `manifest_sha256` (matching the detached index in [Datapack PR #1](https://github.com/Chain-Frost/pmp-datapack/pull/1)). Multiple explicit profiles are allowed; conflicting hashes for the same version/profile reject. Profile dependency and cross-version compatibility are validated by WP04, not inferred here. An empty tuple does not authorise latest/network resolution; the provider must explicitly resolve installed data or report missing/unavailable.

## Result contract

Return distinct method/zone/season cases with stable case IDs; do not drop blocked candidates or combine method results. Independent axes: applicability, resource availability, calculation status and engineering review/adoption. Partial calculations are explicitly distinct from fully computed cases; no fabricated depth for blocked/not-run/failed cases. Each computed/partial case must be applicable; any unresolved boundary requires separate method-level review/decision. A case may have diagnostics and parameter values without depths. A calculated candidate is not an adopted engineering value. Adoption requires explicit reference and adopted values, not an automatic rounding action.

Keep raw components (e.g. smooth/rough DDA), adjusted unrounded, preliminary rounded, candidate envelope and explicitly adopted depths separate; not every stage is meaningful for every method. No forced rounding or interpolation at the common boundary. Durations, stages, units and permitted combinations are qualified by each method. Results record the Toolkit distribution version and resource references (pack/profile identity, resource ID/version, payload schema ID, file SHA-256, source IDs and notice paths). Before engineering release WP03/#20 must record the resolved catchment geometry/area, input identity and exact build evidence as well; a user path alone is not reproducibility evidence. Full source/rights/validation records live in canonical pack manifests, not duplicated or asserted by the assessment models. #6 resolves and validates them and reports missing/unadmitted inputs. A digest alone proves identity, not permission or scientific qualification.

## Wire schema

`pmp_toolkit.core.codec` exposes request/result JSON encode/decode with a distinct envelope `schema_version: 1`, `kind: assessment_request|assessment_result`, and `payload`. Payload keys are explicit, including null for unavailable optional values; arrays reconstruct immutable tuples. Reject unknown/missing/duplicate fields, unsupported envelope version, nonfinite numbers, numeric booleans and invalid enum values. Output uses sorted keys and no NaN. This assessment schema version is separate from the pack/profile and per-resource schemas. No Python-specific pickle or arbitrary executable data. Validate input size at untrusted file/CLI boundaries in #16; this codec accepts an in-memory JSON string, not an archive reader.

Example (synthetic, no scientific values):

```python
from pmp_toolkit.core.codec import request_from_json, request_to_json
from pmp_toolkit.core.models import AssessmentRequest, ManualCatchment, Method

request = AssessmentRequest(ManualCatchment(10.0), methods=(Method.GSDM,))
assert request_from_json(request_to_json(request)) == request
```

## Cross-repo interface handoff

- #28 and #6 agree detached trusted index, pack version/profile, manifest checksum, resource ID/version/schema ID, resource SHA-256 and source/notice references. The current identity projection matches the proposed Datapack PR #1 manifest at `1fd1ddbac24f66a4111006085617b4f3b01c4ba0`: `PackReference` uses index `pack_version`, `profile`, `manifest_sha256`; `ResourceReference` projects resource `id`, `version`, `schema`, the `files[path].sha256` and source IDs/notice paths from the source records. These are not new required manifest keys. Manifest contents, compatible Toolkit versions, profile dependencies, archive sizes, paths, trust, admission and validation are their responsibility. The common `PackReference`/`ResourceReference` are proposed identity projections only; do not use them as the manifest or proof of admission. Confirm names and supported schema-version representation jointly before freeze.
- #5 resolves geometry and screen approximation; #7 selects all applicable method cases; #8/#10/#11/#12/#13/#14/#15 implement scientific validation and populated stages. #16 handles config file input, reports and path privacy. #20 verifies installed compatibility and source replay.
- This PR does not resolve exact 500/1000 km² limits, zone rules, factor ranges, source rights, source digitisation, data-pack security or calculations. Do not claim engineering capability based on these models.
