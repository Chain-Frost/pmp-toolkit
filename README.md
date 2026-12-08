# PMP Toolkit

Australian Probable Maximum Precipitation (PMP) assessment toolkit — Python API and command-line application.

**V2 development preview:** this source selects `0.1.0.dev4` for the
Hydrology Datapack cutover. It requires v2 index and manifest envelopes and
rejects v1 packs. Use the [v2 software](docs/RELEASE.md#install-the-v2-preview-dev4) and
[v2 data installation](docs/DATAPACK.md#install-the-hydrology-datapack-v2-profiles) instructions only after the exact
software and matching data releases are verified. See the
[cutover receipt](https://github.com/Chain-Frost/hydrology-datapack/issues/20#issuecomment-7452623350).

**Historical v1 replay:** [Toolkit v0.1.0.dev3](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev3)
is the immutable GSAM-capable software release. Follow the [verified wheel installation](docs/RELEASE.md#install-the-published-preview).
[Datapack v0.1.0-public.3](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v0.1.0-public.3)
supplies 20 accepted resources in seven profiles plus a QGIS companion for
the bounded GSDM/GTSMR workflows. The separately published
[Datapack v0.1.0-public.4](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v0.1.0-public.4) GSAM supplement
(two profiles, ten resources) has passed independent package review, exact
dev3 wheel compatibility and verified public distribution. See
[GSAM supplement installation](docs/DATAPACK.md#gsam-supplement).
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
  with the independently reviewed GSAM profiles ([qualification and limits](docs/GSAM_QUALIFICATION.md)).
  Independent case eligibility and compatible, verified GSAM data with authorised access are required.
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
[checked v2 software installation](docs/RELEASE.md#install-the-v2-preview-dev4) and
[v2 data installation](docs/DATAPACK.md#install-the-hydrology-datapack-v2-profiles) instructions;
these identify the wheel and the independently recorded SHA-256 pins.
For a real polygon, use the [source-backed assessment example](docs/CLI.md#public-profile-assessment).
For copyable commands, a constructed GSDM polygon control, explicit GSAM
preliminary replay and staged engineering workflow, see the
[practical assessment guide](docs/PRACTICAL_WORKFLOW.md).
Install the `gis` and `reports` extras for polygon assessments and editable
DOCX reports; add `plots` and `models` as needed for plotting and
[gross rainfall model exports](docs/MODEL_EXPORTS.md).

Users of the published GSDM/GTSMR workflow do not need either source repository,
the original BoM archives or conversion tools. GSAM requires separately
pinned prepared profiles, an accepted wheel/profile pairing and independently
evidenced applicability. See [the separate v2 GSAM selection](docs/DATAPACK.md#install-the-hydrology-datapack-v2-profiles) for availability and installation. Once dependencies and the selected prepared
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
submodule at `vendor/hydrology-datapack` is not a runtime dependency.
