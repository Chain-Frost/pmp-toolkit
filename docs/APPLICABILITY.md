# Qualified national method applicability (WP05)

The prepared vector resources are not themselves a reviewed applicability
policy. This loader joins the existing provider, conservative GIS evaluator and
rule-driven assessment workflow. It deliberately ships no guessed BoM
attribute map or default qualification digest. The exact installed native
feature inventory and scientific interpretation must be independently reviewed
before a national assessment can be qualified. The bounded public.3 rule is now admitted and installed via the vectors profile; see [current status](STATUS.md) and [installation](DATAPACK.md#install-public3). The 5 km screen is a conservative project convention (source positional error unknown); the three-hour automatic GSDM floor is retained. Longer duration qualification remains #54, and GSAM calculation is separately gated.

## Source basis and limits

- BoM (June 2003), *The Estimation of Probable Maximum Precipitation in
  Australia: Generalised Short-Duration Method*, sections 4.1 and 7, figure 2:
  three- and six-hour limits, linear intermediate duration interpolation,
  catchment area up to 1,000 km²; April–November south of 30° S, seasonal
  area at most 500 km². The GSDM calculation retains the existing DDA duration
  domain (minimum 15 minutes) and its separate seasonal calculation workflow.
- BoM (2003, HRS8), *Generalised Tropical Storm Method Revised*, sections
  5.1–5.3, and the September 2005 corrected guidebook: coastal, inland and
  SW WA winter cases; area 1–150,000 km². Use the current engine's source table
  duration axes, not historical maximum-duration extrapolation. Coastal
  summer and annual share the engine's annual table; SW WA uses its distinct
  winter table. Other winter coastal estimates require special BoM material
  and are not supplied by that table.
- BoM GTSMR correction notice (26 May 2004): transition-layer hollow
  symbology is a display correction, not a geometry repair. Preserve the
  original overlaps. HRS8 section 5.3 describes the WA transition with an
  inland tropical estimate, whereas the September 2005 corrected guidebook,
  section 2.1.2 (p. 5) and Worksheet 1 (p. 30), explicitly specify GTSMR
  Coastal and GSAM Inland. Use that later operational interpretation when
  the held vector edition and review establish its applicability; do not
  choose one by feature order. The NSW coastal transition combines GTSMR
  Coastal and GSAM Coastal. Ordinary GSAM qualification does not cover the
  WA transition, including overlapping ordinary features. Interior and partial
  WA overlaps remain uncertain under national GSAM rules. See the separate
  [WA transition disposition](WA_TRANSITION.md).
- September 2005 guidebook, Table 1.1 (p. 2) and Figure 1.2 (p. 3):
  ordinary GSAM annual domains span 1–40,000 km² with area-band, state and
  special-request restrictions; 12 h is an interpolation for areas below
  1,000 km², and the 72/96 h limits depend on location. Above 40,000 km²
  requires special request. The loader validates only an outer ordinary
  envelope of 1–40,000 km² and 12–96 h; the reviewed record must identify
  the supported common domain of each full semantic region. It must not
  generalise state-specific limits over an entire GSAM region. Where
  geography-specific qualification cannot be expressed with the native
  zones, leave those durations unqualified. No special-request calculation
  or interpolation is implemented here.
- WCTas: separate annual method; Table 1.1 identifies southwest Tasmania,
  3,000 km² and 24–72 h (12 h via interpolation). The loader accepts only
  explicitly qualified 24–72 h external domains and requires the held
  method source to establish exact area limits and unlabelled-feature
  interpretation. Both GSAM and WCTas remain external/blocked for
  calculation even where eligible.

References: see [SOURCES.md](SOURCES.md), [GIS contract](COMMON_CONTRACTS.md),
[vector preparation receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/25#issuecomment-7242997588),
and [Datapack #2](https://github.com/Chain-Frost/pmp-datapack/pull/2).
The original loader change did not redistribute data. The reviewed public.3 profile now distributes the admitted native vectors and rule record.

## Qualification record, schema 1

The qualification JSON is an independently reviewed policy record, not a
new reference data provider. Prefer the existing pinned Registry JSON route:
`bom.pmp.applicability-rules` / `bom.pmp.applicability-rules-v1`, JSON in the
same vectors profile as both GeoPackage resources. The profile's trusted
index and manifest pin the record and its source data together. To avoid a
self-referential manifest digest, the bundled record uses null for
`vector_manifest_sha256`; the loader verifies co-membership and records the
actual installed manifest. For owner-local source qualification only, an
explicit sidecar can instead bind the exact vector manifest and carry an
independently reviewed SHA-256. All keys are required; unrecognised keys fail.
The GeoPackage digest and exact inventory are always required. Use `read_vector` with the named fields to inventory the
actual resource. The record must include:

| Key | Meaning |
| --- | --- |
| schema_version | Integer 1 |
| review | Source editions, review receipt and reviewer reference |
| vector_manifest_sha256 | Exact installed vector manifest hash for sidecars; null only for same-profile installed rule record |
| geopackage_sha256 | Exact shared native GeoPackage hash |
| features | Eight records with integer `fid`, exact `label` (PMP_ZONE), numeric `area` (Area, preserve integer/real type), and reviewed `role` |
| zone_uncertainty_m | Reviewed nonnegative zone boundary uncertainty |
| duration_uncertainty_m | Reviewed nonnegative duration boundary uncertainty |
| wa_tropical_zone | coastal (2005 guide), inland (older HRS8 interpretation), or null if unresolved |
| inland_precedence | Explicit reviewed boolean for overlapping ordinary coastal/inland zones |
| gsdm_controls | Reviewed interior longitude/latitude/band controls, one or more per face; [] if not qualified |
| gsdm_distance_policy | null or `albers-nearest-adjacent-lines-whole-catchment-bounds-v1` |
| external_domains | Reviewed GSAM/WCTas role/season/duration/area domains, or [] if not qualified |

Roles: gtsmr-coastal, gtsmr-inland, swwa-winter, gsam-coastal, gsam-inland,
coastal-transition, wa-transition, and one of wctas, tasmania-envelope or
unclassified.
These are internal semantic roles, not asserted literal source attributes.
The eight native records, including the blank and sentinel values, must
match exactly. Where the reviewed blank feature identifies a Tasmania land
envelope overlapping the Tasmanian GSAM Coastal Zone, bind it as
`tasmania-envelope`. The WCTas rule region uses its difference with GSAM
Coastal, following BoM HRS7 section 1 and Figure 1.2. This is a derived rule
region. Its source feature remains intact, and the external domain still uses
the `wctas` role. External domains are objects with `role`, `season` (annual,
summer or winter), `durations_s` (unique positive integer seconds),
`min_area_km2`, `max_area_km2`, and a nonblank `evidence` reference.
Use only supported source axes; no implicit interpolation of external methods.
Separate records for a role and season may define different area bounds for
disjoint duration sets; overlapping durations are refused. Missing peer
GSAM domains do not establish geographic exclusion; external area bounds
only establish exclusion after confirming full qualified coverage. For any area or
duration needing special BoM material, do not qualify the ordinary record
as if that material were available.

The source line labels are `3 hour Limit Line`, `6 hour Limit Line`,
and `30° South Limit Line`. Controls use `longitude`, `latitude` and
`band` (three, intermediate or six). The implementation nodes the native
lines with the classified source coverage boundary, polygonizes the result
without snapping and refuses incomplete or contradictory partitions.
Unqualified controls permit only the conservative three-hour floor.
The 30° S seasonal split is used only when the named line confirms that
parallel. The evaluator projects the qualified coverage features individually
and applies the projected parallel to their union. Catchment containment
remains exact and the reviewed uncertainty still applies at the boundary.
Independently projected duration faces are intersected with that coverage
before rule construction: differing segmentization chords cannot enlarge
source coverage. This overlay is not a qualification of the native
linework or distance convention. Do not silently move any original source
features.

The proposed intermediate convention uses EPSG:9473 distances to adjacent
three- and six-hour line segments. At a point, limit = 10,800 +
10,800*d3/(d3+d6) seconds. For polygons, nearest distances, bounding-box
diagonal and reviewed uncertainty give conservative lower and upper bounds;
only durations at or below the lower bound pass; above the upper bound fail;
between bounds remain uncertain. This specific distance convention is an
implementation proposal requiring source qualification, not a claim that
the BoM guide uniquely specifies this algorithm. Null leaves intermediate
durations above three hours uncertain. If the native topology fails,
long-duration rules remain available independently.

Existing GIS resolution handles GDA94/GDA2020 and WGS84 interchange. The
source resources must already be EPSG:4283. No custom datum transformations,
new providers, coastline repair, raster conversion or source geometry changes
are used. Partial coverage, mixed zones, boundary uncertainty and screening
points remain uncertain through the existing evaluator.

## Use

```sh
pmp-toolkit assess request.json --config project.json
# For an independently reviewed owner-local sidecar instead:
pmp-toolkit assess request.json --config project.json \
  --qualification reviewed-rules.json --qualification-sha256 REVIEWED_SHA256
```

This is eligibility-only by default. Add `--route native --area-evidence ID`
or `--route manual --area-evidence ID` to request preliminary calculation.
Manual factors still require explicit request overrides and one explicitly
selected season. Python callers can use `assess_australian` with case-specific
`CandidateOptions`. The automatic GSDM limit passed to the existing engine is
a conservative maximum of applicable requested durations, not a new source
maximum estimate; an explicit user override may further restrict calculation.

Default discovery retains all four methods and annual/winter pairs. For an
explicit summer inland case the source eligibility is retained, but the
existing engine supports the inland annual route only. Coastal winter outside
SW WA is unresolved, not scientifically excluded by the SW WA rule. Explicit
method, season and duration selections are respected; default durations use
qualified native table axes. Monthly GSDM eligibility can be queried
explicitly, but seasonal adjustment remains separate. Missing, incompatible
and unadmitted resources and unknown domains do not establish scientific
inapplicability. External-method cases and unsupported calculations remain in
the result. No governing rainfall, flood or engineering adoption is selected.

CLI output contains the canonical assessment, rule decisions and any
preliminary calculation receipts. See the [synthetic profiles](../tests/bom_fixtures.py) and
[rule tests](../tests/test_bom_rules.py) for invented qualification examples. No BoM policy is established by
these synthetic tests. Owner-local verification must bind the held edition,
actual attributes, overlap/precedence, blank record interpretation, coverage,
seasonal and distance convention, and representative catchments before
qualifying an actual record. Issue #20 retains scientific acceptance.

## Named-site screening maps

Use the optional GIS dependencies and an installed, verified profile containing
the national rules and both vector layers. This example uses the project file
from the [installation guide](DATAPACK.md#install-datapack-v12) and illustrative
coordinates in Western Australia and Queensland. Run it offline from the
directory containing your configured project file.

```python
from pathlib import Path

from pmp_toolkit.core.models import Footprint, Method, Season, SeasonKind
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.gis.screening import ScreeningSite, write_screening_map

registries = read_project_config(Path("project.json")).open_registries()
sites = (
    ScreeningSite("Perth", 115.86, -31.95),
    ScreeningSite("Brisbane", 153.025, -27.47),
    ScreeningSite("WA-interior", 124.0, -28.0),
    ScreeningSite("Offshore", 115.0, -31.95),
    ScreeningSite("Reserved", 114.0, -20.0, sampled=False),
)
annual = write_screening_map(
    Path("annual"),
    registries,
    sites,
    crs="EPSG:7844",
    area_km2=100.0,
    footprint=Footprint.POINT_SAMPLE,
    season=Season(SeasonKind.ANNUAL),
    durations_s=(10800, 86400),
)
winter = write_screening_map(
    Path("winter"),
    registries,
    sites,
    crs="EPSG:7844",
    area_km2=100.0,
    footprint=Footprint.POINT_SAMPLE,
    season=Season(SeasonKind.WINTER),
    durations_s=(86400,),
    methods=(Method.GTSMR,),
)
```

Open `screening.qgs` in each new folder. Keep the GeoPackage beside the project.
Each layer filters one method, zone, season, duration in seconds, area and
footprint. Toggle layers individually to compare coincident observations.
The built-in QGIS legend describes the reason for each result. Inspect the
attributes or `screening.csv` to see every simultaneous candidate. Space
between named points has no inferred coverage.

- For spreadsheet safety, the CSV prefixes labels starting with an
  apostrophe, `=`, `+`, `-` or `@` with one apostrophe. Use the GeoPackage,
  JSON or Python results for original site IDs, including leading zeros.
- Supply x then y, using one supported CRS per run. All site IDs must be unique
  within and across partitions. Coordinates must fall inside the supported
  Australian working rectangle even for unsampled sites. A valid point outside
  source coverage retains that uncertainty. Invalid coordinates, missing packs
  or failed verification abort the bundle. Use a new output directory.
- Point samples retain the existing near-boundary and coverage reasons.
  `Footprint.CIRCLE` supplies approximate overlap and coverage fractions at
  the stated positive area. Its marker shows the representative coordinate.
  Inspect the fractions separately. The circle remains an approximation even
  at full overlap. No nearest-zone substitution, terrain inference or area
  interpolation between sites is performed.
- `sampled=False` reserves a named location. Its rows carry `unsampled`
  independently of an unavailable duration, absent rule or exclusion.
  Combine named-site batches by sorting on `site_id` and `scenario_id`
  with the same verified profile and parameters. This operation has no grid,
  cell spacing or inferred origin.
- `screening.json` records input coordinates, sampling assumptions, rule
  qualification and resource hashes. The output CRS is EPSG:9473.
  Only zones present in the qualified rules can appear by name. In particular,
  an absent Inland GSAM rule or a WA coverage gap cannot qualify Inland GSAM.
  A missing long-duration GSDM rule stays unassessed.
- The outputs are for screening only. No polygon eligibility, adopted depth,
  PMP estimate or flood result follows from them. Review source permissions
  before sharing derived maps. No national layer is bundled.
