# Provisional GIS resolution and applicability (WP03 / WP05)

This branch depends on WP02 (#30). It does not freeze the assessment JSON schema,
admit a dataset, supply national method rules, perform a PMP calculation, or
establish engineering acceptance.

## Installation and input

Install the optional extra `pmp-toolkit[gis]` for GIS operations; the common
contract and existing CLI remain dependency-free. Use Shapely 2.1, PyProj 3.7+
and Pyogrio 0.12.1+ (raw GDAL/WKB access avoids a required GeoPandas stack).
NumPy is used directly. Windows and Linux 3.11/3.14 installation and native
libraries require exact-head verification. The partially untyped GIS library APIs have file-local unknown-type diagnostic
exceptions; strict Pyright remains enabled elsewhere. These exceptions require
review before acceptance.

```python
from pmp_toolkit.core.models import GeometryCatchment, PointAreaCatchment
from pmp_toolkit.gis.catchments import resolve_catchment

screening = resolve_catchment(PointAreaCatchment(145, -38, "EPSG:4326", 10))
assert screening.screening and screening.geometry is None

polygon = resolve_catchment(GeometryCatchment("POLYGON ((145 -38, 145.01 -38, 145.01 -37.99, 145 -38))", "EPSG:4326"))
assert polygon.area_km2 > 0
```

- `resolve_geometry` also accepts a Shapely polygon/multipolygon and explicit
  CRS. Reject empty, nonpolygonal, invalid topology, nonfinite coordinates,
  Z/M geometry, unknown or unsupported CRS. Never repair/dissolve unspecified
  features or silently reassign CRS. The working domain is the EPSG:9473
  Australian geographic bounding rectangle; this is not a PMP method domain.
- `resolve_catchment(VectorCatchment(...))` accepts trusted, stable local
  GeoPackage, Shapefile and GeoJSON. Multiple layers require an explicit
  layer; multiple features require an explicit ID field and IDs. Selected
  polygons may touch but must not have overlapping interiors. Preserve holes
  and multipart geometry. Only nonblank text/integer IDs are supported.
  An unnamed single feature uses the file-local FID; that ID is meaningful only
  together with the hashed file snapshot. Shapefile sidecars including PRJ are
  required; hash recognized optional sidecars too. Do not read live SQLite
  files with WAL/SHM/journal. GeoJSON without a CRS uses the format's standard
  WGS84 longitude/latitude interpretation. Reject driver mismatch, unsupported
  geometry declarations and GDAL warnings. Use trusted local files only;
  untrusted-file sandboxing and resource limits remain CLI/provider scope.
- `read_point_batch` consumes a strict point/area CSV with the literal header
  `id,x,y,crs,area_km2`. The input is representative-point screening, never an
  outlet or real catchment. Geometry validation is performed during resolution.
  `read_catchment_batch` also accepts a mixed-kind CSV with unique headers
  `id,kind` plus relevant fields. Kind-specific fields: vector
  (`path,layer,id_field,feature_ids`, the last a JSON string array); geometry
  (`wkt,crs`); point_area
  (`x,y,crs,area_km2,role,footprint,aspect_ratio,orientation_deg`);
  manual (`area_km2,manual_evidence_id`). Nonempty irrelevant fields,
  duplicate IDs/headers, unknown fields and malformed rows reject. Paths
  remain as submitted; the workflow must define the relative path base.
- `validate_partition` requires true polygon inputs, unique child identifiers,
  containment and disjoint interiors; when complete, require exact union
  equality in the working geometry. No implicit sliver tolerance, snapping or
  geometry repair. Near-equal transformed partitions may require source review.

## Area and resolved identity

Use GDA2020 Australian Albers (EPSG:9473), always GIS x/y order. For geometry
already in EPSG:9473 preserve the original edges. Otherwise densify straight
source-CRS edges at at most 0.01 degree or 1000 metres in source units, then
transform with PROJ (no ballpark transform; errors propagate). Area is the
working polygon's planar square metres divided by 1e6. Densification defines
a provisional source-edge approximation, not a universal accuracy guarantee;
independently bound convergence, datum transformations and operation/grid
availability before engineering release. The 2-million-coordinate limit avoids
unbounded segmentization. Support real holes and multipolygon components.

Point/area retains declared area and representative role. A point estimate
may have zero area. Explicit circle/ellipse uses local ellipsoidal equal-area
projection centred on the representative coordinate, 256 vertices, orientation
clockwise from true north and polygon area correction. Record both the declared
area and actual projected footprint area. An approximate footprint is always
screening, even if it is wholly inside an eligibility zone. Manual area
retains its value and optional evidence ID; no location is inferred.

Proposed receipt for #4/#5 (in-memory `ResolvedCatchment`, not a new wire
contract): source kind, validated source WKT, exact working polygon in
EPSG:9473, area and area method identifier, normalized source/working WKB
SHA-256 with versioned domain separation and CRS identity, resolved vector
layer/ID field/IDs and all recognized contributing file SHA-256 values.
Retain point-area input/footprint and actual sample point; no fabricated
geometry digest for pure point/manual. A geometry digest is exact normalized
encoding identity, not equivalence across different CRS, vertex
densification, library versions or datum transformations. GIS library versions
are recorded; exact operation/grid and build identities must be included in
engineering release evidence (#20). Keep local file names private in public
reports. File hashing before/after reading detects ordinary changes, not an
adversarial or concurrent-writer snapshot guarantee.

## Method-selection interface

`ZoneRule` accepts a provider-supplied method, season, zone ID, explicit
duration set, inclusive area limits, EPSG:9473 region and source coverage,
boundary uncertainty in working-grid metres, and a WP02 resource reference.
The provider must attest admission, scientific qualification, coordinate
normalization, applicable boundary convention and resource completeness
before constructing these rules; identity alone is not admission. No
defaults, built-in Australian zones, or extrapolation. The same zone can
have separate duration-specific rules with nonoverlapping duration sets.

`evaluate_applicability` returns every supplied zone case for an explicit
method/season/duration. `evaluate_candidates` evaluates explicit combinations
without selecting a winner. Missing rules or unqualified durations are
NOT_ASSESSED, not ineligible. Callers can explicitly distinguish missing,
incompatible, unadmitted and unassessed zone resources. Outside a qualified area range or disjoint
within verified coverage is NOT_APPLICABLE. Partial coverage, partial
overlap, boundary contact/uncertainty, representative points and approximate
footprints remain UNCERTAIN. Whole polygons strictly inside qualified regions
may be APPLICABLE; READY refers to supplied zone evidence alone, not
calculation inputs or implementation. Overlap and coverage fractions use the
working polygon area, not BoM grid-point inclusion. Do not conflate the two.

GSAM/WCTas remain external/unimplemented. Actual GSDM/GTSMR duration regions,
seasons, area bounds, transition conventions, inclusion/interpolation and
positional uncertainty must come from admitted source resources (#25/#6);
actual method selection and explicit override policy remain subject to
scientific review. No largest-rainfall shortcut. The native GSDM duration
limit lines are not closed regions: a separately verified construction
and attribution of region sides/domain is needed before using them here.

## Validation and remaining gates

Synthetic tests cover analytic areas/holes/multipart, geodesic area comparison,
axis order and projected datum handling, invalid polygons/CRS, point/manual
and approximate footprints, partition validation, vector selection and
file identities, CSV, duration rules, overlaps, boundary contact, coverage,
missing rules and candidate multiplicity. No BoM source data are included.
Before acceptance: run Ruff, strict Pyright, pytest and distribution checks;
verify on Windows/Linux supported interpreters; independent review of edge
convention/densification convergence, footprint geometry, and provider/receipt
contract. Independently qualify real zone boundaries and source coverage;
test native centre inclusion and fractional-cell aggregation in the relevant
raster work package (do not infer these from polygon intersection). No
scientific or distribution readiness is claimed by this initial interface.
