# PMP Toolkit

Australian Probable Maximum Precipitation (PMP) assessment toolkit — Python API and command-line application.

**Development preview:** this source selects `0.1.0.dev3`, the next distinct
GSAM-capable GitHub software prerelease. Use [the verified release instructions](docs/RELEASE.md#install-the-published-preview)
only after its immutable release and exact-wheel receipt are available.
[Toolkit v0.1.0.dev2](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev2) remains the
previous published GSDM/GTSMR preview and predates ordinary GSAM.
[Datapack v0.1.0-public.3](https://github.com/Chain-Frost/pmp-datapack/releases/tag/v0.1.0-public.3)
supplies 20 accepted resources in seven profiles plus a QGIS companion.
Ordinary GSAM uses separate prepared GSAM and vectors profiles; public.3
alone does not supply them. See [GSAM data availability](docs/DATAPACK.md#gsam-supplement).
No PyPI release. This independent project is not endorsed by the Bureau
of Meteorology (BoM). Site-specific engineering review and adoption are required.

## Scope and current capabilities

See the [current supported-feature matrix](docs/STATUS.md) for implemented features,
accepted evidence and remaining scientific limits.

- Catchment polygons (GeoPackage, Shapefile, GeoJSON, WKT), coordinate-plus-area screening, explicit user-supplied factors and batch input.
- GSDM and GTSMR depth candidates, source-backed applicability, seasonal cases, provisional duration envelopes, and temporal and spatial rainfall distributions.
- ARR climate scenarios, auditable outputs, editable Word reports, GIS exports and gross rainfall model exports for PyRORB/RORB and TUFLOW.
- Ordinary GSAM preliminary depths, explicit scoped applicability, annual design AVM,
  modified-TAF spatial distribution and gross exports have bounded acceptance
  with the authorised-local profiles ([qualification and limits](docs/GSAM_QUALIFICATION.md)).
  Independent case eligibility and compatible, verified GSAM data are required.
  Automatic national GSAM calculation, other transitions, final envelopes and
  12-hour alternatives remain unqualified or conditional.
- [WA transition assessment](docs/WA_TRANSITION.md) retains supported Coastal
  GTSMR preliminary alternatives and blocks Inland GSAM where WA-specific
  eligibility is not established. Ordinary national GSAM rules withhold
  eligibility in the WA transition, including partial overlaps. No real WA
  Inland GSAM domain or adopted depth is supplied. WCTas and automated
  DEM terrain/elevation processing are deferred.

Coordinate plus area is a screening approximation, not a surveyed catchment.
PMP is rainfall, not PMF. Calculation success does not imply adoption, loss
adjustment, runoff, flood AEP or flood certification.

## Install and assess

Use Python 3.11–3.14 (subject to dependency compatibility). Follow the
[checked software installation](docs/RELEASE.md#install-the-published-preview)
and [public data installation](docs/DATAPACK.md#install-public3) instructions;
these identify the wheel and the independently recorded SHA-256 pins.
For a real polygon, use the [source-backed assessment example](docs/CLI.md#public-profile-assessment).
For the direct polygon API/CLI and staged engineering workflow in this candidate,
see the [practical assessment guide](docs/PRACTICAL_WORKFLOW.md).
Use the `gis`, `reports`, `plots` and `models` extras as needed.
The dev1 wheel predates the canonical PyRORB import correction.
Use a verified dev2 or later compatible wheel for
[model exports](docs/MODEL_EXPORTS.md).

Users of the published GSDM/GTSMR workflow do not need either source repository,
the original BoM archives or conversion tools. GSAM requires separately
pinned prepared profiles, an accepted wheel/profile pairing and independently
evidenced applicability. See [the GSAM supplement](docs/DATAPACK.md#gsam-supplement)
for availability and installation. Once dependencies and the selected prepared
profiles are installed, calculations run offline. No automatic latest-pack selection.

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
