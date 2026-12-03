# BoM-derived data attribution, licence and validation record

Design requirement: every distributed prepared resource must clearly identify that it was extracted, digitised or converted from the specified Bureau of Meteorology (BoM) source. Original source files are preserved separately for future validation; they are not runtime dependencies. The Sustainable Use License 1.0 applies to the original PMP Toolkit software and original datapack preparation tooling, not third-party source data. The separate datapack project (#28) owns canonical source records; any pinned resource bundled by Toolkit must carry the same applicable notices and provenance.

## Required human-readable notices

Include a root data THIRD_PARTY_NOTICES.md and source-specific notices alongside bundled resources and in every separately distributed prepared data pack. Retain the applicable original copyright notice, licence conditions and disclaimer in full where the source requires this. Use the actual source notice and permission, not a newly invented blanket data licence. Do not label data as CC BY or freely redistributable without evidence. The following is proposed supplemental wording (not the original BoM disclaimer or a permission grant):

> This numerical/spatial resource was prepared by PMP Toolkit from the Bureau of Meteorology (BoM), [publication/data product title, edition/date and source locator]. Copyright and other rights in the original material remain with the identified rightsholder. See the accompanying source-specific copyright notice, licence terms and disclaimer. The resource is a machine-readable representation prepared by PMP Toolkit, not a BoM-issued or BoM-endorsed dataset. Conversion, digitisation and interpolation may introduce uncertainty; see the source and verification record. Users remain responsible for engineering review of results.

Replace every placeholder with the verified item-specific details before admission. Include a stable notice ID and source ID in the JSON metadata, GIS layer metadata (or a manifest keyed by layer), and raster metadata (or a manifest keyed by filename). A reference to a local notice in the delivered artifact is required; do not rely solely on remote links.

## Required machine-readable record
For each resource, record at minimum:
- stable dataset ID, resource version, schema version, file path/layer and output SHA-256;
- publisher/rightsholder, source publication/product title, edition/date, official URL, acquisition/version identifier; original filename and SHA-256;
- exact printed page/figure/table, workbook/sheet/range, grid filename/header, or layer/feature locator as applicable;
- extraction type (exact transcription, digitisation, lossless conversion, or qualified reconstruction), procedure/tool version, units, precision, domain/coverage, interpolation/CRS and uncertainty where applicable;
- source-specific notice ID/path, applicable original licence/permission and copyright/disclaimer, separate rights disposition for public prepared-data redistribution, and review date;
- independent scientific validation, tolerance/evidence reference, known discrepancies and correction history.

For each public resource, the admission record must state the basis for redistribution of the specific prepared representation. A source attribution or disclaimer does not itself supply the rights to reproduce, adapt or redistribute the underlying material. Hold unresolved assets outside public Git, CI and release artifacts, and use the same prepared-resource schema for authorised local data. A public package must not claim support for unavailable resources.

Expose source attribution and validation records through the implemented `pmp-toolkit data sources` command, typed API and assessment manifests/reports, including resource IDs and versions used for each calculation. Include original notices in wheel/sdist/data packs as applicable and verify installed-resource access. Do not distribute private acquisition details or restricted evidence in the public manifest. For future independent validation, source locators and checksums must allow an authorised reviewer to locate the original edition and rerun the documented preparation and comparison. Keep source verification tooling separate from runtime.
