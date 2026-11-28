# PMP Toolkit

Australian Probable Maximum Precipitation (PMP) assessment toolkit — planned Python API and command-line application.

**Status: planning / pre-alpha. No qualified calculation engine is available yet.** This is an independent project, not endorsed by the Bureau of Meteorology (BoM). Results will require professional hydrometeorological and engineering review.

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
- [Programme coordination issue](https://github.com/Chain-Frost/pmp-toolkit/issues/1)

## Licence and reference data
Original project software is provided under the [Sustainable Use License 1.0](LICENSE), a source-available licence, not an OSI-approved open-source licence. Third-party reference publications, data, tables, derived datasets and software retain their own applicable terms. PMP Toolkit will preserve original BoM source files and use precomputed, versioned numerical lookup resources (prefer JSON) for routine calculations. Digitise relevant charts, transcribe original tables and convert relevant PDF maps into qualified GIS datasets once during development; no PDF interpretation, map tracing or spreadsheet conversion in normal calculations. Package qualified, redistribution-cleared numerical resources with the public library; third-party notices and terms remain separate from the software licence. Intact originals may be kept separately where permitted. Package compact qualified GIS assets where redistribution permits; large geospatial datasets remain external. Do not upload unapproved source archives or project-specific inputs. See the source admission policy before contributing.

No PyPI release or engineering-qualified capability is claimed.

