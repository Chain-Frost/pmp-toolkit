# Scientific and software verification

See the [numerical review and outstanding differences](validation/numerical-dispositions.md) for the equation checks and retained source discrepancies.

Bounded GSDM/GTSMR scientific and installed-wheel acceptance is complete for the published baseline; see [current capability status](STATUS.md) and the [#20 disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277935764). It does not establish site-specific engineering adoption. Retain prior evidence and independently qualify affected changes; do not repeat completed historical campaigns without a material reason. An independent reviewer must review exact commit, input domain, sources, code and reproducible evidence. Do not substitute agreement with the implementation for an independent reference.

Ordinary evidence-bound preliminary GSAM was independently accepted for
the separate authorised-local profiles; see [#19](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7381223373)
and the [post-merge receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7387629064).
The [dev3/public.4 installed receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962)
subsequently verifies the exact published wheel with the independently
reviewed supplement. Its separately authorised public release has passed
[publication verification](https://github.com/Chain-Frost/pmp-toolkit/pull/82#issuecomment-7443640260);
see [data guide](DATAPACK.md#gsam-supplement).
Retain the original comparison criteria and discrepancies; the owner
cancelled dedicated minor precision investigations. Conditional transition,
envelope, anchor and 12-hour routes are outside this acceptance.

| Capability | Reference/acceptance |
|---|---|
| GSDM depth | BoM 2003 Appendix 2, 110 km² worked example; manual factors, published curve readings and rounded depth checks; independently check digitisation/point and intermediate duration interpolation |
| GSDM spatial | Appendix 2.2 annular area/volume example; synthetic intersections, orientation, empty bands, unrounded versus adopted depth |
| GTSMR depth | 2005 guide §§5.1–5.2 worked examples; independently verified raw tables/factors, winter errata and source precision |
| GTSMR spatial | §3 TAF ratios; synthetic nonuniform field, subarea partition, volume consistency and coverage |
| GSAM ordinary preliminary | October 2006 guide; seasonal A/B worksheet controls, independently checked prepared resources, bounded installed native/manual replay, applicability refusals, AVM, TAF and gross export closure; [qualification and limits](GSAM_QUALIFICATION.md) |
| Zones | Official zone definitions; boundary/transition/multipart, seasons, exact area and duration limits, point approximation |
| GIS | Known geometry/CRS, grid centres and NoData, source versus derived raster agreement; automatic DEM roughness algorithm independently qualified only for its deferred scope; manual terrain remains the initial route |
| Envelope | Lower bounds, nondecreasing depths, GSDM anchors, 24 h priority, 12 h candidate, infeasibility and departures; explicit adoption |
| Temporal | Source pattern, nonnegative increments, total depth and exact duration, explicit interval timing, supported area and season |
| Model export | Independent format consumer or local native check when authorised; mass, units, first/last intervals, gross vs excess; no runoff/PMF qualification |
| Reports | Deterministic replay, source hashes, raw/preliminary/adopted separation, visible limitations and blocked methods |
| Software | pytest, Ruff, strict Pyright, build, distribution inspection and clean installed wheel; one routine Windows Python 3.11 lane on PR/main, with targeted additional compatibility checks when justified |

For prepared numerical resources, check full table transcription independently against the original cells/printed values, digitised curves against independent readings and withheld anchors with predeclared tolerances, and metadata, units, domains, monotonicity where required, checksums, deterministic regeneration and installed-wheel resource access. Confirm every advertised installed calculation runs with only the wheel and any required versioned prepared data pack, without original BoM PDF/XLS/ASC/shapefile/archive inputs, development extraction dependencies or network. No legacy-format fallback. Independently compare every parsed original raster cell and NoData mask with its prepared binary representation; verify numeric precision, grid alignment, native cell extraction, spatial coverage and representative zonal averages. Test measured windowed I/O and memory usage. Verify original source locators, SHA-256 provenance, conversion records and applicable licence/disclaimer/attribution in every distribution, data pack and API/CLI source lookup. Under #28 verify the pinned canonical datapack release and schema compatibility, artifact checksums/sizes, safe extraction, rejection of corrupt/incompatible packs, atomic activation and reproducible version replay. If compact assets are bundled, verify exact identity against the pinned canonical release. No real-data publication before rights/science admission and owner approval. For PDF-derived GIS, independently test held-out geographic controls, positional errors, topology/attributes, overlaps, scale-appropriate boundary uncertainty, CRS and coverage; reject automatic lookup when georeferencing is unqualified. Verify GeoPackage/GeoTIFF loading and original/derived provenance separately. See [resource specification](DATA_RESOURCES.md).

Use synthetic public fixtures; use restricted worked examples in authorised local verification only until rights approved. Report source precision and predeclare tolerances, do not tune tolerances retrospectively. Record known source inconsistencies, independent reference computations, exact commit, dependency versions and environment. Separate calculation status, engineering review and source admission. A partial supported matrix is acceptable; unsupported methods, unqualified data, invalid geometry and missing factors must be explicitly rejected or reported as unavailable. Publication requires owner approval.

