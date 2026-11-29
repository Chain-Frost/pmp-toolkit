# GSDM spatial rainfall (WP11, provisional)

The implementation follows BoM (June 2003), GSDM section 6, steps 1–8
([publication](https://www.bom.gov.au/water/designRainfalls/pmp/document/GSDM.pdf)).
No source ellipse coordinates or Table 2 values are included. This is a
synthetic software increment, not a qualified BoM storm or an engineering
adoption.

## Geometry and arithmetic

Supply nested, ordered, simple polygons in metres relative to an explicit
template anchor. Figure 6 contours are not assumed concentric. Retain
source nominal area separately from geometric area; no implicit scaling or
ellipse reconstruction. Specify the anchor as `Placement(x, y, clockwise_deg,
evidence, crs=None)`. If no placement CRS is supplied, x/y are in the original
catchment input CRS, including a vector file's CRS. For a projected CRS
(e.g. MGA94 or MGA2020), the template is placed in that grid using the CRS
axis units, and rotation is clockwise relative to the template's native
orientation and grid north. Use a locally appropriate projection: projection
scale and grid convergence are not assumed negligible. For a geographic
CRS, x/y are longitude/latitude in degrees and the template is placed in a
local metre-based Lambert azimuthal equal-area frame on the supplied datum,
centred at the anchor; orientation is relative to north at the anchor.
No angle is silently converted between grid north and true north.

Transform placed contours to the existing internal EPSG:9473 equal-area
calculation plane for catchment intersection and physical volumes. All CRS
transformations use the common GIS helpers and PROJ, with the existing
source-edge segmentization convention. Record placement input CRS, placement
frame CRS, angle reference, and area CRS in the fit. Retain the original
frame polygons separately from the area-plane polygons. No user has to
convert their input files to Australian Albers. Source scale, projection
distortion and orientation sensitivity still require independent
qualification. The anchor is not inferred from the catchment centroid.
All candidate placements may be evaluated with fit_template; the first
covering contour is selected for each fixed placement. No global
optimisation or flood maximisation is claimed.

### Output CRS

`calculate_spatial(..., output_crs=None)` returns `result.output` with
contour polygons in fit order and ring polygons in result order, and an
explicit output CRS WKT. The default output CRS is the original catchment
input CRS, independently of the placement CRS; supply an explicit CRS to
override it. A zero-area ring has no output polygon (None); boundary-only
contacts are excluded. For the calculation CRS, return the canonical area-plane contours and
annuli. For other CRSs, transform contours from the placement frame and
the parent from the calculation plane, then intersect/difference those
boundaries in the output CRS. This avoids invalid self-intersections from
independently transforming thin clipped-ring slivers. The canonical
enclosing contour determines the final enclosure of the output parent;
refuse changes to ring occupancy or nesting rather than guessing a
replacement depth. The output geometries use the common source-edge
approximation and need not reproduce the original input vertices exactly
after a projection round trip. They are not a second area calculation.

Internal fit/ring geometries and all numerical area, depth and volume
results remain in the canonical calculation convention, regardless of the
output CRS. In particular, do not compute physical areas in degrees or
recalculate rainfall totals from output polygon areas. Output subarea
polygons can use their original input or the common reproject_polygon
helper; their canonical gross depth receipts are unchanged. Raster export
will require a user-selected output grid CRS, resolution and alignment.
Raster generation and writing remain a separate implementation step.

Example (synthetic projected input, explicit output):

```python
placement = Placement(500_000, 5_800_000, 30, "reviewed grid placement", crs="EPSG:7855")
result = calculate_spatial(parent, template, placement, estimate, dda, table2, output_crs="EPSG:4283")
# result.output.crs_wkt identifies the output polygons; ring depths are in result.rings.
```

For each occupied annulus, intersect its actual polygon with the real
catchment (including holes and multipart components). A completely filled
ellipse selects the explicit Table 2 initial mean components; partial
coverage uses the matching Figure 4 DDA and duration. Reuse the engine's
terrain weighting and used MAF/EAF, without rounding intermediate depths.
The full-coverage test uses topology; approximate agreement with a printed
nominal area is not a coverage test. Differences between geometric and
printed areas remain evidence for independent source qualification. Missing
full-ellipse data refuse; no automatic substitution of DDA or interpolation
of Table 2. Table 2 entries at short durations use the combined component
after independent equality checks between the printed terrain categories.

Enclosed volume is cumulative catchment area times adjusted mean depth;
incremental volume is the difference of successive enclosed volumes. An
empty annulus inherits the previous cumulative state and has no ring depth.
Negative volume and incomplete fit refuse; no clipping or silent scaling.
The pure derive_ring_depths function is available for the private worksheet
arithmetic replay without claiming geographic placement. Physical volume
units are mm km² (multiply by 1000 for m³).

The bound result retains the original depth estimate, template, placement,
all candidate contour coverage for that placement, ring geometries and raw
physical volume. The raw-minus-adjusted difference remains visible.
An explicit adopted target with evidence can normalise all raw depths by a
single factor; an explicit duration-specific climate multiplier with evidence
then scales that stage once, preserving the historical result.

Use aggregate_subareas with an exact, complete partition of real polygons
(or caller-supplied clipped grid cells) resolved using the existing GIS
contract. It integrates actual intersection areas, validates coverage of
every ring and checks raw, normalised and scenario mass closure. It returns
SubareaGrossDepth receipts (identifier, geometry hash, physical area, raw
volume, factors and derived gross depths) for WP12/15/16 coordination. Grid
generation, georeferenced raster writing, wire-schema integration and
large-grid performance are not part of this initial increment.

## Outstanding source and acceptance gates

- Agree versioned prepared Figure 6 and Table 2 IDs, schemas and registry
  decoder with #24/#25 and Datapack. The typed explicit inputs are provisional,
  not a final payload or a source admission. Do not repeat the 176-anchor
  transcription. No invented production template.
- Qualify the actual contour geometry, source scale, placement frame,
  geometric versus printed area, local projection and orientation sensitivity;
  compare a verified independent geometry reference. Explicit candidate
  centre/orientation selection is not a proof of globally smallest fit.
- Run the existing authorised private 49-row BoM/Sorell packet under #20,
  retaining printed arithmetic precision and discrepancies. This is a
  separate acceptance gate from the geographic fit. No reconstruction or
  publication of those rows.
- Confirm the common subarea/provenance shape with #14/#17/#18 and add
  targeted installed GIS-wheel and independent numerical/geometry validation.
