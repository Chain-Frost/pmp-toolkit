# PMP Toolkit

PMP Toolkit is a Python API and command-line application for Australian
Probable Maximum Precipitation (PMP) assessment. It supports GSDM and GTSMR
depth assessment, spatial and temporal rainfall distributions, editable Word
reports and gross rainfall exports for PyRORB/RORB and TUFLOW.

## Install and assess

1. [Install the verified Toolkit wheel and extract the complete Datapack ZIP](docs/INSTALL.md).
2. [Run a practical polygon assessment](docs/PRACTICAL_WORKFLOW.md) or
   [assess a set of catchments from the command line](docs/CLI.md#independent-polygons-from-a-csv).
3. Explore the [Python API](docs/API.md) and the [documentation by task](docs/README.md).

The complete Hydrology Datapack v1.4.0 ZIP supplies the 27 baseline resources,
nine historical GSAM pre-burst series and a QGIS viewer. Assessments can run
offline once the wheel, dependencies and prepared data are in place.

## Scientific scope

Use the [capability and evidence index](docs/STATUS.md) to confirm the
supported methods, cases and limits before applying the Toolkit. Ordinary
GSAM results are preliminary and require independently evidenced eligibility
within the [qualified scope](docs/GSAM_QUALIFICATION.md). The
[WA transition workflow](docs/WA_TRANSITION.md) retains supported Coastal
GTSMR alternatives and withholds Inland GSAM because WA-specific limits are unavailable.
Coordinate-plus-area footprints are screening approximations.

This independent project operates without Bureau of Meteorology endorsement.
PMP results describe rainfall. PMF, losses, runoff, flood AEP and flood certification
require separate assessment. Site-specific engineering review and adoption
are required.

## Development

See [Contributing](CONTRIBUTING.md), the [architecture](docs/ARCHITECTURE.md)
and the [programme roadmap](docs/ROADMAP.md). The
[programme tracker](https://github.com/Chain-Frost/pmp-toolkit/issues/1)
records release status and wheel hashes.

## Licence and reference data

Original project software is provided under the
[Sustainable Use License 1.0](LICENSE), a source-available licence.
Third-party data and software retain their applicable terms. Preserve the
notices, disclaimers, attribution, links to unmodified sources,
transformation records and checksums delivered with each prepared profile.
[Hydrology Datapack](https://github.com/Chain-Frost/hydrology-datapack) owns
canonical data preparation and distribution. See the
[source admission policy](docs/SOURCES.md) and
[data notice requirements](docs/DATA_NOTICES.md).
