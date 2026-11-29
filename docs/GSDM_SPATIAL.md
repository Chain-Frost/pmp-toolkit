# GSDM spatial rainfall (WP11, provisional)

The implementation follows BoM (June 2003), GSDM section 6, steps 1–8
([publication](https://www.bom.gov.au/water/designRainfalls/pmp/document/GSDM.pdf)).
No source ellipse coordinates or Table 2 values are included. This is a
synthetic software increment, not a qualified BoM storm or an engineering
adoption.

## Geometry and arithmetic

Use fitted ellipse parameters from the already extracted Figure 6
contours, relative to an explicit local-metre anchor. No shared aspect
ratio, centre law or common axis angle is assumed. Preserve the fitted
semi-axes, centre and angle. For A–H, scale both fitted axes by the
same factor to enforce the published Table 2 area analytically; for
I/J, retain fitted dimensions and null nominal areas. The runtime
generates 2048 angular vertices per ellipse with an explicit correction
for polygon tessellation area. The v1 trace remains a diagnostic
reference; calculations refuse uncalibrated nominal areas.
Specify the anchor as `Placement(x, y, clockwise_deg,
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

Use the placement frame directly for all GSDM spatial calculations.
Retain the original source catchment polygon. Transform it once into the
placement frame only if the source CRS differs, using PROJ and the common
source-edge segmentization convention. For projected data, the default
is therefore the original CRS with its original polygon edges. No
mandatory Australian Albers transformation, post-projection ellipse
rescaling or projection-area threshold is used. Area is planar area in
the selected CRS, converted to km² using its squared axis-unit factor.
Choose a suitable local engineering projection; planar grid areas are
not asserted to equal geodesic areas. The shared preliminary resolver
continues to retain its existing equal-area receipt for other methods.

The fit records the actual calculation frame, area and geometry.
If the supplied bound preliminary GSDM estimate used the shared resolver's
area instead, recompute the candidate from the same DDA and factors using
the spatial calculation area. Retain the original as input_estimate and
the consistent candidate as estimate. Refuse an unrelated area.
Subareas, grid cells and all spatial volumes use that same calculation
frame; the caller selects the output CRS independently. Validate
nesting in the calculation frame. The anchor is not inferred from the
catchment centroid.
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
annuli. For other CRSs, transform contours and the parent from the calculation
frame without resizing them. Form bands between the projected
contours before clipping them to the projected parent. The canonical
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
catchment (including holes and multipart components). In Section 6 Step 2,
a fully filled interval uses the prescribed enclosed-area difference,
not a measurement of the printed contour. A partly filled interval uses
its GIS intersection area. Require the prescribed area to agree with the
calibrated physical area to numerical tolerance and require catchment
area closure. A completely filled ellipse selects the explicit Table 2
initial mean components; partial coverage uses the matching Figure 4
DDA and duration. Reuse the engine's
terrain weighting and used MAF/EAF, without rounding intermediate depths.
The full-coverage test uses topology; approximate agreement with a printed
nominal area is not a coverage test. The uncalibrated trace and fit residuals remain evidence for independent
source qualification. Report prescribed ring area/depth separately from
physical_ring_areas_km2 and physical_ring_depths_mm: the latter integrates
the same raw prescribed volume over the actual polygon, so numerical
tessellation/overlay differences cannot lose rainfall volume. Missing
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

The bound result retains both the input and spatial-area depth estimates, template, placement,
all candidate contour coverage for that placement, ring geometries and raw
physical volume. The raw-minus-adjusted difference remains visible.
An explicit adopted target with evidence can normalise all raw depths by a
single factor; an explicit duration-specific climate multiplier with evidence
then scales that stage once, preserving the historical result.

Use aggregate_subareas with an exact, complete partition of real polygons
(or caller-supplied clipped grid cells) resolved using the existing GIS
contract. It integrates actual intersection areas in the selected calculation frame, retains the existing resolved geometry identity, validates coverage of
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


## Prepared resources (versioned handoff)

The two JSON resources are resolved with the existing Registry's pinned
manifest, source notice, hash and admission checks. They belong to the
same selected GSDM pack; no raw source files are read. The decoders and
synthetic fixtures are implemented; final source-specific producer
agreement and source admission remain outstanding.

- gsdm.spatial-template / gsdm.spatial-template-v1, manifest units m.
  Top-level keys schema, coordinate_units ("m"), anchor_evidence (nonblank
  text describing the chosen local origin and the evidence for the source scale and orientation), contours
  (ordered array). Each contour has ellipse_id, nominal_area_km2 and
  coordinates (explicitly closed array of [x,y] metre pairs). Known nominal
  areas increase independently of actual geometric areas. The eight Table 2
  contours require printed nominal areas. For outer contours I and J, use
  null when a printed nominal area is unavailable. Validate topology and
  nesting; preserve nonconcentric offsets. No ellipse dimensions inferred.
- gsdm.spatial-template / gsdm.spatial-template-v2, manifest units m.
  Same top-level keys as v1; each contour has ellipse_id,
  nominal_area_km2 (null for I/J), center_x_m, center_y_m,
  fitted_semi_major_m, fitted_semi_minor_m, and major_axis_deg (degrees
  counterclockwise from positive x, in [0, 180)). Source-derived
  fitted axes are retained, not overwritten by nominal-area calibration.
  The fitted local area and nominal area are independent. The producer
  must retain the trace hash, fitting algorithm, residual and uncertainty
  evidence in the authorised preparation receipt. Use v2 for corrected
  calculations; the old v1 format remains readable for diagnostics.
- gsdm.table2 / gsdm.table2-v1, manifest units mm. Top-level keys schema
  and durations (ordered native Figure 4 duration minutes). Each duration
  has duration_minutes and rows (eight source-ordered ellipse categories).
  Each row has ellipse_id, smooth_mm, rough_mm. All 176 printed anchors
  are preserved. The ordered categories must match the first eight template
  contours. Exact duration selection only. Short durations use combined
  only if both printed values agree exactly; otherwise refuse. No invented
  missing outer categories, interpolation, correction or smoothing.

Use load_spatial_resources(registry), then
loaded.table2.select(estimate.inputs.duration_s) with loaded.template
in calculate_spatial. Both bound references are retained; explicit manual
template/table pairs remain available for synthetic or worksheet work.

## Conservative grid arrays

Use GridSpec(west, north, x_resolution, y_resolution, width, height,
crs=None) and grid_rainfall(result, spec). The default CRS is the result
output CRS (normally the input file CRS); supply an independent explicit
CRS if required. The grid is north-up with caller-selected origin,
resolution in CRS axis units, dimensions and alignment. Each cell is
transformed directly into the selected spatial calculation CRS if needed, clipped to the
canonical catchment and intersected with the canonical rainfall bands.
No centroid sampling. Intersect cells directly with the already clipped
rings. Independently compare cell/catchment intersections, bounding the sum
of absolute local coverage discrepancies by the catchment-scale numerical
closure tolerance (1e-9 relative, 1e-12 km² absolute); this avoids treating
tiny floating-point boundary slivers as significant fractions of a cell.
Verify coverage and nonoverlap and per-ring, raw and gross volume closure. The provisional budget is
100,000 cells; large-grid performance is not qualified.

The receipt exposes Float64 arrays for full and covered physical area,
raw and gross volume, raw and gross clipped-cell mean depths and a
full-cell-equivalent gross depth. Outside-catchment depth is NaN, area
covered and volume are zero. The full-cell equivalent conserves volume
if a downstream model applies rainfall across the whole cell; clipped
means require the corresponding covered area. Do not confuse these
interpretations. Numeric arrays are read-only and independent of raster
writing. WP15 can write the selected depth array with the declared CRS,
extent, alignment and NoData; preserve the area/volume receipt separately.
