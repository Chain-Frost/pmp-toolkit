# Scientific sources and reference-data admission

**Immutable originals, entirely prepared runtime data (owner clarification).** Preserve official BoM source files byte-for-byte. Convert every required BoM reference input once during development into a versioned, validated runtime resource: charts/tables to numerical resources, maps/vectors to GIS data, and ASCII grids to efficient binary rasters. Public distribution of the prepared resources is the objective. No runtime reading of original BoM PDF, XLS/XLSX, ASC, shapefile or archive files, and no end-user conversion. Verbatim originals and separately prepared representations have distinct admission decisions; unknown rights remain on hold. Public links, bibliographic metadata, independently authored descriptions and synthetic examples are allowed in the meantime. The project software licence does not cover or relicense BoM data.

## Current admission

The [public.3 release](https://github.com/Chain-Frost/hydrology-datapack/releases/tag/v0.1.0-public.3) contains all 20 accepted prepared resources.
The [owner source-condition confirmation](https://github.com/Chain-Frost/pmp-toolkit/issues/3#issuecomment-7295830241)
and [Datapack release receipt](https://github.com/Chain-Frost/hydrology-datapack/issues/11#issuecomment-7296341904) supersede the initial prepared-resource
holdbacks below for this exact selection. Source notices, original links and
transformation records are distributed with the profiles. No general permission
to redistribute original archives, unadmitted GSAM/DEM resources or other
third-party material is implied. Consult the applicable notice for each resource and intended use.

The separately integrated GSAM extension uses the unchanged sealed
`0.1.0-local.gsam.1` GSAM and vectors profiles. The [Datapack admission ledger](https://github.com/Chain-Frost/hydrology-datapack/blob/6cfd9b77afa994aaf8951bb5d8732b84b89b579a/docs/GSAM_PREPARATION.md)
and [independent disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7381223373)
record the historical admission of six new prepared resources for
authorised-local verification and four reused public.3 resources. The
[4 December owner confirmation](https://github.com/Chain-Frost/pmp-toolkit/issues/3#issuecomment-7397083620)
supersedes the earlier local-only rights hold for those six exact prepared
resources, including commercial use, adaptation and onward redistribution
subject to the applicable source conditions and delivered notices. This is
not a blanket publisher licence or permission to distribute original media.
[Datapack #16](https://github.com/Chain-Frost/hydrology-datapack/pull/16) records
the separately reviewed public.4 supplement; its exact dev3 pairing passed
[installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962).
The separately authorised public release has passed
[publication verification](https://github.com/Chain-Frost/pmp-toolkit/pull/82#issuecomment-7443640260);
see [installation](DATAPACK.md#gsam-supplement). Private original
media and restricted evidence remain in authorised custody.

## Historical initial source register (bibliographic pointers, not data copies)
| Source | Intended use | Initial disposition |
|---|---|---|
| BoM (June 2003), The Estimation of Probable Maximum Precipitation in Australia: Generalised Short-Duration Method | §§4–7, Figs 2–7, Appendices 1–2 | Verbatim-copy candidate; original notice supports conditional distribution, confirm no conflicting terms |
| BoM (Nov 2003, reissued Sep 2005), Guidebook to the Estimation of Probable Maximum Precipitation: Generalised Tropical Storm Method | §§1–5, appendices, source filenames | Verbatim-copy rights unresolved; hold pending evidence |
| BoM GTSMR HRS8 and HRS9, errata, raw depth-area tables, zone geometries, EPW/DAF/TAF grids, AVM and storm tables, worked examples | GTSMR implementation and qualification | Hold pending item-specific acquisition/licence evidence |
| BoM GSAM 2006 guide, HRS3/4/5, grids, tables and patterns | Extended coverage | Hold pending acquisition and rights |
| Geoscience Australia DEM and hydrologically enforced DEM; BoM Geofabric; ARR current guidance | DEM, delineation, climate | Individual dataset review; no blanket permission |
| User-held reference archive | Potential source inputs | Owner-local inventory reviewed; no archive item cleared for public copying or conversion/distribution |

Official entry points:
- https://www.bom.gov.au/water/designRainfalls/
- https://www.bom.gov.au/water/designRainfalls/pmp/gsdm_document.shtml
- https://www.bom.gov.au/water/designRainfalls/pmp/gtsmr.shtml
- https://www.bom.gov.au/water/designRainfalls/pmp/gsam.shtml
- https://www.bom.gov.au/copyright
- https://www.bom.gov.au/metadata/catalogue/license.shtml

## Rights review
The GSDM manual's copyright page (PDF p. 2) identifies Commonwealth ownership, says the material is available free of charge, and requires retention of copyright notice and disclaimer on distribution. This is more permissive than the GTSMR notice, but free access is not a blanket open-data or software relicensing grant. The intact PDF is a strong candidate for public verbatim copying under its specific notice, provided all original notices remain and no additional terms conflict. This is a conditional assessment, not a blanket licence or permission for extracted figures. Treat distribution of the intact manual, numerical datasets, and derived curve data separately.

The GTSMR guide's copyright page (PDF p. 2) names the Commonwealth and grants sponsoring agencies a non-exclusive, non-transferable royalty-free licence for their works; it also requires the copyright notice and disclaimer on distribution. That does not establish that this project or the user has unrestricted public redistribution rights. The modern BoM copyright page states that specific content terms govern and, absent specific terms, limits content to personal/internal organisational use, without onward supply or commercial use. The official design-rainfalls page now describes both GTSMR and GSAM datasets and temporal patterns as downloadable ZIP packages, despite older USB purchase instructions. Download availability supports a user-supplied original-file workflow but does not by itself establish permission to mirror the archives publicly. Separate data products may carry separate terms. For commercial engineering use, check permitted purpose independently of public redistribution.

Private storage is not a licence workaround: only authorised users, entities and storage arrangements may access copies, subject to acquisition terms. Prefer local, access-controlled storage outside the checkout; a private GitHub repository is appropriate only if the applicable terms permit cloud hosting and access by the intended users. Do not publish unreviewed raw files, screenshots, digitised data, copied workbook formulas, reference fixtures, results revealing restricted data, or archives in Git, LFS, issues, releases, Actions logs/artifacts or distributions.

For every item record private path, identity/version, SHA-256, source URL/acquisition date and terms, rightsholder, attribution/disclaimer, permitted local use, commercial use, adaptation and redistribution as separate decisions, reviewer/date and evidence. Use unknown/denied/admitted states; unknown fails closed. Public admission record must be redacted and limited to nonrestricted metadata. Document any permissions obtained. Consult BoM if unclear. WP01/#3 and local handoff #22 retain the original review evidence. The [redacted local inventory](https://github.com/Chain-Frost/pmp-toolkit/issues/3#issuecomment-7234830562) records 165 files and three nested grid members; publisher byte matching and acquisition terms remain unresolved. No archive item was cleared for public copying. Conversion and prepared-data redistribution admission remain separate. The public.3 decision above supersedes the historical prepared-data hold only for the exact admitted selection.

## Data design
Keep original files immutable in authorised development/reference storage only. Users do not need to obtain or interpret the original BoM package for a qualified capability. Source extraction and independent validation are development-only. Routine calculations use versioned, schema-validated prepared resources, not source readers. Prefer JSON for numerical curves/tables; expose typed arrays/dictionaries; use one canonical representation. Convert official shapefile layers and qualified PDF-derived maps to GeoPackage; convert annual/winter EPW, DAF and TAF ASCII grids to losslessly compressed tiled GeoTIFF (or qualified equivalent). Preserve source cell values at declared precision, grid centres, mask, orientation, resolution, extent and evidenced CRS; no resampling or silent NoData replacement. Do not expand raster grids into JSON.

The separate canonical `Chain-Frost/hydrology-datapack` project (#28) manages preparation, verification and distribution. Track small cleared resources in ordinary Git; distribute large ready-to-use prepared raster assets and bundles in versioned GitHub Releases. No Git LFS initially. Toolkit may bundle admitted compact assets only via reproducible import from a pinned datapack version. User installation of a version/hash-bound prepared artifact is not source conversion. After installing the prepared resources, calculation is offline. Where rights are unresolved, only authorised local preparation/storage is allowed, using the same runtime schema; a public release must clearly omit/block affected capabilities and never require a BoM source download or raw-format fallback. No automatic data retrieval or public asset upload until rights and integrity are established. See [resource specification](DATA_RESOURCES.md) and [attribution specification](DATA_NOTICES.md).

Each resource must include a source record: original publication/title, publisher/rightsholder, edition/date, official URL, printed page/figure/table or workbook/sheet/range or exact source filename/header, original SHA-256, extraction/conversion process/tool version, units, precision/uncertainty, interpolation if applicable, independent review, resource version and output hash. Publicly distributed resources and packs must contain applicable original copyright notices, licence terms, disclaimers and clear BoM attribution in or alongside the data, accessible without the original source PDF. Public manifests expose source identifiers and nonrestricted validation evidence. Maintain exact text where required, without inventing licence terms or implying BoM endorsement. Software SUL applies to project code, not the BoM source or derived third-party data. Public admission requires scientific qualification and an affirmative, item-specific lawful basis for distribution of the prepared representation. Attribution/disclaimers are necessary where required but do not themselves grant reproduction/adaptation/redistribution rights. See #3. Do not silently apply a blanket licence to all material.

## Scientific admission
Record publication edition, errata, source pages and interpolation policies, resolve GTSMR example B winter EPW discrepancy against official errata (do not rely on inconsistent text), exact 500/1000 km² boundaries and season/zone naming. Separate scientific validation from licence clearance. Never infer rights to publish data merely because a calculation can be reproduced.

