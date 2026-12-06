# Prepared data distribution

[Chain-Frost/hydrology-datapack](https://github.com/Chain-Frost/hydrology-datapack) is the canonical repository for prepared Australian hydrological reference data, including BoM PMP, ARR and qualified GIS resources. Datapack versions are independent of Toolkit versions. Datapack owns canonical preparation, verification and release packaging. Toolkit owns the registry, installer and public API/CLI under [#6](https://github.com/Chain-Frost/pmp-toolkit/issues/6) and [#16](https://github.com/Chain-Frost/pmp-toolkit/issues/16).

Small admitted tables and compact GIS assets live in ordinary Git in Datapack. Large prepared rasters and versioned profile bundles use GitHub Releases. A small resource bundled with Toolkit must come from one pinned Datapack version with reproducible hash verification. Keep original BoM PDFs, workbooks, grids, shapefiles and archives in authorised reference storage, unchanged. A user needs the installed library and the appropriate prepared resources. Calculations use prepared resources offline.

## Optional development submodule

`vendor/hydrology-datapack` is a Git submodule pointing to a reviewed Datapack commit, not a vendored snapshot, install location or Python dependency. Initialize it on demand:

```sh
git submodule update --init vendor/hydrology-datapack
```

For a new clone, use `git clone --recurse-submodules https://github.com/Chain-Frost/pmp-toolkit.git` if both source repositories are wanted. Existing developers can browse both repositories in VS Code after initialization. Datapack changes are committed and pushed in that repository, not to the Toolkit parent; the parent records only the gitlink. The initial pin is the accepted Datapack main commit `11eff8525f2a8155e0a1ddb9735c280598dd0d1e` (through PR #8), not any draft conversion or distribution branch. Future Datapack merges do not move this pin automatically. To deliberately advance the pin after the relevant Datapack review, fetch the child repository, check out the exact intended commit, and stage `vendor/hydrology-datapack` in Toolkit. Do not use an automatically moving branch as a calculation input.

The optional checkout is development-only. Normal Toolkit CI need not initialize it, and Ruff excludes its contents from parent-repository discovery. Pyright and pytest retain their existing Toolkit paths; wheel and sdist use explicit allowlists. The submodule is not consulted by calculations or the runtime installer. Prepared raster release assets are not fetched by Git submodule initialization and remain separately installed using pinned manifest/index hashes. Keep all original and unadmitted source files outside the public repositories, including any locally ignored Datapack working directories.

## Installation and replay

A v2 profile has a detached index and a prepared bundle. The trusted index pins the pack and profile, compatible envelope schema, archive name, byte size, archive SHA-256 and manifest SHA-256. The manifest lists historical tested Toolkit versions and exact resources with hashes, source IDs, local source-specific notices, rights and verification records. Resource IDs and payload schemas are coordinated with [#4](https://github.com/Chain-Frost/pmp-toolkit/issues/4) and the conversion issues. See the [prepared resource and notices specification](https://github.com/Chain-Frost/pmp-toolkit/pull/23).

Toolkit [#6](https://github.com/Chain-Frost/pmp-toolkit/issues/6) implements
explicit install from an exact version-pinned prepared artifact, verification
during extraction, atomic activation under a durable data root and explicit
missing/incompatible resource results. #16 supplies install, update, verify,
status and source lookup commands. Versions coexist for exact replay. The
registry never silently chooses a latest profile or reads original source formats.
Network acquisition is a separate user action. Obtain current Toolkit and Datapack
releases independently. Current Toolkit checks the envelope and required resource
schemas/formats, not membership of the running distribution version in the manifest's
legacy `toolkit_versions` field. Preserve that metadata and all release checksums;
software-only updates do not require new data assets.

## Install the Hydrology Datapack v2 profiles

Confirm the [dev4 software receipt](RELEASE.md#install-the-v2-preview-dev4) and both matching immutable
data release receipts in [Datapack #20](https://github.com/Chain-Frost/hydrology-datapack/issues/20).
Staged candidates are not public releases. Use the separately pinned
[PMP baseline](../examples/hydrology-baseline-project.json) and
[GSAM supplement](../examples/hydrology-gsam-project.json).
Do not combine pack versions in one RegistrySet or mix v1 and v2.

With the verified dev4 wheel installed, run in a new project directory.
First select baseline; then set `$selection = "gsam"` and repeat for ordinary
GSAM. The tags must actually exist; do not substitute a different release.

```powershell
$ErrorActionPreference = "Stop"
$selection = "baseline"
if ($selection -eq "baseline") {
    $example = "hydrology-baseline-project.json"
    $configName = "project.json"
    $pack = "0.1.0-cutover.1"
} elseif ($selection -eq "gsam") {
    $example = "hydrology-gsam-project.json"
    $configName = "gsam-project.json"
    $pack = "0.1.0-cutover.gsam.1"
} else { throw "Select baseline or gsam" }
$examples = "https://raw.githubusercontent.com/Chain-Frost/pmp-toolkit/v0.1.0.dev4/examples"
Invoke-WebRequest -Uri "$examples/$example" -OutFile $configName
New-Item -ItemType Directory -Force downloads | Out-Null
$release = "https://github.com/Chain-Frost/hydrology-datapack/releases/download/v$pack"
$config = Get-Content $configName -Raw | ConvertFrom-Json
foreach ($index in $config.indices) {
    $archive = $index.path -replace '\.index\.json## Parquet resource transport

The v2 Toolkit supports verified Parquet access. Historical dev3 does not support v2 or Parquet. Actual ARR profile admission, publication and consumer qualification are separate.

The v2 transport accepts `format: parquet` for prepared
tabular resources. Such resources use `.parquet` paths and do not require a
spatial CRS or GeoPackage layer. JSON, GeoPackage and GeoTIFF scientific payloads retain their schemas but require v2 envelopes. The v2 installer explicitly refuses v1.

Consumers use the existing verified registry and an explicit payload schema:

```python
import pyarrow.parquet as pq

with registry.file_resource(resource_id, schema_id, "parquet") as (path, metadata):
    table = pq.read_table(path)
```

Select the exact trusted profile first. With multiple selected profiles,
use `RegistrySet.resolve(resource_id, pack=pack_reference)` where needed;
missing resources raise `MissingResource`, duplicate matches raise
`AmbiguousResource`, and a mismatched format or schema raises
`IncompatibleResource`. Integrity failures raise `PackError`. The context
verifies the selected pack before and after access. PyArrow is
the normal library for reading these tables and is used in the synthetic
transport test. Transport itself does not decode the table or establish
its scientific interpretation. An ARR temporal-pattern consumer must
qualify its own grouping, event identity, selection and source-value
semantics against the prepared profile. No new PMP rainfall calculation
or implicit data lookup is introduced.

## Install public.3

Historical v1 replay only: use published dev3, not the v2-only dev4 installer.

[Datapack v0.1.0-public.3](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v0.1.0-public.3) is an immutable prerelease with
20 admitted resources across seven profiles. It also contains a separate
QGIS companion, a reviewed inventory and SHA256SUMS.txt. The [independent
release receipt](https://github.com/Chain-Frost/hydrology-datapack/issues/11#issuecomment-7296341904) pins the seven index digests below
after draft re-download/rehash. The digests match the published asset metadata.
Trust the reviewed receipt, not a checksum computed from an untrusted download.
The [release closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439842748) confirms the published dev3 wheel passed
Windows Python 3.11/3.14 acceptance with all seven profiles and 20 resources.
Earlier dev1 and dev2 installed acceptance remains historical evidence.

After [installing dev3](RELEASE.md#install-the-published-preview), stay in
the project directory. The unchanged example configuration at the immutable
dev3 tag supplies the seven trusted index pins and relative paths.
PowerShell downloads the exact ZIP/index pairs (about 210 MB total) and
invokes the existing installer; the optional QGIS companion is not needed.

```powershell
$ErrorActionPreference = "Stop"
$example = "https://raw.githubusercontent.com/Chain-Frost/pmp-toolkit/v0.1.0.dev3/examples/public3-project.json"
Invoke-WebRequest -Uri $example -OutFile project.json
New-Item -ItemType Directory -Force downloads | Out-Null
$release = "https://github.com/Chain-Frost/hydrology-datapack/releases/download/v0.1.0-public.3"
$config = Get-Content project.json -Raw | ConvertFrom-Json
foreach ($index in $config.indices) {
    $archive = $index.path -replace '\.index\.json$', '.zip'
    foreach ($path in @($index.path, $archive)) {
        Invoke-WebRequest -Uri "$release/$(Split-Path $path -Leaf)" -OutFile $path
    }
    pmp-toolkit data install $archive --data-root $config.data_root --index $index.path $index.sha256
    if ($LASTEXITCODE -ne 0) { throw "Datapack installation failed: $archive" }
}
foreach ($operation in @("verify", "status", "sources")) {
    pmp-toolkit data $operation --config project.json
    if ($LASTEXITCODE -ne 0) { throw "Data $operation failed" }
}
```

Expect `verified`, seven profiles and 20 distinct resources. To inspect
the source records and delivered notices for the rule resource:

```powershell
pmp-toolkit data sources --config project.json --resource bom.pmp.applicability-rules
```

The installer verifies the downloaded index against the pinned hash before
checking the archive, embedded manifest, notices and resource identities.
For offline setup, obtain the same ZIP/index pairs and configuration on
another machine and copy them into the indicated directory layout; omit
only the download steps. Keep the configuration and both data selections
at the project root, not inside `downloads/`.

Keep the detached indices and the configuration with the assessment.
The vectors profile contains both native vector resources and the admitted
rule JSON. For the QGIS viewer use the companion README to unpack the
matching spatial and vectors profiles alongside the project; do not change
the adopted EPSG:4283 metadata or resample the original grids.
See [CLI assessment](CLI.md#public-profile-assessment).
A verified data installation is not proof of site-specific applicability
or engineering adoption.

## GSAM supplement

Historical v1 replay only: the public.4 instructions below apply to dev3.
For current v2 software use the [separate v2 GSAM selection](#install-the-hydrology-datapack-v2-profiles).

Public.3 does not contain all ordinary GSAM resources. Public.4 is a
**supplement, not a replacement** for public.3. The separate GSAM and vectors
profiles contain seven and three resources respectively. Use one pack
version per registry selection; the same project can hold both configurations
and data roots, but never combine public.3, public.4 or local.gsam.1 indices
in one `RegistrySet`.

[Datapack #16](https://github.com/Chain-Frost/hydrology-datapack/pull/16) was integrated at
`d1d13e047577b34b5daa844518942746e1d55348` with the owner-confirmed
resource-specific broader-use disposition. The [independent package review](https://github.com/Chain-Frost/hydrology-datapack/pull/16#pullrequestreview-6203205140)
passed for 21 manifest-listed files, all ten resource identities and
delivered notices. The reviewed inventory SHA-256 is
`cf5acda090fcddd22ad0e8eee19d03cda0e2c868922dff48b5765cd85a2fcfc7`.
The [exact installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962) confirms the published dev3 wheel with both public.4
profiles on Windows Python 3.11.16, including the 590 mm preliminary inland
Victoria annual 24 h replay and missing-eligibility refusal (exit 2).

**Published:** [Datapack v0.1.0-public.4](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v0.1.0-public.4) is an immutable prerelease
(release ID `470579868`, tag at `d1d13e047577b34b5daa844518942746e1d55348`).
The [verified publication receipt](https://github.com/Chain-Frost/pmp-toolkit/pull/82#issuecomment-7443640260) confirms all six public downloads matched the
independently reviewed inventory and signed release statement. The seven GSAM
and three vector resources are available using the permanent links below.
The older local.gsam.1 pairing remains a separate historical qualified
selection; its dev2-labelled wheel is not the published dev2 wheel.

### Install public.4

Save the unmodified [gsam-public4-project.json](../examples/gsam-public4-project.json)
(use the Raw view) beside `project.json`, not inside `downloads/`. It pins
the two independently reviewed indices and uses `datapacks-public4`.
With dev3 installed, run in PowerShell from this project directory.

Download the two ZIP/index pairs from the immutable release using the
following commands. For an offline setup, copy the same verified ZIPs and
indices to `downloads/` instead and skip this download block.

```powershell
$ErrorActionPreference = "Stop"
$config = Get-Content gsam-public4-project.json -Raw | ConvertFrom-Json
New-Item -ItemType Directory -Force downloads | Out-Null
$release = "https://github.com/Chain-Frost/hydrology-datapack/releases/download/v0.1.0-public.4"
foreach ($index in $config.indices) {
    $archive = $index.path -replace '\.index\.json$', '.zip'
    foreach ($path in @($index.path, $archive)) {
        Invoke-WebRequest -Uri "$release/$(Split-Path $path -Leaf)" -OutFile $path
    }
}
```

Install and verify the two exact profiles without changing either project
configuration:

```powershell
$config = Get-Content gsam-public4-project.json -Raw | ConvertFrom-Json
foreach ($index in $config.indices) {
    $archive = $index.path -replace '\.index\.json$', '.zip'
    pmp-toolkit data install $archive --data-root $config.data_root --index $index.path $index.sha256
    if ($LASTEXITCODE -ne 0) { throw "Datapack installation failed: $archive" }
}
foreach ($operation in @("verify", "status", "sources")) {
    pmp-toolkit data $operation --config gsam-public4-project.json
    if ($LASTEXITCODE -ne 0) { throw "Data $operation failed" }
}
```

Expect `verified`, two profiles and ten distinct resources. The installer
checks the index pins, archive, manifest, notices and payloads; the exact
archive/index/manifest identities are recorded in the installed receipt
linked above. Keep `project.json` for public.3 and `gsam-public4-project.json`
for ordinary GSAM. Follow the [practical examples](PRACTICAL_WORKFLOW.md#gsam-ordinary-preliminary-extension-19)
and [GSAM qualification](GSAM_QUALIFICATION.md). Supply independently
established duration-specific eligibility evidence and the appropriate
interpolation policy; installation alone is not scientific qualification.

## Release and source gates

Public.3 completes the item-specific admission and distribution scope
([#3](https://github.com/Chain-Frost/pmp-toolkit/issues/3),
[#20](https://github.com/Chain-Frost/pmp-toolkit/issues/20),
[#28](https://github.com/Chain-Frost/pmp-toolkit/issues/28),
[Datapack #11](https://github.com/Chain-Frost/hydrology-datapack/issues/11#issuecomment-7296341904)). Preserve each profile's original copyright,
permission, licence, disclaimer, official source link and transformation
record. Do not treat the software licence or the completed selection as a
blanket grant for new data. New releases require separate review and explicit
owner approval; unchanged admitted assets remain immutable.
, '.zip'
    foreach ($path in @($index.path, $archive)) {
        Invoke-WebRequest -Uri "$release/$(Split-Path $path -Leaf)" -OutFile $path
    }
    pmp-toolkit data install $archive --data-root $config.data_root --index $index.path $index.sha256
    if ($LASTEXITCODE -ne 0) { throw "Datapack installation failed: $archive" }
}
foreach ($operation in @("verify", "status", "sources")) {
    pmp-toolkit data $operation --config $configName
    if ($LASTEXITCODE -ne 0) { throw "Data $operation failed" }
}
```

Expect seven profiles and 20 resources for baseline, or two profiles and
ten resources for GSAM. The installer verifies the pinned index, archive,
manifest, notices and payloads. For offline setup, copy the same verified
configuration and ZIP/index pairs to the same directory layout before
installation and verification. Use independently established GSAM eligibility
and interpolation; installation is not engineering adoption.

## Parquet resource transport

**Post-dev3 development capability:** the immutable published Toolkit
`v0.1.0.dev3` wheel does not support Parquet profiles. A compatible wheel
built from the reviewed transport change is required; no new software or
ARR data release is implied by this section.

The v2 transport accepts `format: parquet` for prepared
tabular resources. Such resources use `.parquet` paths and do not require a
spatial CRS or GeoPackage layer. Existing JSON, GeoPackage and GeoTIFF
profiles are unchanged. Older installers that predate this format reject
Parquet profiles explicitly; select a compatible installer for those profiles.

Consumers use the existing verified registry and an explicit payload schema:

```python
import pyarrow.parquet as pq

with registry.file_resource(resource_id, schema_id, "parquet") as (path, metadata):
    table = pq.read_table(path)
```

Select the exact trusted profile first. With multiple selected profiles,
use `RegistrySet.resolve(resource_id, pack=pack_reference)` where needed;
missing resources raise `MissingResource`, duplicate matches raise
`AmbiguousResource`, and a mismatched format or schema raises
`IncompatibleResource`. Integrity failures raise `PackError`. The context
verifies the selected pack before and after access. PyArrow is
the normal library for reading these tables and is used in the synthetic
transport test. Transport itself does not decode the table or establish
its scientific interpretation. An ARR temporal-pattern consumer must
qualify its own grouping, event identity, selection and source-value
semantics against the prepared profile. No new PMP rainfall calculation
or implicit data lookup is introduced.

## Install public.3

[Datapack v0.1.0-public.3](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v0.1.0-public.3) is an immutable prerelease with
20 admitted resources across seven profiles. It also contains a separate
QGIS companion, a reviewed inventory and SHA256SUMS.txt. The [independent
release receipt](https://github.com/Chain-Frost/hydrology-datapack/issues/11#issuecomment-7296341904) pins the seven index digests below
after draft re-download/rehash. The digests match the published asset metadata.
Trust the reviewed receipt, not a checksum computed from an untrusted download.
The [release closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439842748) confirms the published dev3 wheel passed
Windows Python 3.11/3.14 acceptance with all seven profiles and 20 resources.
Earlier dev1 and dev2 installed acceptance remains historical evidence.

After [installing dev3](RELEASE.md#install-the-published-preview), stay in
the project directory. The unchanged example configuration at the immutable
dev3 tag supplies the seven trusted index pins and relative paths.
PowerShell downloads the exact ZIP/index pairs (about 210 MB total) and
invokes the existing installer; the optional QGIS companion is not needed.

```powershell
$ErrorActionPreference = "Stop"
$example = "https://raw.githubusercontent.com/Chain-Frost/pmp-toolkit/v0.1.0.dev3/examples/public3-project.json"
Invoke-WebRequest -Uri $example -OutFile project.json
New-Item -ItemType Directory -Force downloads | Out-Null
$release = "https://github.com/Chain-Frost/hydrology-datapack/releases/download/v0.1.0-public.3"
$config = Get-Content project.json -Raw | ConvertFrom-Json
foreach ($index in $config.indices) {
    $archive = $index.path -replace '\.index\.json$', '.zip'
    foreach ($path in @($index.path, $archive)) {
        Invoke-WebRequest -Uri "$release/$(Split-Path $path -Leaf)" -OutFile $path
    }
    pmp-toolkit data install $archive --data-root $config.data_root --index $index.path $index.sha256
    if ($LASTEXITCODE -ne 0) { throw "Datapack installation failed: $archive" }
}
foreach ($operation in @("verify", "status", "sources")) {
    pmp-toolkit data $operation --config project.json
    if ($LASTEXITCODE -ne 0) { throw "Data $operation failed" }
}
```

Expect `verified`, seven profiles and 20 distinct resources. To inspect
the source records and delivered notices for the rule resource:

```powershell
pmp-toolkit data sources --config project.json --resource bom.pmp.applicability-rules
```

The installer verifies the downloaded index against the pinned hash before
checking the archive, embedded manifest, notices and resource identities.
For offline setup, obtain the same ZIP/index pairs and configuration on
another machine and copy them into the indicated directory layout; omit
only the download steps. Keep the configuration and both data selections
at the project root, not inside `downloads/`.

Keep the detached indices and the configuration with the assessment.
The vectors profile contains both native vector resources and the admitted
rule JSON. For the QGIS viewer use the companion README to unpack the
matching spatial and vectors profiles alongside the project; do not change
the adopted EPSG:4283 metadata or resample the original grids.
See [CLI assessment](CLI.md#public-profile-assessment).
A verified data installation is not proof of site-specific applicability
or engineering adoption.

## GSAM supplement

Public.3 does not contain all ordinary GSAM resources. Public.4 is a
**supplement, not a replacement** for public.3. The separate GSAM and vectors
profiles contain seven and three resources respectively. Use one pack
version per registry selection; the same project can hold both configurations
and data roots, but never combine public.3, public.4 or local.gsam.1 indices
in one `RegistrySet`.

[Datapack #16](https://github.com/Chain-Frost/hydrology-datapack/pull/16) was integrated at
`d1d13e047577b34b5daa844518942746e1d55348` with the owner-confirmed
resource-specific broader-use disposition. The [independent package review](https://github.com/Chain-Frost/hydrology-datapack/pull/16#pullrequestreview-6203205140)
passed for 21 manifest-listed files, all ten resource identities and
delivered notices. The reviewed inventory SHA-256 is
`cf5acda090fcddd22ad0e8eee19d03cda0e2c868922dff48b5765cd85a2fcfc7`.
The [exact installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962) confirms the published dev3 wheel with both public.4
profiles on Windows Python 3.11.16, including the 590 mm preliminary inland
Victoria annual 24 h replay and missing-eligibility refusal (exit 2).

**Published:** [Datapack v0.1.0-public.4](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v0.1.0-public.4) is an immutable prerelease
(release ID `470579868`, tag at `d1d13e047577b34b5daa844518942746e1d55348`).
The [verified publication receipt](https://github.com/Chain-Frost/pmp-toolkit/pull/82#issuecomment-7443640260) confirms all six public downloads matched the
independently reviewed inventory and signed release statement. The seven GSAM
and three vector resources are available using the permanent links below.
The older local.gsam.1 pairing remains a separate historical qualified
selection; its dev2-labelled wheel is not the published dev2 wheel.

### Install public.4

Save the unmodified [gsam-public4-project.json](../examples/gsam-public4-project.json)
(use the Raw view) beside `project.json`, not inside `downloads/`. It pins
the two independently reviewed indices and uses `datapacks-public4`.
With dev3 installed, run in PowerShell from this project directory.

Download the two ZIP/index pairs from the immutable release using the
following commands. For an offline setup, copy the same verified ZIPs and
indices to `downloads/` instead and skip this download block.

```powershell
$ErrorActionPreference = "Stop"
$config = Get-Content gsam-public4-project.json -Raw | ConvertFrom-Json
New-Item -ItemType Directory -Force downloads | Out-Null
$release = "https://github.com/Chain-Frost/hydrology-datapack/releases/download/v0.1.0-public.4"
foreach ($index in $config.indices) {
    $archive = $index.path -replace '\.index\.json$', '.zip'
    foreach ($path in @($index.path, $archive)) {
        Invoke-WebRequest -Uri "$release/$(Split-Path $path -Leaf)" -OutFile $path
    }
}
```

Install and verify the two exact profiles without changing either project
configuration:

```powershell
$config = Get-Content gsam-public4-project.json -Raw | ConvertFrom-Json
foreach ($index in $config.indices) {
    $archive = $index.path -replace '\.index\.json$', '.zip'
    pmp-toolkit data install $archive --data-root $config.data_root --index $index.path $index.sha256
    if ($LASTEXITCODE -ne 0) { throw "Datapack installation failed: $archive" }
}
foreach ($operation in @("verify", "status", "sources")) {
    pmp-toolkit data $operation --config gsam-public4-project.json
    if ($LASTEXITCODE -ne 0) { throw "Data $operation failed" }
}
```

Expect `verified`, two profiles and ten distinct resources. The installer
checks the index pins, archive, manifest, notices and payloads; the exact
archive/index/manifest identities are recorded in the installed receipt
linked above. Keep `project.json` for public.3 and `gsam-public4-project.json`
for ordinary GSAM. Follow the [practical examples](PRACTICAL_WORKFLOW.md#gsam-ordinary-preliminary-extension-19)
and [GSAM qualification](GSAM_QUALIFICATION.md). Supply independently
established duration-specific eligibility evidence and the appropriate
interpolation policy; installation alone is not scientific qualification.

## Release and source gates

Public.3 completes the item-specific admission and distribution scope
([#3](https://github.com/Chain-Frost/pmp-toolkit/issues/3),
[#20](https://github.com/Chain-Frost/pmp-toolkit/issues/20),
[#28](https://github.com/Chain-Frost/pmp-toolkit/issues/28),
[Datapack #11](https://github.com/Chain-Frost/hydrology-datapack/issues/11#issuecomment-7296341904)). Preserve each profile's original copyright,
permission, licence, disclaimer, official source link and transformation
record. Do not treat the software licence or the completed selection as a
blanket grant for new data. New releases require separate review and explicit
owner approval; unchanged admitted assets remain immutable.
