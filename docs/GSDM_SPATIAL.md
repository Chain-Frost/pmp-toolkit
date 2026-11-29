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
ellipse reconstruction. The current geometry convention places these local
offsets in the existing EPSG:9473 equal-area working plane with explicit
clockwise rotation from the native template grid orientation. This is a
grid orientation, not true north; local projection distortion and orientation
sensitivity require source-specific qualification. The input anchor is not
inferred from the catchment centroid. All candidate placements may be evaluated
with fit_template; the first covering contour is selected for each fixed
placement. No global optimisation or flood maximisation is claimed.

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
