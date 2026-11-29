# PMP Toolkit

Australian Probable Maximum Precipitation (PMP) assessment toolkit — planned Python API and command-line application.

**Status: pre-alpha. The Python package foundation, offline prepared-pack CLI and explicit preliminary candidate replay are available in this draft integration; no engineering-qualified assessment is available yet.** This is an independent project, not endorsed by the Bureau of Meteorology (BoM). Results will require professional hydrometeorological and engineering review.

## Scope
- Catchment polygons (GeoPackage, Shapefile, GeoJSON, WKT), coordinate plus area screening, manual factors, and batch input.
- GSDM and GTSMR depth estimates, catchment characterisation, applicability, seasonal cases, reviewed envelopes, temporal and spatial rainfall distributions.
- Auditable outputs and gross rainfall exports for PyRORB/RORB and TUFLOW.
- GSAM is a separately qualified extension; WCTas and further features are deferred.

The coordinate-plus-area route is a screening approximation, not a surveyed catchment. PMP is rainfall, not PMF; no rainfall loss, runoff, AEP or flood certification is implied.

## Development
- [Programme and work packages](docs/ROADMAP.md) · [Architecture](docs/ARCHITECTURE.md)
- [Scientific sources and data rights](docs/SOURCES.md) · [Verification plan](docs/VERIFICATION.md)
- [Future features](docs/FUTURE.md) · [Governance](docs/GOVERNANCE.md)
- [Prepared data distribution and PMP Datapack](docs/DATAPACK.md) · [CLI and project replay](docs/CLI.md)
- [Programme coordination issue](https://github.com/Chain-Frost/pmp-toolkit/issues/1)

## Licence and reference data
Original project software is provided under the [Sustainable Use License 1.0](LICENSE), a source-available licence, not an OSI-approved open-source licence. Third-party reference publications, data, tables, derived datasets and software retain their own applicable terms. PMP Toolkit will convert all required BoM reference inputs once during development into qualified, versioned, runtime-ready data. Calculations must never require original BoM PDF, XLS/XLSX, ASCII raster, shapefile or archive files, nor source extraction tools. Use JSON/typed arrays for curves and tables, GeoPackage for vector layers and efficient losslessly compressed tiled GeoTIFF (or an equivalently verified binary format) for grids. The proposed separate `Chain-Frost/pmp-datapack` repository (#28) is the canonical prepared-data project, with independent versions. Track small cleared resources in ordinary Git and distribute large prepared raster assets and bundles in versioned GitHub Releases, not Git history. Do not enable Git LFS initially. Toolkit may reproducibly bundle small admitted resources from an exact pinned datapack version; no independently maintained duplicate dataset. Users install prepared data, not source archives; calculations run offline. Preserve original source bytes separately for future validation. Every distributed resource carries traceable BoM attribution, source record, applicable copyright/licence/disclaimer and checksums. Original files and prepared resources require separate rights review; attribution alone does not grant permission to redistribute. See [source admission](docs/SOURCES.md) and [resource specification](docs/DATA_RESOURCES.md) before contributing.

No PyPI release or engineering-qualified capability is claimed.

