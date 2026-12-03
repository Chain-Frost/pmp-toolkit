# GSDM geographic duration qualification — issue #54

Source review, 3 December 2026. **Automatic applicability remains unchanged.**
This is a permanent scientific decision record and predeclared follow-up
protocol, not a newly qualified regional dataset.

## Evidence and interpretation

Reviewed [BoM June 2003 GSDM](https://www.bom.gov.au/water/designRainfalls/document/GSDM.pdf),
printed pp. 5, 7, 16, 23–24 (PDF pages 11, 13, 22, 29–30), and the official
[A3 Figure 2](https://www.bom.gov.au/water/designRainfalls/pmp/document/Fig2_A3.pdf)
linked from the [download page](https://www.bom.gov.au/water/designRainfalls/pmp/gsdm_document.shtml).
The larger map identifies an Albers Equal-Area Conic projection with standard
parallels 16°30′ S and 34°30′ S. Do not assume this is the runtime Australian
Albers CRS (EPSG:9473); the figure does not fully specify its datum, central
meridian, latitude of origin or false offsets. Use independent graticule
controls when registering the figure, not a CRS guess.

- Section 4.1 establishes fixed three- and six-hour regions and linear
  interpolation within the intervening regions. Figure 2 depicts separate
  mainland and Tasmanian boundaries. The six-hour region is not defined
  by a single latitude or by membership in a GTSMR/GSAM zone.
- Appendix 2 locates a hypothetical 110 km² catchment at 36°25′ S,
  148°15′ E, in the intermediate zone, and reports a five-hour limit.
  A central coordinate is supplied, but there is no catchment polygon,
  specified centroid computation, transect/distance definition, rule for
  mixed catchments or explicit duration-limit rounding convention.
- The prior nearest-adjacent-line distance ratio gave about 5.56 h
  (approximately +33.6 minutes compared with the reported value).
  The worksheet lists 4, 5 and 6 h nodes above 3 h; taking the lower
  integer hour would produce the example value, but that observation
  does not qualify flooring or the underlying distance metric. Section
  4.5 addresses interpolation of rainfall depths, not how the geographic
  duration limit is interpolated or rounded. Do not tune the method to
  the example.
- Retain the 1,000 km² ordinary limit and the existing southern seasonal
  conditions (section 7, 500 km², April–November and south of 30° S).
  Section 2.4 describes combining appropriate short- and long-duration
  methods. The current BoM procedure similarly combines GSDM and GTSMR
  where appropriate; this is not a license to override a geographic
  duration limit or derive one from the other method's zone. See the
  [BoM design rainfall guidance](https://www.bom.gov.au/water/designRainfalls/)
  and [GTSMR correction record](https://www.bom.gov.au/water/designRainfalls/pmp/gtsmr_cd.shtml).
  Preserve the reviewed transition interpretation and separate external
  method gates under #19/#21.

## Accepted baseline and scope of this review

The pinned starting revisions are Toolkit
`1cfa7a9465709c11464b83ff8415cf9dbcfb66ba` and Datapack
`ed04ed96e2691bb3900bd2549b25ee532fee6119`. The immutable
[public.3 release](https://github.com/Chain-Frost/pmp-datapack/releases/tag/v0.1.0-public.3)
at `ef694013d6a346d6a424ed25d23b796a9a6060d6` retains the accepted
20 payloads. GitHub release metadata identifies the vectors ZIP SHA-256
`72f29c155f3ccc3a42e0f1898e17827865d17e3161124d79d223010ba7245f7a`
and detached index SHA-256
`5ba6c4a914f464afb0d332ae9867724b84a2b6f414e840e5c26984236affdabe`.
Prior [custody receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/25#issuecomment-7275476692)
binds the unchanged GeoPackage
`85032e6323a498a5869a451d44f4b5de82610415b4328ad1e49905a94a96b3a6`
and rule JSON
`3e88d37ca42c491f678c2d5e1b49e83d84e812c4435c38510328b483873eab3f`.
These are recorded identities, not fresh byte hashes from this review.

[WP05's installed replay](https://github.com/Chain-Frost/pmp-toolkit/issues/7#issuecomment-7265662379)
found four cuts and 29 dangles against classified source coverage and
retained the 54/56 outcomes plus the separately sized seam probe.
[Independent disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7265738246)
accepts 5 km solely as a conservative project review screen. Source
positional error is unknown; the screen is not an accuracy estimate or
confidence interval. The existing adopted assignment EPSG:4283, no
coordinate changes to source geometries, exact coverage and seasonal
restrictions remain in force. No new source bytes were retrieved and
rehash-verified here.

## A narrower extension is possible in principle

The existing `gsdm_controls` and null `gsdm_distance_policy` already
separate exact fixed-region eligibility from intermediate interpolation.
The loader requires a complete, unambiguous native partition before
accepting face controls. A rejected claimed partition blocks GSDM
rules while independently qualified long-duration method rules remain.
The admitted baseline with empty controls and null policy instead
retains the automatic three-hour floor. Do not replace that admitted
baseline with an incomplete claimed partition.

Qualify fixed-region interiors first, independently of the unresolved
intermediate-distance convention. With a complete reviewed partition,
the existing whole-catchment coverage and boundary screen can qualify
up to 6 h in fixed six-hour interiors without a distance policy.
Intermediate cases above 3 h and mixed/boundary cases remain uncertain.
Explicit evidence for a manual method limit remains supported via the
existing depth-candidate API; see [GSDM](../GSDM.md). A partial independently
qualified six-hour overlay would require a separate reviewed resource
contract: the complement of a partial overlay is unknown, not proof of a
three-hour region. No such geometry or schema is warranted until the
source evidence is available.

## Predeclared local qualification protocol

1. Reuse the public.3 vectors and original native archive/verification
   receipt. Hash exact index, ZIP, manifest, rule and GeoPackage before
   analysis. Inspect the official A3 figure's actual bytes/vector paths,
   original acquisition metadata and edition. Identify every cut/dangle
   by feature, endpoint and location; distinguish coastline mismatch,
   islands, and actual line gaps. Compare with the A3 map in its own
   registration. Do not snap, extend or close original features. Do not
   derive a boundary from feature order or from unrelated method zones.
2. Seek written BoM clarification (contact listed on the download
   page: ifdrevision@bom.gov.au): authoritative duration-region GIS
   geometry and edition, side and interpolation coordinate/transect,
   any duration rounding, catchment reference and cross-boundary rule,
   island/coast handling, datum and source positional precision.
   An A3-derived overlay is an alternative only with verified lineage,
   source-consistent closure and independent review; no unsupported
   polygon closure. Preserve original bytes and geometry in Datapack.
3. Before comparing candidate geometry, have an independent reader
   record graticule registration controls and withheld controls across
   mainland and Tasmania, and label interior/transition controls from
   the source map without looking at the native GIS answer. Preselect
   northern interior (e.g. Katherine), central interior (Alice Springs),
   west/east coastal strips and both sides of the Tasmanian bands. Include
   Appendix 2 separately; its coordinates convert to (148.25,
   -36.4166666667) degrees, but do not invent its catchment shape.
   The proposed map-registration acceptance limit is 0.5 mm at the
   original A3 print scale per withheld graticule control, converted
   using the local map scale; report individual residuals, maximum,
   line-width/digitization uncertainty and native-vs-map deviations.
   This is a registration quality criterion, not measured source
   positional accuracy. Fix controls and criteria before fitting; if
   registration fails, withhold the overlay, not increase the tolerance.
4. For numerical comparison require the Appendix 2 reported 5 h limit
   and the independent geographic controls to agree with a source-backed
   convention; retain unrounded results and all differences. Apply a
   display-precision rounding tolerance only if the source establishes
   the rounding rule. Do not select an interpolation that merely
   reproduces 5 h. No numerical tolerance permits interpolation to
   cross the source's fixed 3 or 6 h bounds.
5. For a candidate fixed or interpolated domain, exercise full resolved
   catchments wholly inside, tangent to and straddling each relevant
   boundary, separated multipart sites, partial/outside coverage,
   point-area screening, exact area/duration limits, the 30° S split
   and GTSMR/GSAM overlaps. Require exact classification agreement with
   the independently declared cases and no new coverage. Check boundary
   sensitivity at 0/5/10 km (diagnostic only) and existing projection/
   segmentization against the source map; keep the accepted 5 km screen
   unless independent evidence justifies a reviewed replacement. Do not
   equate distance from a line with guaranteed positional correctness.
6. If defensible geography is obtained, bind the exact reviewed rule
   and source payloads in a new immutable Datapack version. Reuse
   current loader when possible. Exercise the installed compatible wheel
   offline with the new pinned profile and focused boundary controls;
   preserve the original public.3 and its accepted behaviour. Require
   independent scientific review by PMP2-A and owner approval for data
   publication or broader engineering acceptance. Keep the bounded
   release independent of this extension.

The follow-up has not executed actual-vector comparison, georeferencing,
new installed-wheel qualification or any new BoM-approved interpretation.
The new regression covers invented fixed bands only; it is software
evidence, not validation of BoM boundaries or a replacement for WP05.
