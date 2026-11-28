# Scientific sources and reference-data admission

**Default: no third-party source content is admitted for public redistribution.** Public links, bibliographic metadata, independently authored descriptions and synthetic examples only until explicit item-level review. Software licence does not cover or relicense BoM data.

## Initial source register (bibliographic pointers, not data copies)
| Source | Intended use | Initial disposition |
|---|---|---|
| BoM (June 2003), The Estimation of Probable Maximum Precipitation in Australia: Generalised Short-Duration Method | §§4–7, Figs 2–7, Appendices 1–2 | Link-only pending confirmation of public-copy rights |
| BoM (Nov 2003, reissued Sep 2005), Guidebook to the Estimation of Probable Maximum Precipitation: Generalised Tropical Storm Method | §§1–5, appendices, source filenames | Restricted/hold |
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
The GSDM manual's copyright page (PDF p. 2) identifies Commonwealth ownership, says the material is available free of charge, and requires retention of copyright notice and disclaimer on distribution. This is more permissive than the GTSMR notice, but free access is not a blanket open-data or software relicensing grant. Prefer the official link; confirm that the exact edition and any figures/tables/derived numerical data are authorised for intended public reuse. Do not publish extracted figures independently without checking terms.

The GTSMR guide's copyright page (PDF p. 2) names the Commonwealth and grants sponsoring agencies a non-exclusive, non-transferable royalty-free licence for their works; it also requires the copyright notice and disclaimer on distribution. That does not establish that this project or the user has unrestricted public redistribution rights. The modern BoM copyright page states that specific content terms govern and, absent specific terms, limits content to personal/internal organisational use, without onward supply or commercial use. Download availability, purchase or holding a copy is not a redistribution licence. Separate data products may carry separate terms. For commercial engineering use, check permitted purpose independently of public redistribution.

Private storage is not a licence workaround: only authorised users, entities and storage arrangements may access copies, subject to acquisition terms. Prefer local, access-controlled storage outside the checkout; a private GitHub repository is appropriate only if the applicable terms permit cloud hosting and access by the intended users. Do not publish unreviewed raw files, screenshots, digitised data, copied workbook formulas, reference fixtures, results revealing restricted data, or archives in Git, LFS, issues, releases, Actions logs/artifacts or distributions.

For every item record private path, identity/version, SHA-256, source URL/acquisition date and terms, rightsholder, attribution/disclaimer, permitted local use, commercial use, adaptation and redistribution as separate decisions, reviewer/date and evidence. Use unknown/denied/admitted states; unknown fails closed. Public admission record must be redacted and limited to nonrestricted metadata. Document any permissions obtained. Consult BoM if unclear. WP01/#3 and local handoff #22 track outstanding review.

## Data design
Use external user-provided data root, raw immutable files, processed cache and manifest; do not bundle raw national grids. GTSMR Appendix C describes epw_annual.asc, epw_winter.asc, daf.asc, taf.asc and native grid alignment/NoData. Preserve native values and coordinate centres when importing compressed tiled GeoTIFF. Obtain original numerical DDA source first; digitisation only after explicit rights and accuracy review. No live automated scraping or downloads until permitted terms and source endpoints confirmed.

## Scientific admission
Record publication edition, errata, source pages and interpolation policies, resolve GTSMR example B winter EPW discrepancy against official errata (do not rely on inconsistent text), exact 500/1000 km² boundaries and season/zone naming. Separate scientific validation from licence clearance. Never infer rights to publish data merely because a calculation can be reproduced.

