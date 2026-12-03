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

## Owner-local execution, 3 December 2026

**Disposition.** Figure 2 and the native lines agree on the geography of
well-separated interiors. They do not establish a complete land partition.
The accepted public.3 rule continues to admit the three-hour floor. No
six-hour overlay, new datum assignment, or interpolation policy is proposed.
Fixed six-hour eligibility remains separable from intermediate interpolation
once a source-consistent domain has passed independent review.

### Custody and native parity

PR #66 entered local review at
`ac1fe7e354c01621c3189505400fa4f922648135`. Both main refs matched the
starting revisions above. Windows CI run
[47004205624](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/47004205624)
passed and PMP2-A reviewed that head as a protocol and synthetic-regression
change. That review preceded this execution.

The freshly downloaded immutable release ZIP and detached index, and the
extracted GeoPackage and rule, matched all four pins above. The vectors
manifest SHA-256 is
`2f19612cccaac28ac8f111ee6052a9172674273e6931eaa5d76aee87587a40f6`.
The owner-held October 2006 GSAM CD archive `GSAM_CD_Oct_06.7z`
(206,558,050 bytes) hashed to
`9ad9b67f6f4c823d15205268342ad7821960f5b3ee9ebcc9ffbef8088746e560`.
Both shapefiles' eight original components matched the distribution
verification pins, and the retained parity receipt rehashed to
`a2dd465a48b91073b07bea08e72aeba1ff66e5d0cf255f9555a4858e457a527a`.
A fresh read of the archive members and immutable GeoPackage agreed on the
eight zone and three limit FIDs, normalized geometry at zero coordinate
tolerance, and source attributes. The shapefile reader represented the
blank zone label as null, while SQLite retained an empty string. The
shapefile PRJ declares GDA94. The approved EPSG:4283 working assignment
and the distinct question of historical coordinate provenance are retained.

### A3 registration and line comparison

