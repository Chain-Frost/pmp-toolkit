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

## Use Datapack v1.4.0

Download [hydrology-datapack-1.4.0-complete.zip](https://github.com/Chain-Frost/hydrology-datapack/releases/download/v1.4.0/hydrology-datapack-1.4.0-complete.zip)
and verify its SHA-256 against the
[publication receipt](https://github.com/Chain-Frost/hydrology-datapack/issues/44#issuecomment-8155363618):

```text
50e548e05dac3fa0b1c72978044bd1331f30fdd2c020758aba6034768999d86f
```

Use the [same SHA-256 command as for the wheel](INSTALL.md#install-the-toolkit-wheel),
with the ZIP filename as its argument. Extract the verified ZIP once into an
empty directory. Open `pmp-gis.qgs` for QGIS. With the
[Toolkit wheel installed](INSTALL.md#install-the-toolkit-wheel), run from the
extraction directory:

```sh
pmp-toolkit data verify --config project.json
pmp-toolkit data verify --config preburst.json
```

The complete ZIP includes a ready-to-use registry. The commands verify the
27 baseline resources and nine GSAM pre-burst resources, respectively.
Keep the two configuration files, trusted indices and `registry/` together.
To move the data to another machine, copy the complete extraction with its
relative paths intact, or transfer and extract the verified ZIP.

### Current profiles

| Purpose | Embedded profile | Configuration |
| --- | --- | --- |
| Burst calculations, spatial data and other baseline resources | `complete` 1.2.0, 27 resources | `project.json` |
| Optional historical annual GSAM antecedent rainfall | `bom-gsam-preburst` 1.3.1, five Coastal and four Inland series | `preburst.json` |

Automatic GSAM complete storms use two distinct registry selections in the
[complete-storm workflow](MODEL_EXPORTS.md#automatic-gsam-pre-burst). Use
`project.json` for the baseline and the pre-burst arguments in the archive's
`README.txt`. Preserve eligibility and independent longer-duration evidence.
See the [released pair replay](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-8155445581) for the exact tested pairing.

The sealed v1.3.0 baseline and the standalone v1.3.1 supplement below are
available for reproducing earlier setups with their original index pins.

## Install Datapack v1.2

For replay with the separate baseline assets, use a compatible Toolkit wheel.
[Datapack release v1.3.0](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v1.3.0)
provides the same complete **1.2.0** profile as individual files. Existing verified
installations need no update. Keep the pack version and filenames unchanged.
The following PowerShell commands use the
[recorded asset hashes](https://github.com/Chain-Frost/hydrology-datapack/blob/fad88bba6ba7d7161013be1a0fbc5757d20dbfdf/.github/releases/v1.3.0.json).
Start in a fresh directory with your Python environment active.

```powershell
$ErrorActionPreference = "Stop"
$release = "https://github.com/Chain-Frost/hydrology-datapack/releases/download/v1.3.0"
$files = @{
    "project.json" = "a24f4f97f36be59ba0ee80a772b2952b8b81fd5eda48e8355c8d5bd31db96512"
    "hydrology-datapack-1.2.0-complete.index.json" = "4a65214dd7181972a2d942f27505428d63e5b3a8e91f9fba21305aeff1bed94a"
    "hydrology-datapack-1.2.0-complete.zip" = "14bf74949ce72c1338f29a429c0608495d0378bded1fbd0d45fac55ef005d8f0"
}
New-Item -ItemType Directory -Path datapack/toolkit | Out-Null
Set-Location datapack/toolkit
foreach ($name in $files.Keys) {
    Invoke-WebRequest -Uri "$release/$name" -OutFile $name
    if ((Get-FileHash $name -Algorithm SHA256).Hash -ne $files[$name]) {
        throw "Unexpected digest for $name"
    }
}
pmp-toolkit data install hydrology-datapack-1.2.0-complete.zip --config project.json
if ($LASTEXITCODE -ne 0) { throw "Datapack installation failed" }
pmp-toolkit data verify --config project.json
if ($LASTEXITCODE -ne 0) { throw "Datapack verification failed" }
```

Stay in `datapack/toolkit` for the [worked examples](PRACTICAL_WORKFLOW.md).
Keep `project.json`, its index and the `installed` folder together.
The installer reads the profile ZIP directly. Leave it sealed.
For a separate project layout, the [repository example](../examples/hydrology-project.json)
pins the same index under `downloads/` and selects `datapacks-1.2.0/`.

The single profile contains 27 resources for the PMP baseline, GSAM, ARR
climate and WA design rainfall. Use the same profile selection for baseline
and GSAM work. For WA IFD, select the verified NetCDF by resource and schema
before decoding it with a compatible reader. Confirm GSAM eligibility and
interpolation choices for each project.

## Install the GSAM pre-burst supplement

For replay with the separately distributed pre-burst assets, download the [sealed ZIP](https://github.com/Chain-Frost/hydrology-datapack/releases/download/v1.3.1/hydrology-datapack-1.3.1-bom-gsam-preburst.zip)
and [detached index](https://github.com/Chain-Frost/hydrology-datapack/releases/download/v1.3.1/hydrology-datapack-1.3.1-bom-gsam-preburst.index.json).
Check both against the [Datapack publication receipt](https://github.com/Chain-Frost/hydrology-datapack/issues/29#issuecomment-7966381196).
From their directory, use a data root separate from the baseline and run:

```sh
pmp-toolkit data install hydrology-datapack-1.3.1-bom-gsam-preburst.zip --data-root antecedent --index hydrology-datapack-1.3.1-bom-gsam-preburst.index.json 2198c6f150a07ee496d4f1a5825b1e8ac8225aca1caea9c02272262a90bf9ab6
pmp-toolkit data verify --data-root antecedent --index hydrology-datapack-1.3.1-bom-gsam-preburst.index.json 2198c6f150a07ee496d4f1a5825b1e8ac8225aca1caea9c02272262a90bf9ab6
```

Verification should report nine resources. Keep the independent data roots and
trusted index pins with the assessment. The supplement’s exact installed
acceptance used Toolkit 0.1.3, as recorded in the
[Datapack acceptance guide](https://github.com/Chain-Frost/hydrology-datapack/blob/main/docs/GSAM_PREBURST_ACCEPTANCE.md).

## Parquet resource transport

The v2 Toolkit supports verified Parquet access. Historical dev3 does not
support v2 or Parquet. Actual ARR profile admission, publication and
consumer qualification are separate.

The v2 transport accepts `format: parquet` for prepared
tabular resources. Such resources use `.parquet` paths and do not require a
spatial CRS or GeoPackage layer. JSON, GeoPackage and GeoTIFF scientific
payloads retain their schemas but require v2 envelopes. The v2 installer
explicitly refuses v1.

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

Historical replay only. The public.3 and public.4 downloads were retired.
The commands below document the original procedure for users with archived
assets and dev3. Use [v1.4.0](#use-datapack-v140) for new setups.

[Datapack v0.1.0-public.3](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v0.1.0-public.3) is an immutable prerelease with
20 admitted resources across seven profiles. It also contains a separate
QGIS companion, a reviewed inventory and SHA256SUMS.txt. The [independent
release receipt](https://github.com/Chain-Frost/hydrology-datapack/issues/11#issuecomment-7296341904) pins the seven index digests below
after draft re-download/rehash. The digests match the published asset metadata.
Trust the reviewed receipt, not a checksum computed from an untrusted download.
The [release closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439842748) confirms the published dev3 wheel passed
Windows Python 3.11/3.14 acceptance with all seven profiles and 20 resources.
Earlier dev1 and dev2 installed acceptance remains historical evidence.

After [installing dev3](RELEASE_HISTORY.md#install-the-published-preview), stay in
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
For current v2 software use the [complete ZIP](#use-datapack-v140).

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

## Spatial NetCDF resources

Toolkit verifies and installs spatial NetCDF files. A resource declared as
`netcdf` requires a `.nc` path and a manifest CRS. Use
`Registry.file_resource` with the resource ID, schema ID and `netcdf` to access
the verified file. The consuming workflow reads and interprets the rainfall
variables with its chosen NetCDF reader.

The [Datapack v1.2 bundle](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v1.2.0)
contains the WA IFD NetCDF inside the `complete` profile.
