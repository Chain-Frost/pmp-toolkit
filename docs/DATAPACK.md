# Prepared data distribution

[Chain-Frost/pmp-datapack](https://github.com/Chain-Frost/pmp-datapack) is the canonical repository for prepared Australian PMP reference resources. Datapack versions are independent of Toolkit versions. Datapack owns canonical preparation, verification and release packaging. Toolkit owns the registry, installer and public API/CLI under [#6](https://github.com/Chain-Frost/pmp-toolkit/issues/6) and [#16](https://github.com/Chain-Frost/pmp-toolkit/issues/16).

Small admitted tables and compact GIS assets live in ordinary Git in Datapack. Large prepared rasters and versioned profile bundles use GitHub Releases. A small resource bundled with Toolkit must come from one pinned Datapack version with reproducible hash verification. Keep original BoM PDFs, workbooks, grids, shapefiles and archives in authorised reference storage, unchanged. A user needs the installed library and the appropriate prepared resources. Calculations use prepared resources offline.

## Installation and replay

A proposed v1 profile has a detached index and a prepared bundle. The trusted index pins the pack and profile, compatible envelope schema, archive name, byte size, archive SHA-256 and manifest SHA-256. The manifest lists tested Toolkit versions and exact resources with hashes, source IDs, local source-specific notices, rights and verification records. Resource IDs and payload schemas are coordinated with [#4](https://github.com/Chain-Frost/pmp-toolkit/issues/4) and the conversion issues. See the [prepared resource and notices specification](https://github.com/Chain-Frost/pmp-toolkit/pull/23).

Toolkit [#6](https://github.com/Chain-Frost/pmp-toolkit/issues/6) will implement explicit install from a version-pinned prepared artifact, verification during extraction, atomic activation under a durable data root and an explicit missing/incompatible resource result. Versions coexist for exact replay. Calculations select an installed pack and profile explicitly. Network acquisition and updates, where supported, are separate user actions. Toolkit [#16](https://github.com/Chain-Frost/pmp-toolkit/issues/16) will define command arguments and status, update, verification and source lookup output. The Datapack synthetic demonstration exercises the contract outside the product runtime.

## Release gates

Technical validation and legal admission are resource-specific. Keep the applicable original copyright notice, permission, licence and disclaimer in the delivered data and expose them through provenance. Confirm [#3](https://github.com/Chain-Frost/pmp-toolkit/issues/3) rights admission, independent verification under [#20](https://github.com/Chain-Frost/pmp-toolkit/issues/20) and owner approval before public data distribution. The bootstrap provides only synthetic evidence. [Distribution work package #28](https://github.com/Chain-Frost/pmp-toolkit/issues/28)
