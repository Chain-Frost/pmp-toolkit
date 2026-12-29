# PMP Toolkit

Australian Probable Maximum Precipitation (PMP) assessment toolkit — Python API and command-line application.

Install the [verified PMP Toolkit wheel](docs/RELEASE.md#current-standard-release)
and extract the [Hydrology Datapack v1.4.0 complete ZIP](docs/DATAPACK.md#use-datapack-v140).
The ZIP contains 27 baseline resources for PMP, GSAM, ARR climate and Western
Australian design rainfall, plus nine historical GSAM pre-burst series and a
QGIS viewer.

No PyPI release. This independent project is not endorsed by the Bureau
of Meteorology (BoM). Site-specific engineering review and adoption are required.

## Scope and current capabilities

See the [current supported-feature matrix](docs/STATUS.md) for implemented features,
accepted evidence and remaining scientific limits.

- Catchment polygons (GeoPackage, Shapefile, GeoJSON, WKT), coordinate-plus-area screening, explicit user-supplied factors and batch input.
- GSDM and GTSMR depth candidates, source-backed applicability, seasonal cases, provisional duration envelopes, and temporal and spatial rainfall distributions.
- [Optional GSAM pre-burst generation and longer-duration PMP checks](docs/MODEL_EXPORTS.md#automatic-gsam-pre-burst). Automatic selection requires the separately pinned pre-burst profile included in the complete ZIP.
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

The [experimental annual rare rainfall API](docs/RARE_RAINFALL.md) calculates intermediate AEPs.
ARR worked-example discrepancies remain open.

For [named-site screening maps](docs/APPLICABILITY.md), use the Python GIS API.
[Historical comparison](docs/HISTORICAL.md) accepts manually transcribed values.
For complete storms, use the [baseline and pre-burst selections](docs/DATAPACK.md#current-profiles)
from the extracted ZIP.

## Install and assess

For area, duration, rainfall and override inputs in alternative units, see the
[Python quantity examples](docs/COMMON_CONTRACTS.md#declared-engineering-units).

Use Python 3.11–3.14 (subject to dependency compatibility). Follow the
[software verification and installation](docs/RELEASE.md#current-standard-release) and
[v1.4.0 data setup](docs/DATAPACK.md#use-datapack-v140) instructions.
Check [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1) for release status and wheel hashes.
See [workflow regression examples](docs/WORKFLOW_REGRESSION.md) for the tested cases and
[known numerical differences](docs/validation/numerical-dispositions.md) before comparing results.
For native GDA94 GTSMR polygons with edges on grid centres, repeat older assessments
from the original geometry. [Read the correction](docs/RELEASE_READINESS.md#native-gtsmr-polygons).
For a real polygon, use the [source-backed assessment example](docs/CLI.md#public-profile-assessment).
For copyable commands, a constructed GSDM polygon control, explicit GSAM
preliminary replay and staged engineering workflow, see the
[practical assessment guide](docs/PRACTICAL_WORKFLOW.md).
Install the `gis` and `reports` extras for polygon assessments and editable
DOCX reports; add `plots` and `models` as needed for plotting and
[gross rainfall model exports](docs/MODEL_EXPORTS.md).

Users of the published GSDM/GTSMR workflow do not need either source repository,
the original BoM archives or conversion tools. GSAM uses the same installed profile and requires
independently evidenced applicability. With the wheel and dependencies installed
and the data extracted, calculations run offline using the selected index.

[Ryan Core](https://github.com/Chain-Frost/ryan-core) supplies shared exact unit conversions, numeric
validation, file hashing and publication helpers. PMP Toolkit owns the
assessment rules, rainfall methods and prepared-data selection.

For development from a reviewed Toolkit checkout, follow the
[source version guidance](docs/RELEASE.md#development-build-identity).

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

See [placement comparisons, experimental grid export and Word templates](docs/PMP10.md) for the optional engineering workflows.
