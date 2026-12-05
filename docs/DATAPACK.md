# Prepared data distribution

[Chain-Frost/pmp-datapack](https://github.com/Chain-Frost/pmp-datapack) is the canonical repository for prepared Australian PMP reference resources. Datapack versions are independent of Toolkit versions. Datapack owns canonical preparation, verification and release packaging. Toolkit owns the registry, installer and public API/CLI under [#6](https://github.com/Chain-Frost/pmp-toolkit/issues/6) and [#16](https://github.com/Chain-Frost/pmp-toolkit/issues/16).

Small admitted tables and compact GIS assets live in ordinary Git in Datapack. Large prepared rasters and versioned profile bundles use GitHub Releases. A small resource bundled with Toolkit must come from one pinned Datapack version with reproducible hash verification. Keep original BoM PDFs, workbooks, grids, shapefiles and archives in authorised reference storage, unchanged. A user needs the installed library and the appropriate prepared resources. Calculations use prepared resources offline.

## Optional development submodule

`vendor/pmp-datapack` is a Git submodule pointing to a reviewed Datapack commit, not a vendored snapshot, install location or Python dependency. Initialize it on demand:

```sh
git submodule update --init vendor/pmp-datapack
```

For a new clone, use `git clone --recurse-submodules https://github.com/Chain-Frost/pmp-toolkit.git` if both source repositories are wanted. Existing developers can browse both repositories in VS Code after initialization. Datapack changes are committed and pushed in that repository, not to the Toolkit parent; the parent records only the gitlink. The initial pin is the accepted Datapack main commit `11eff8525f2a8155e0a1ddb9735c280598dd0d1e` (through PR #8), not any draft conversion or distribution branch. Future Datapack merges do not move this pin automatically. To deliberately advance the pin after the relevant Datapack review, fetch the child repository, check out the exact intended commit, and stage `vendor/pmp-datapack` in Toolkit. Do not use an automatically moving branch as a calculation input.

The optional checkout is development-only. Normal Toolkit CI need not initialize it, and Ruff excludes its contents from parent-repository discovery. Pyright and pytest retain their existing Toolkit paths; wheel and sdist use explicit allowlists. The submodule is not consulted by calculations or the runtime installer. Prepared raster release assets are not fetched by Git submodule initialization and remain separately installed using pinned manifest/index hashes. Keep all original and unadmitted source files outside the public repositories, including any locally ignored Datapack working directories.

## Installation and replay

A v1 profile has a detached index and a prepared bundle. The trusted index pins the pack and profile, compatible envelope schema, archive name, byte size, archive SHA-256 and manifest SHA-256. The manifest lists historical tested Toolkit versions and exact resources with hashes, source IDs, local source-specific notices, rights and verification records. Resource IDs and payload schemas are coordinated with [#4](https://github.com/Chain-Frost/pmp-toolkit/issues/4) and the conversion issues. See the [prepared resource and notices specification](https://github.com/Chain-Frost/pmp-toolkit/pull/23).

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

## Parquet resource transport

The v1 transport additionally accepts `format: parquet` for prepared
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

The context verifies the selected pack before and after access. PyArrow is
the normal library for reading these tables and is used in the synthetic
transport test. Transport itself does not decode the table or establish
its scientific interpretation. An ARR temporal-pattern consumer must
qualify its own grouping, event identity, selection and source-value
semantics against the prepared profile. No new PMP rainfall calculation
or implicit data lookup is introduced.

## Install public.3

[Datapack v0.1.0-public.3](https://github.com/Chain-Frost/pmp-datapack/releases/tag/v0.1.0-public.3) is an immutable prerelease with
20 admitted resources across seven profiles. It also contains a separate
QGIS companion, a reviewed inventory and SHA256SUMS.txt. The [independent
release receipt](https://github.com/Chain-Frost/pmp-datapack/issues/11#issuecomment-7296341904) pins the seven index digests below
after draft re-download/rehash. The digests match the published asset metadata.
Trust the reviewed receipt, not a checksum computed from an untrusted download.
The published Toolkit dev1 wheel was verified with these exact profiles on
Windows Python 3.11.16 and 3.14.6. The immutable published dev2 wheel also
passed [automated Windows 3.11/3.14 acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7434344203)
with all seven profiles and 20 resources. Dev3 uses the same pinned
public.3 acceptance procedure; confirm its own publication receipt.

Download all seven ZIP/index pairs to a project directory using the release
page (about 210 MB total); omit the optional QGIS companion unless needed.
The following Python 3.11+ example installs the downloaded pairs into a local
`datapacks` directory and writes the project configuration used by the CLI.
Run it from the directory containing the release files, in the environment
where the verified Toolkit is installed. The installer validates the archive,
manifest, notice and resource identities against each trusted index.
It does not require network access or any original data.

```python
import hashlib
import json
import subprocess
from pathlib import Path

version = "0.1.0-public.3"
pins = {
    "gsdm": "1e0016cd95ecad75c0a00821befbdd6aec954c36d078d2d5d197fac401c6f6ac",
    "gtsmr": "d64e60c518b0b1b88fee59289a55fde6a92151cd72fe10c7e5e778a68a8d9219",
    "spatial": "8682f417b8fd9e8d7808257409d5614ecf81f7026d7b7f6639b7688207baebe1",
    "vectors": "5ba6c4a914f464afb0d332ae9867724b84a2b6f414e840e5c26984236affdabe",
    "climate-rate": "7004e3fd2d46c7569fd2a096c382c72959614406ea44b81c0ddcdfa394e3c7ec",
    "climate-projection": "ee6667d10be6cc362116759c141b57ac402208cc6ef751a4edebf7d3067822a1",
    "gsdm-seasonal": "b29a4d820ef6fad9251dd94bb101b7c70da46d35758bfdbaba6c989ca069f322",
}

indices = []
for profile, digest in pins.items():
    stem = f"pmp-datapack-{version}-{profile}"
    index = Path(f"{stem}.index.json")
    with index.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Untrusted index: {index}")
    subprocess.run(
        ["pmp-toolkit", "data", "install", f"{stem}.zip", "--data-root", "datapacks", "--index", str(index), digest],
        check=True,
    )
    indices.append({"path": str(index), "sha256": digest})

with Path("project.json").open("x", encoding="utf-8") as stream:
    json.dump(
        {"schema_version": 1, "data_root": "datapacks", "indices": indices},
        stream,
        indent=2,
    )
```

Then run:

```sh
pmp-toolkit data verify --config project.json
pmp-toolkit data sources --config project.json
pmp-toolkit data sources --config project.json --resource bom.pmp.applicability-rules
```

Keep the detached indices and the configuration with the assessment.
The vectors profile contains both native vector resources and the admitted
rule JSON. For the QGIS viewer use the companion README to unpack the
matching spatial and vectors profiles alongside the project; do not change
the adopted EPSG:4283 metadata or resample the original grids.
See [CLI assessment](CLI.md#public-profile-assessment).
A verified data installation is not proof of site-specific applicability
or engineering adoption.

## GSAM supplement

Public.3 does not contain all ordinary GSAM resources. The separately
qualified `0.1.0-local.gsam.1` GSAM and vectors profiles remain usable
in their authorised custody with the previously accepted exact GSAM wheel.
[Datapack #16](https://github.com/Chain-Frost/pmp-datapack/pull/16), integrated at
`d1d13e047577b34b5daa844518942746e1d55348`, records the owner-confirmed broader-use disposition
and the staged `0.1.0-public.4` supplement, not a replacement for public.3.
The owner-local [staged inventory](https://github.com/Chain-Frost/pmp-datapack/pull/16#issuecomment-7434283295) contains two profiles
(seven GSAM resources and three vectors resources).
[Independent package readback](https://github.com/Chain-Frost/pmp-datapack/pull/16#pullrequestreview-6203205140) passed for all
21 manifest-listed files, all ten resource identities and delivered notices;
inventory SHA-256
`cf5acda090fcddd22ad0e8eee19d03cda0e2c868922dff48b5765cd85a2fcfc7`.
The accepted archives are still in owner custody at this software candidate's
selection; separate owner-authorised data publication is required. Check the
[Datapack releases page](https://github.com/Chain-Frost/pmp-datapack/releases)
and [programme tracker](https://github.com/Chain-Frost/pmp-toolkit/issues/1) for the actual publication and exact
Toolkit compatibility receipts before obtaining or using the supplement.
Do not treat package admission or software publication as data availability.

The staged public.4 package acceptance used the GSAM-capable Toolkit
`0c388460ecba593a82e8d4e572b4062c52e27bbd` wheel
(`0.1.0.dev2`, SHA-256 `abeb151041f41cfe516e37e562e20c12c57762945f3da5b4219e9997e8cab8d9`)
on Windows CPython 3.11.16. This was an inventory/installation acceptance,
not a new scientific replay. It is **not** the published dev2 wheel.
For dev3, require a separate exact-wheel pairing receipt under #1.

The independently reviewed pins below identify the accepted package, not a
claim of publication. For routine engineering use require the selected
wheel/profile pairing receipt as well as authorised access.
For authorised local installation, obtain both ZIPs and both detached
indices from the custodian; for public installation obtain them from the
verified immutable release if published. Run the [public.3 installation
example](#install-public3) in a separate directory, replacing only its
version, pins, data root and output config as follows:

```python
version = "0.1.0-public.4"
pins = {
    "gsam": "c83985074ba2a3c78b90d83936d5c984e59de6e3bb90d1601723fa7ce145ccaa",
    "vectors": "de39490b1c9cd21f7a7ec3e8e608784934b5c21931c9dc48c74d6f76d42e847b",
}
```

Replace both occurrences of the data root `datapacks` with
`datapacks-public4`, and the output filename `project.json` with
`gsam-public4.json`. The filenames follow the same stem convention.
The installer verifies archive and manifest identities from the pinned
indices. Keep the resulting configuration separate from public.3 and
local.gsam.1: never combine pack versions in one registry selection.

```sh
pmp-toolkit data verify --config gsam-public4.json
pmp-toolkit data status --config gsam-public4.json
pmp-toolkit data sources --config gsam-public4.json
```

Expect two profiles and ten resources. Confirm the installed hashes against
the accepted package and pairing receipts. For an eligible ordinary
preliminary calculation, follow [GSAM qualification](GSAM_QUALIFICATION.md)
and [the explicit workflow](PRACTICAL_WORKFLOW.md). Supply independently
reviewed duration-specific eligibility evidence and the chosen
interpolation policy; installation alone is not scientific qualification.

## Release and source gates

Public.3 completes the item-specific admission and distribution scope
([#3](https://github.com/Chain-Frost/pmp-toolkit/issues/3),
[#20](https://github.com/Chain-Frost/pmp-toolkit/issues/20),
[#28](https://github.com/Chain-Frost/pmp-toolkit/issues/28),
[Datapack #11](https://github.com/Chain-Frost/pmp-datapack/issues/11#issuecomment-7296341904)). Preserve each profile's original copyright,
permission, licence, disclaimer, official source link and transformation
record. Do not treat the software licence or the completed selection as a
blanket grant for new data. New releases require separate review and explicit
owner approval; unchanged admitted assets remain immutable.
