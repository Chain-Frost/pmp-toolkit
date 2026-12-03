# PMP Toolkit

Australian Probable Maximum Precipitation (PMP) assessment toolkit — Python API and command-line application.

**Status: pre-alpha (`0.1.0.dev1`). The integrated source provides offline prepared-pack access, GSDM/GTSMR preliminary depth candidates, provisional envelopes, temporal series, GSDM/GTSMR spatial calculations, seasonal and climate scenarios, qualified-rule workflow interfaces, editable Word reports and gross rainfall model exports. No public data pack, PyPI release or engineering-qualified assessment is available.** This is an independent project, not endorsed by the Bureau of Meteorology (BoM). Results will require professional hydrometeorological and engineering review.

## Scope and current capabilities

See the [current supported-feature matrix](docs/STATUS.md) for what is implemented, which private diagnostic resources have been replayed and what is still gated. GSDM spatial calculations, editable Word reports, source-qualified applicability software and checked parent-volume design exports are integrated. The final owner-local data admission and installed scientific replay remain pending. Automated terrain and GSAM calculations are outside the initial release.

- Catchment polygons (GeoPackage, Shapefile, GeoJSON, WKT), coordinate plus area screening, manual factors, and batch input.
- GSDM and GTSMR depth estimates, catchment characterisation, applicability, seasonal cases, reviewed envelopes, temporal and spatial rainfall distributions.
- Auditable outputs and gross rainfall exports for PyRORB/RORB and TUFLOW.
- GSAM is a separately qualified extension; WCTas and further features are deferred.

The coordinate-plus-area route is a screening approximation, not a surveyed catchment. PMP is rainfall, not PMF; no rainfall loss, runoff, AEP or flood certification is implied.

## Getting started

From a reviewed source checkout using Python 3.11–3.14:

```sh
python -m venv .venv
# Activate the virtual environment for your operating system.
python -m pip install -e ".[gis,models]"
pmp-toolkit --version
pmp-toolkit --help
```

The base installation omits GIS and model-export extras. Normal users need only an installed Toolkit and compatible prepared profiles, not the Datapack source checkout or conversion tools. Once dependencies and approved profiles are installed, calculations run offline. Follow the [pinned profile and replay examples](docs/CLI.md) and [model export examples](docs/MODEL_EXPORTS.md); all resource IDs, hashes and evidence references must be obtained from the reviewed input set. The examples do not establish applicability or adopt an estimate.

## Development
- [Programme and work packages](docs/ROADMAP.md) · [Architecture](docs/ARCHITECTURE.md)
- [Scientific sources and data rights](docs/SOURCES.md) · [Verification plan](docs/VERIFICATION.md) · [Release preparation](docs/RELEASE.md)
- [Future features](docs/FUTURE.md) · [Governance](docs/GOVERNANCE.md)
- [Prepared data distribution and PMP Datapack](docs/DATAPACK.md) (optional development submodule at `vendor/pmp-datapack`) · [CLI and project replay](docs/CLI.md)
- [Programme coordination issue](https://github.com/Chain-Frost/pmp-toolkit/issues/1)

## Licence and reference data
Original project software is provided under the [Sustainable Use License 1.0](LICENSE), a source-available licence, not an OSI-approved open-source licence. Third-party reference publications, data, tables, derived datasets and software retain their own applicable terms. PMP Toolkit will convert all required BoM reference inputs once during development into qualified, versioned, runtime-ready data. Calculations must never require original BoM PDF, XLS/XLSX, ASCII raster, shapefile or archive files, nor source extraction tools. Use JSON/typed arrays for curves and tables, GeoPackage for vector layers and efficient losslessly compressed tiled GeoTIFF (or an equivalently verified binary format) for grids. The separate `Chain-Frost/pmp-datapack` repository (#28) is the canonical prepared-data project, with independent versions. Track small cleared resources in ordinary Git and distribute large prepared raster assets and bundles in versioned GitHub Releases, not Git history. Do not enable Git LFS initially. Toolkit may reproducibly bundle small admitted resources from an exact pinned datapack version; no independently maintained duplicate dataset. Users install prepared data, not source archives; calculations run offline. Preserve original source bytes separately for future validation. Every distributed resource must carry traceable attribution, original copyright/licence/disclaimer, an official link to the unmodified source, a transformation disclosure and checksums. Original files and prepared resources require separate rights review; attribution alone does not grant permission to redistribute. See [source admission](docs/SOURCES.md) and [resource specification](docs/DATA_RESOURCES.md) before contributing.

No PyPI release or engineering-qualified capability is claimed.

