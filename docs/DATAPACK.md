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

A proposed v1 profile has a detached index and a prepared bundle. The trusted index pins the pack and profile, compatible envelope schema, archive name, byte size, archive SHA-256 and manifest SHA-256. The manifest lists tested Toolkit versions and exact resources with hashes, source IDs, local source-specific notices, rights and verification records. Resource IDs and payload schemas are coordinated with [#4](https://github.com/Chain-Frost/pmp-toolkit/issues/4) and the conversion issues. See the [prepared resource and notices specification](https://github.com/Chain-Frost/pmp-toolkit/pull/23).

Toolkit [#6](https://github.com/Chain-Frost/pmp-toolkit/issues/6) will implement explicit install from a version-pinned prepared artifact, verification during extraction, atomic activation under a durable data root and an explicit missing/incompatible resource result. Versions coexist for exact replay. Calculations select an installed pack and profile explicitly. Network acquisition and updates, where supported, are separate user actions. Toolkit [#16](https://github.com/Chain-Frost/pmp-toolkit/issues/16) will define command arguments and status, update, verification and source lookup output. The Datapack synthetic demonstration exercises the contract outside the product runtime.

## Release gates

Technical validation and legal admission are resource-specific. Keep the applicable original copyright notice, permission, licence and disclaimer in the delivered data and expose them through provenance. Confirm [#3](https://github.com/Chain-Frost/pmp-toolkit/issues/3) rights admission, independent verification under [#20](https://github.com/Chain-Frost/pmp-toolkit/issues/20) and owner approval before public data distribution. The bootstrap provides only synthetic evidence. [Distribution work package #28](https://github.com/Chain-Frost/pmp-toolkit/issues/28)