The downloaded [official A3 Figure 2](https://www.bom.gov.au/water/designRainfalls/pmp/document/Fig2_A3.pdf)
SHA-256 is
`cd18432ef215bbd2e5f6865c584283740469385d81e30f9462aec5bc38bb5b4e`.
Its 936,435 bytes contain one 420 × 297 mm PDF 1.3 page and no raster
image objects. The PDF metadata records Adobe Illustrator 9 and a 6 June
2003 creation date. PyMuPDF 2.2 exposed 1,317 drawings, including the
graticule and the four principal coloured limit strokes. The principal
strokes contain 213, 19, 209 and 33 straight segments respectively for
mainland 6 h, Tasmanian 6 h, mainland 3 h and Tasmanian 3 h (PyMuPDF
zero-based drawing indices 1304, 1305, 1306 and 1303). An extra short
stroke lies along the mainland 3 h line, and two different-colour marks at
the page centre are outside the duration linework. Band sides were read
from Figure 2 labels. Native features were matched by their limit attribute
and geographic location.

The control set was recorded from the PDF graticule before the fit and
native comparison by the analyst who ran the comparison. The independent
reader required by the protocol still needs to repeat it. Fit controls
were 120° and 140° E at 20° and 40° S. Project longitude and latitude with
the stated Albers parallels, using GRS80 as a comparison ellipsoid and
135° E, 0° origin and zero offsets as computational choices. Fit one
uniform page scale, one rotation and two translation components by
least squares, with PDF y measured down. The fitted scale was
1:13,615,411, with rotation −0.003369° in the x-right, y-down
representation. The translation was (623.4898, −193.6801) PDF points.
The parameters describe a page registration and leave the historical
datum and projection origin open. EPSG:9473 was used separately for
runtime-space diagnostics only.

| Graticule lon, lat (°) | PDF x, y (pt) | Role | Residual (mm) | Projected equivalent (m) |
| --- | --- | --- | ---: | ---: |
| 120, −20 | 299.8062, 273.4653 | Fit | 0.00650 | 89 |
| 140, −20 | 731.6260, 257.4214 | Fit | 0.00495 | 67 |
| 120, −40 | 351.2695, 734.0381 | Fit | 0.01601 | 218 |
| 140, −40 | 714.4727, 720.4639 | Fit | 0.01534 | 209 |
| 130, −20 | 515.4082, 257.4214 | Withheld | 0.00045 | 6 |
| 150, −20 | 947.2275, 273.4653 | Withheld | 0.01448 | 197 |
| 130, −30 | 524.0469, 490.4238 | Withheld | 0.00973 | 132 |
| 150, −30 | 921.3115, 505.2324 | Withheld | 0.02984 | 406 |
| 130, −40 | 532.5625, 720.4639 | Withheld | 0.02995 | 408 |
| 150, −40 | 895.7666, 734.0381 | Withheld | 0.02214 | 301 |
| 120, −30 | 325.7227, 505.2324 | Withheld | 0.01453 | 198 |
| 140, −30 | 722.9883, 490.4238 | Withheld | 0.00178 | 24 |

Eight measurable withheld intersections met the predeclared 0.5 mm
limit. Two preselected intersections at 10° S lacked crossing strokes in
the label gaps and were left unmeasured. A sphere sensitivity fit on the
same four control points gave a maximum withheld residual of 0.43862 mm
(5.98 km). The PDF duration stroke is 1 pt wide (0.353 mm, about 4.80 km
across at the fitted scale). The PDF supplies its centreline directly,
without manual digitization. Graticule residuals include the
straight-segment representation of the curves. The centreline distance
and print stroke width leave the underlying cartographic precision unknown.

Compare each PDF centreline against the assigned native line projected
into the fitted figure model, segmentizing native degree segments at
0.01°. Measure both directions over 1,001 equally spaced samples apiece,
including endpoints. Distances are in the fitted Albers map plane.

| Limit | Native→A3 median / p95 / max (km) | A3→native median / p95 / max (km) |
| --- | --- | --- |
| Mainland 6 h | 0.444 / 1.846 / 2.060 | 0.441 / 1.839 / 2.052 |
| Tasmania 6 h | 0.464 / 1.210 / 2.354 | 0.463 / 1.172 / 1.925 |
| Mainland 3 h | 0.490 / 1.754 / 2.334 | 0.489 / 1.751 / 2.307 |
| Tasmania 3 h | 0.586 / 0.851 / 2.249 | 0.585 / 0.850 / 2.044 |

All samples were within 5 km in this comparison. A map registration and
comparison against closely matching source linework cannot establish
source positional accuracy. The 5 km project screen remains in effect.
Runtime-Albers distance probes on each of the four native limit parts
gave the same 0/5/10 km pattern. A crossing triggered all three screens.
Footprints about 2.5 km clear triggered 5 and 10 km, footprints about
7.5 km clear triggered 10 km only, and those about 12.5 km clear
triggered none. These probes measured proximity to open source lines.

### Coverage and topology

In the native coordinate plane, form the classified coverage union and
intersect each of the four duration parts with it. Node the resulting
segments against the coverage boundary and run GEOS polygonize-full.
This reproduced 1,378 polygon outputs, four cuts, 29 dangles and zero
invalid rings. The two named duration lines do not intersect each other.
Each mainland line is a continuous source part, as is each Tasmanian
line. The cuts and dangles arise from their relationship to the separate
method coverage and from overlay noding. In particular, the western
mainland 3 h line crosses small uncovered intervals of about 0.00010°
and 0.00005° near 122.37° E and 122.02° E. The southwest 6 h end is
0.18328° inside the nearest coverage boundary at its tip and crosses an
uncovered interval 0.27476° long before re-entering. Bass Strait and
the Tasmanian coast/islands generate separate clipped fragments. Eleven
dangles are at floating-point scale (7.1 × 10⁻¹⁵° to 5.1 × 10⁻¹⁴°).
Eastern mainland fragments coincide with the coastal/inland coverage
margins and noding junctions. The observed gaps are coverage gaps
along continuous limit parts. Their authoritative intended treatment
is unresolved.

The table reports both ends in longitude, latitude order on the
assigned native coordinate plane. The part index is zero-based within
each source feature. FID 0 is 6 h and FID 1 is 3 h. Part 0 is mainland,
part 1 Tasmania. Approximate lengths are planar degrees. Coincident
printed endpoints on the shortest rows are rounded.

| Output | FID/part | Endpoints (°) | Length (°) | Observed context |
| --- | --- | --- | ---: | --- |
| C01 | 0/0 | 119.69814, -34.07162 to 150.28236, -32.91118 | 53.2609845 | WA end crosses coastal coverage with an offshore interval. Eastern terminal node lies on the inland coverage edge. |
| C02 | 1/0 | 122.36996, -26.02302 to 122.02006, -27.70458 | 1.7237874 | Interior WA boundary break separates this short segment at both ends. |
| C03 | 1/0 | 144.13458, -38.43503 to 122.37001, -26.02293 | 43.3542562 | Victorian coastal attachment to small interior WA coverage break. |
| C04 | 0/0 | 149.57660, -34.96809 to 146.03802, -38.81283 | 5.8219542 | Coastal/inland margin in NSW to Bass Strait coastal contact. |
| D01 | 0/0 | 119.58515, -33.91591 to 119.70188, -34.06951 | 0.1929279 | Native WA endpoint is inside coverage. The line then exits across the coast. |
| D02 | 1/0 | 122.02006, -27.70463 to 122.90015, -33.74761 | 6.2207839 | Separated by documented WA interior coverage breaks. |
| D03 | 1/0 | 122.36996, -26.02302 to 122.36996, -26.02302 | 7.11e-15 | Floating-point overlay fragment. |
| D04 | 1/0 | 122.37001, -26.02293 to 122.37001, -26.02293 | 2.01e-14 | Floating-point overlay fragment. |
| D05 | 1/0 | 122.90015, -33.74761 to 122.99381, -33.88385 | 0.1653343 | Near-coastal WA fragment before the final offshore interval. |
| D06 | 1/0 | 144.13458, -38.43503 to 144.13458, -38.43503 | 7.11e-15 | Floating-point overlay fragment. |
| D07 | 0/1 | 144.72679, -40.64771 to 144.72287, -40.64390 | 0.0054652 | NW Tasmanian coastal/island fragment. |
| D08 | 0/1 | 144.72679, -40.64771 to 144.72679, -40.64771 | 7.11e-15 | Floating-point overlay fragment. |
| D09 | 1/1 | 146.86644, -43.63571 to 144.73923, -41.25882 | 3.3276362 | Tasmanian three-hour path ends within coverage at its NW end. |
| D10 | 0/1 | 144.80599, -40.72467 to 144.79346, -40.71250 | 0.0174641 | NW Tasmanian coastal/island fragment. |
| D11 | 0/1 | 144.80599, -40.72467 to 144.80599, -40.72467 | 7.11e-15 | Floating-point overlay fragment. |
| D12 | 0/1 | 147.13140, -43.25022 to 144.80937, -40.72796 | 3.6862428 | Main Tasmanian six-hour segment ends at separate coastal coverage boundaries. |
| D13 | 0/0 | 146.03802, -38.81283 to 146.03802, -38.81283 | 7.11e-15 | Floating-point overlay fragment. |
| D14 | 0/1 | 147.13270, -43.25502 to 147.13260, -43.25465 | 0.0003839 | SE Tasmanian coastal/island fragment. |
| D15 | 0/1 | 147.14364, -43.29546 to 147.14198, -43.28932 | 0.0063604 | SE Tasmanian coastal/island fragment. |
| D16 | 0/1 | 147.17824, -43.42326 to 147.17266, -43.40267 | 0.0213339 | SE Tasmanian coastal/island fragment. |
| D17 | 0/1 | 147.17266, -43.40267 to 147.17266, -43.40267 | 1.42e-14 | Floating-point overlay fragment. |
| D18 | 0/1 | 147.17330, -43.39777 to 147.17845, -43.42297 | 0.0257252 | SE Tasmanian coastal/island fragment. |
| D19 | 0/1 | 147.17330, -43.39777 to 147.17330, -43.39777 | 2.13e-14 | Floating-point overlay fragment. |
| D20 | 0/0 | 149.57660, -34.96809 to 149.57660, -34.96809 | 7.11e-15 | Floating-point overlay fragment. |
| D21 | 0/0 | 149.73189, -34.44634 to 149.57660, -34.96809 | 0.5466461 | NSW internal coastal/inland coverage seam and overlay noding. |
| D22 | 0/0 | 149.78634, -34.36327 to 149.73189, -34.44634 | 0.0993197 | NSW internal coastal/inland coverage seam and overlay noding. |
| D23 | 0/0 | 149.80017, -34.34217 to 149.78634, -34.36327 | 0.025231 | NSW internal coastal/inland coverage seam and overlay noding. |
| D24 | 0/0 | 149.80730, -34.33131 to 149.80017, -34.34217 | 0.0129884 | NSW internal coastal/inland coverage seam and overlay noding. |
| D25 | 0/0 | 149.80730, -34.33131 to 149.80730, -34.33131 | 5.12e-14 | Floating-point overlay fragment. |
| D26 | 0/0 | 149.81943, -34.31280 to 149.80730, -34.33131 | 0.0221354 | NSW internal coastal/inland coverage seam and overlay noding. |
| D27 | 0/0 | 149.81943, -34.31280 to 149.81943, -34.31280 | 7.11e-15 | Floating-point overlay fragment. |
| D28 | 0/0 | 150.27651, -32.92062 to 149.81943, -34.31280 | 1.5118123 | NSW internal coastal/inland coverage seam and overlay noding. |
| D29 | 0/0 | 150.28236, -32.91118 to 150.27651, -32.92062 | 0.0111026 | NSW internal coastal/inland coverage seam and overlay noding. |

The A3 duration strokes also terminate at or near the depicted coast.
They provide open linework and a cartographic coastline. An authoritative
connection from the line endpoints to the admitted native land coverage,
including islands, is still required. Neither the printed map nor the
finite polygon output supplies the missing edges by itself.

### Geographic controls and Appendix 2

| Coordinate (lon, lat) | Figure 2 reading | A3 / native distance to nearest limit (km) |
| --- | --- | --- |
| 132.26, −14.47 (Katherine) | Fixed 6 h | 436.51 / 436.75 |
| 133.88, −23.70 (Alice Springs) | Fixed 3 h | 360.83 / 360.34 |
| 115.00, −26.00 | Western fixed 6 h | 328.97 / 328.86 |
| 152.90, −27.80 | Eastern fixed 6 h | 110.45 / 109.49 |
| 145.35, −42.25 | West of Tasmanian 3 h stroke, outside admitted coverage | 56.48 / 56.28 |
| 147.40, −42.25 | Eastern Tasmania fixed 6 h | 39.19 / 38.62 |
| 146.00, −42.25 | West of the Tasmanian 3 h stroke, contrary to tentative intermediate pick | 13.33 / 13.70 |
| 148.25, −36.4166667 (Appendix 2) | Mainland intermediate | 8.57 / 10.23 |

The original western Tasmanian coordinate could not establish a land
interior control. Supplemental exploratory points at (145.70, −42.10)
and (146.60, −42.25) lie within native coverage on the western 3 h
side and in the intermediate strip respectively. An independent reader
should declare Tasmanian controls before reviewing the comparison.

Appendix 2 supplies a central coordinate, a nominal area of 110 km²
and a reported five-hour limit. Applying the same previously rejected
nearest-line ratio to the registered A3 yields 61.175873 km from the
3 h line and 8.567560 km from the 6 h line, or 5.631468 h
(+37.888 minutes). Native lines in runtime Albers give 59.385414 km
and 10.238370 km, or 5.558842 h (+33.531 minutes). Both sources locate
the example in the intermediate strip, and both diagnostics miss the
published control. No geographic duration rule is inferred from the
worksheet's duration nodes. The centre was used for a location
diagnostic without reconstructing the source catchment.

### Review and BoM enquiry

The owner-ready enquiry requests the authoritative edition and GIS
domain, the intended mainland and Tasmanian coastline/island closures,
coordinate reference and known precision, and the applicable usage
terms. It asks for the original Appendix 2 construction, the governing
interpolation coordinate or transect, any rounding, the catchment rule
for contact and mixed or multipart catchments, and confirmation of the
seasonal interpretation. It is prepared for owner transmission.

PMP2-A should repeat the graticule and map-side readings independently,
with withheld southern controls, then verify the source-coverage
diagnosis and disposition. Any later candidate requires independent
confirmation against the protocol's full-catchment acceptance cases,
a pinned Datapack resource and a Windows Python 3.11 offline wheel
assessment before publication or broader engineering acceptance.

### Windows software and offline applicability checks

Windows CPython 3.11.16 passed 31 focused applicability tests and all
454 tests. Ruff lint and format checks passed. Pyright reported zero
errors when pointed at the Python 3.11 environment used for the checks.
The offline wheel, built from `ac1fe7e354c01621c3189505400fa4f922648135`
before the documentation-only follow-up, had SHA-256
`99993c2869ab52375244fa77f7302a764da1d9ad33afd114ddfd5d15df0b1ce3`.
All 47 installed package members matched that wheel. The installer
verified the trusted detached index and profile. The runtime bound the
manifest, rule and two GeoPackage-backed resources to their exact hashes.
PROJ networking was disabled and a Python socket audit hook enforced
offline assessment.

All 43 baseline decisions agreed with the declared conservative
expectations in the final replay. Covered desktop fixture footprints
retained the 3 h floor and withheld 6 h for mainland and Tasmanian
interiors, footprints straddling each mainland limit, and same-side
and mixed-side multipart footprints. Partial/outside source coverage
and the point-area control returned uncertain at 3 h. The small
Appendix 2 location probe withheld 5 h. Annual 1,000 km² and winter,
April and November 500 km² cases passed at the exact cap and failed
1 km² above it. March and December had no admitted rule. Winter north
of 30° S was outside the seasonal domain and touching or crossing the
split returned uncertain. GSAM Coastal in eastern Tasmania and inland
GTSMR retained their separately admitted eligibility. An initial
replay used an oversized crossing fixture and reapplied the geographic
CRS to the already-projected exact-area fixtures. The final replay
corrected these harness inputs without touching runtime code.

Separate geometric diagnostics confirmed exact point contact with each
of the four projected native limit parts. In EPSG:9473, the largest
sampled line displacement from comparing the 0.01° segmentized paths
with vertex-only projection was 42.3 m. The largest diagnostic
Hausdorff distance from the segmentized projected native line to its
registered A3 counterpart was 2.48 km. These contact and distance
probes do not confer eligibility. Full candidate tests apply when
there is a source-consistent region to assess.
