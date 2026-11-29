# CLI and project replay (WP14 / #16)

The pre-alpha CLI manages locally prepared packs and validates the common assessment
request wire contract. It does not calculate PMP, resolve catchment geometry, qualify
manual factors, or generate storms yet. Numerical dispatch and batch assessment follow
integration of the applicable method engines and qualified resource decoders.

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
No GIS dependency is imported by the CLI's current operations.

## Exit codes

Successful commands emit JSON to stdout (help/version retain their existing format).
Operation errors emit a JSON status and message to stderr without a success document.
Argument parser errors use its ordinary usage diagnostic.

| Code | Meaning |
| --- | --- |
| 0 | Requested operation succeeded; not a scientific acceptance |
| 2 | Invalid command or input/configuration |
| 3 | Missing selected pack/resource/index |
| 4 | Incompatible resource/selection |
| 5 | Ambiguous selection |
| 6 | Not admitted (including synthetic without explicit opt-in) |
| 7 | Other pack integrity or I/O failure |

Retain the request, config, trusted index digests and exact installed wheel identity for
replay. Output may include local paths and source metadata; do not publish authorised-local
receipts or data without permission. See [runtime data](RUNTIME_DATA.md) for trust,
compatibility and scientific admission requirements.

## Remaining WP14 scope

Implement the typed assessment dispatch, manual-factor and native EPW route selection,
GIS/area receipts, applicable cases and partial/blocked results after the method interfaces
are integrated; then implement per-catchment batch error isolation and storm output.
Coordinate scenarios (#15), reports (#17) and exports (#18). Do not introduce another
installer, scientific calculator or data authority.
