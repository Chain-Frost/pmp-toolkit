# PMP Toolkit

Australian Probable Maximum Precipitation (PMP) assessment toolkit — Python API and command-line application.

**Development preview:** [Toolkit v0.1.0.dev1](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev1) and
[Datapack v0.1.0-public.3](https://github.com/Chain-Frost/pmp-datapack/releases/tag/v0.1.0-public.3) are available as immutable GitHub prereleases.
The public data release contains all 20 accepted prepared resources across seven profiles,
plus a QGIS companion. Bounded GSDM/GTSMR software and installed scientific acceptance
are complete; site-specific engineering review and adoption are still required.
Current main also includes the canonical PyRORB namespace correction,
Windows Python 3.11-only routine CI and the accepted ordinary GSAM extension
for authorised-local use. No PyPI release. This independent project is
not endorsed by the Bureau of Meteorology (BoM).

## Scope and current capabilities

See the [current supported-feature matrix](docs/STATUS.md) for implemented features,
accepted evidence and remaining scientific limits.

- Catchment polygons (GeoPackage, Shapefile, GeoJSON, WKT), coordinate-plus-area screening, explicit user-supplied factors and batch input.
- GSDM and GTSMR depth candidates, source-backed applicability, seasonal cases, provisional duration envelopes, and temporal and spatial rainfall distributions.
- ARR climate scenarios, auditable outputs, editable Word reports, GIS exports and gross rainfall model exports for PyRORB/RORB and TUFLOW.
- Ordinary GSAM preliminary depths, explicit scoped applicability, annual design AVM,
  modified-TAF spatial distribution and gross exports are accepted for authorised-local
  use ([qualification and limits](docs/GSAM_QUALIFICATION.md)). The separate GSAM
  profiles are not part of public.3. Automatic national GSAM, transitions, final envelopes
  and 12-hour alternatives remain unqualified or conditional. WCTas and automated
  DEM terrain/elevation processing are deferred.

Coordinate plus area is a screening approximation, not a surveyed catchment.
PMP is rainfall, not PMF. Calculation success does not imply adoption, loss
adjustment, runoff, flood AEP or flood certification.

## Install and assess

Use Python 3.11–3.14 (subject to dependency compatibility). Follow the
[checked software installation](docs/RELEASE.md#install-the-published-preview)
and [public data installation](docs/DATAPACK.md#install-public3) instructions;
these use actual release filenames and independently reviewed SHA-256 pins.
For a real polygon, use the [source-backed assessment example](docs/CLI.md#public-profile-assessment).
For the direct polygon API/CLI and staged engineering workflow in this candidate,
see the [practical assessment guide](docs/PRACTICAL_WORKFLOW.md).
Use the `gis`, `reports`, `plots` and `models` extras as needed.
The published dev1 wheel predates the current canonical PyRORB import correction;
for model exports use a checked current-main build as described in
[release preparation](docs/RELEASE.md) and [model exports](docs/MODEL_EXPORTS.md).

Users of the published GSDM/GTSMR workflow do not need either source repository,
the original BoM archives or conversion tools. GSAM requires the separately
pinned authorised-local prepared profiles and independently evidenced applicability. Once dependencies and the selected prepared profiles are
installed, calculations run offline. No automatic latest-pack selection.

For development from a reviewed Toolkit checkout:

```sh
python -m venv .venv
# Activate the virtual environment for your operating system.
python -m pip install -e ".[gis,reports,plots,models]"
pmp-toolkit --version
pmp-toolkit --help
```

## Development

[Contributing](CONTRIBUTING.md) · [Programme roadmap](docs/ROADMAP.md) ·
[Architecture](docs/ARCHITECTURE.md) · [Scientific sources and rights](docs/SOURCES.md) ·
[Verification](docs/VERIFICATION.md) · [Release preparation](docs/RELEASE.md) ·
[Datapack](docs/DATAPACK.md) · [CLI](docs/CLI.md) ·
[Future features](docs/FUTURE.md) · [Governance](docs/GOVERNANCE.md) ·
[Programme tracker](https://github.com/Chain-Frost/pmp-toolkit/issues/1).

## Licence and reference data

Original project software is provided under the [Sustainable Use License 1.0](LICENSE),
a source-available licence, not an OSI-approved open-source licence.
Third-party data and software retain their applicable terms. Preserve the
original notices, disclaimer, attribution, links to unmodified sources,
transformation disclosures and checksums shipped in each prepared profile.
The separate Datapack project owns canonical data preparation and distribution.
Use prepared JSON, GeoPackage and lossless GeoTIFF resources offline; preserve
original source bytes separately in authorised storage. No Git LFS or duplicate
canonical dataset without approval. See [source admission](docs/SOURCES.md) and
[resource specification](docs/DATA_RESOURCES.md). The optional development-only
submodule at `vendor/pmp-datapack` is not a runtime dependency.
