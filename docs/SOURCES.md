# Scientific sources and reference-data admission

**Immutable sources, prepared numerical resources (owner clarification).** Preserve official BoM source files byte-for-byte. Convert relevant chart curves and tables once during development to versioned, validated machine-readable resources. The intended public library includes qualified numerical datasets wherever redistribution is permitted. Do not reinterpret charts or convert source workbooks at runtime. Verbatim originals and separately prepared representations have distinct admission decisions; unknown rights remain on hold. Public links, bibliographic metadata, independently authored descriptions and synthetic examples are allowed in the meantime. The project software licence does not cover or relicense BoM data.

## Initial source register (bibliographic pointers, not data copies)
| Source | Intended use | Initial disposition |
|---|---|---|
| BoM (June 2003), The Estimation of Probable Maximum Precipitation in Australia: Generalised Short-Duration Method | §§4–7, Figs 2–7, Appendices 1–2 | Verbatim-copy candidate; original notice supports conditional distribution, confirm no conflicting terms |
| BoM (Nov 2003, reissued Sep 2005), Guidebook to the Estimation of Probable Maximum Precipitation: Generalised Tropical Storm Method | §§1–5, appendices, source filenames | Verbatim-copy rights unresolved; hold pending evidence |
| BoM GTSMR HRS8 and HRS9, errata, raw depth-area tables, zone geometries, EPW/DAF/TAF grids, AVM and storm tables, worked examples | GTSMR implementation and qualification | Hold pending item-specific acquisition/licence evidence |
| BoM GSAM 2006 guide, HRS3/4/5, grids, tables and patterns | Extended coverage | Hold pending acquisition and rights |
| Geoscience Australia DEM and hydrologically enforced DEM; BoM Geofabric; ARR current guidance | DEM, delineation, climate | Individual dataset review; no blanket permission |
| User-held reference archive | Potential source inputs | Archive not inspected in this session; all members on hold |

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

For every item record private path, identity/version, SHA-256, source URL/acquisition date and terms, rightsholder, attribution/disclaimer, permitted local use, commercial use, adaptation and redistribution as separate decisions, reviewer/date and evidence. Use unknown/denied/admitted states; unknown fails closed. Public admission record must be redacted and limited to nonrestricted metadata. Document any permissions obtained. Consult BoM if unclear. WP01/#3 and local handoff #22 track outstanding review.

## Data design
Original reference files remain immutable, separate from the runtime library. A configurable read-only external data root accepts authorised local BoM archives and their original directory hierarchy. Small verbatim originals may be separately stored where rights allow; large grids stay external for size. Safe extraction preserves member bytes. Never rewrite original manuals, workbooks, grids or shapefile sidecars.

For routine calculations, load a versioned, schema-validated package resource using importlib.resources; prefer JSON over embedded Python literals for numerical curves/tables. Expose typed Python lookup objects/dictionaries after loading. Use one canonical representation per dataset, not independent copies in Python and JSON. Prepare and verify these resources offline once in development; runtime does not require PDFs, Excel readers, chart digitisation or network for admitted bundled data. Large EPW/DAF/TAF rasters and geographic zone data use separate geospatial providers and coverage checks; never expand raster grids into JSON. Optional local cache is separate and does not change the originals. Keep computation outputs separate.

Record original publication and exact figure/table or workbook/sheet/cell range, source edition, original hash, extraction procedure and tool version, units and axis scale, precision/uncertainty, interpolation policy, independent reviewer, applicable data rights and output checksum. Prefer official machine-readable values to digitisation. Public package admission requires both scientific acceptance and affirmative, item-specific evidence of permission or a defensible determination that the numerical material may be redistributed; attribution/disclaimers alone are not proof of permission. Numerical facts and mathematical methods may be distinct from protected chart/table expression or a protected compilation; do not presume a blanket exemption merely because data are converted to JSON. Preserve applicable third-party attribution and terms; Sustainable Use License covers original software, not third-party data. If rights are unresolved, keep the prepared resource local and allow the same schema via an explicit user-provided data root; do not silently fall back to approximate values. See [numerical resource specification](DATA_RESOURCES.md).

## Scientific admission
Record publication edition, errata, source pages and interpolation policies, resolve GTSMR example B winter EPW discrepancy against official errata (do not rely on inconsistent text), exact 500/1000 km² boundaries and season/zone naming. Separate scientific validation from licence clearance. Never infer rights to publish data merely because a calculation can be reproduced.

