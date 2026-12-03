# WP12 — GTSMR spatial rainfall distribution (#14)

## Scope and inputs

Section 3 of the BoM GTSMR guidebook distributes an explicitly selected
catchment gross depth using the ratio of native topographic adjustment
factor (TAF) means. This implementation does not select a method, season,
duration, preliminary/adopted depth or climate scenario. It never reruns
ARF, MAF, DAF, TAF depth adjustment, losses or envelope calculation.
Supply an explicit `SelectedGrossDepth` with duration in seconds, gross
depth in mm, a nonblank depth reference and (if applicable) a scenario
reference. Scenario depth has already been adjusted upstream; do not
apply a second uplift. Zero gross depth is supported.

`rainfall.gtsmr_spatial.distribute_taf` is the dependency-free numerical
kernel, using independently established physical areas (km²) and TAF means.
`distribute_from_registry` uses one selected `RegistrySet` and the existing
native-centre provider for `bom.gtsmr.taf`, `bom.native-grid-v1`.
It requires the dimensionless source-precision Float64 raster, and the
same immutable resource, grid and native CRS for every polygon. Use the
owner-adopted GDA94-tagged private raster where authorized; do not infer
the historical publisher datum or relabel ordinary user geometries.

The caller supplies explicit catchment and subarea polygon WKT in the
raster CRS. This is the same native-input convention as the GTSMR depth
engine. Existing GIS `resolve_geometry` supplies physical area in
EPSG:9473 and retains source/working geometry identities and GIS versions.
Both native and projected partitions must be exact: positive real
polygons, unique nonblank subarea IDs, no gaps or interior overlap.
A source boundary may need common vertices at subarea junctions to
preserve exact topology after the existing segmentized transformation.
This draft deliberately refuses a transformed partition that no longer
closes exactly rather than snapping, filling or relaxing the GIS contract.
No alternate CRS transformation or tolerance-based geometry repair is
introduced. A pure caller must independently establish these requirements.

The native provider includes boundary centres, excludes hole interiors,
and refuses no points, selected NoData/nonfinite cells, partial raster
extent or mismatched CRS. TAF means must be in [1, 2], the existing
engine's worksheet bounds; there is no new per-cell range decoder.
If a centre lies on shared boundaries, the independent native means may
both include it. Preserve these selections, report the excess of the sum
of child centre counts over the parent count, and do not reassign centres
or force the child counts to equal the parent count. Source-specific
boundary convention is not newly scientifically qualified here.
Optional `expected_catchment_taf` verifies that an upstream receipt
matches every field of the current native receipt, including exact WKB,
selection counts, coverage, masks and mean (matching NaN NoData markers
are treated as equal).

## Depth and physical volume accounting

For catchment selected depth P and native catchment mean T, subarea i has
raw multiplier t_i/T and raw gross depth P_i = P * t_i/T. There is no
intermediate rounding. Return the native means and all original provider
receipts, including resource version/hash, notices, native CRS, selected
counts, coverage, geometry identity and grid metadata. Physical area A_i
is not the number of native raster centres or their fraction of the
catchment count.

The catchment target is V = 1000 * A * P (m³, with A in km² and P in mm).
Report each raw volume V_i = 1000 * A_i * P_i, the summed raw volume and
signed imbalance (sum V_i minus V). Native grid-point averaging does not
guarantee zero imbalance when the physical areas differ from the grid
centre weights. No area-weighted value replaces the native TAF mean.

Only a nonblank explicit `normalization_reference` enables the candidate
conservative normalization. Its factor is A / sum(A_i * t_i/T), which is
equivalent to V / sum(V_i) for positive selected depth and also defined
for zero depth. Report the factor, reference, normalized per-subarea
depths and volumes, and normalized total separately; never overwrite raw
values. Check area and normalized volume closure with relative tolerance
1e-12 (floating-point arithmetic only, not a topology tolerance).
The factor is independent of selected depth; a uniform upstream scenario
scale propagates once. BoM HRS8 §4.4, Eq. (11), requires normalized ratios
for a mass-conserving design distribution. The raw native-ratio result is
diagnostic if it does not already close to the independently selected
parent volume; retain it and explicitly request normalization for design.
The assessing engineer must still check local design PMP depths and the
physical partition; the toolkit does not silently cap subarea depths or
adopt a design. See the [WP18 scientific disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7257816469).

## Consumer contract and validation

Method-specific TAFSubareaResult records expose identifier, area_km2, raw_depth_mm,
raw_volume_m3 and optional normalized_depth_mm/normalized_volume_m3.
The parent record exposes selected_depth, target_volume_m3, raw_volume_m3,
raw_volume_imbalance_m3, optional normalization_reference,
normalization_factor and normalized_volume_m3. Method-specific TAF and
geometry receipts remain separate. These are provisional in-memory records,
not a new common wire schema or automatically adopted depths. Coordinate
with WP11 (#13, merged #44), reports (#17), model export (#18) and workflow
(#42). The native result's `gross_subareas` property returns the shared
`rainfall.spatial.SubareaGrossDepth` receipt, reused unchanged from WP11
PR #44 at `7c5806b46e55efbb9ef815d0efeb4aae234977d6`. It retains the
working geometry fingerprint, raw_volume_mm_km2 = area_km2 * raw_depth_mm,
the explicit normalization factor (identity 1 when not requested), and
climate_factor = 1 because the selected event depth is already adjusted.
Use it with the original method-specific result and selected event identity;
it is not a second climate adjustment or implicit adoption. Use
`design_storm_from_spatial_depths` with a `ParentGrossTarget` built from the
independently selected parent physical area and final gross depth for design
exports. The neutral adapter without that target remains diagnostic-only. The exact raw
TAF formula depth remains in the method result. The shared file is the
same Git blob as WP11's reviewed file; neither WP11's method engine nor
source data is imported into this PR.

Synthetic tests check nonuniform and uniform factors, unequal physical
areas, explicit normalization, zero depth, upstream scenario scaling,
invalid bounds and topology, shared-centre selection, pinned resource
identity, hole and multipart geometries, and provider coverage refusals.
An exact rational reference tests 64 independently weighted nonuniform
partitions, and the adapter verifies shared receipt geometry, units,
normalization and single scenario scaling. A small fractional raster-row
example checks physical volume independently using GRS80 area integration,
not a substitute for native means. The package and offline base-wheel
smoke exercise the pure kernel without optional GIS dependencies.

The earlier pending independent software/scientific review is complete within
[#20's bounded disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277935764). The installed GIS readback and independent
normalized parent-volume controls passed; retain raw imbalance diagnostics,
source-boundary limitations and explicit normalization. The admitted native
rasters are available in public.3. No automatic engineering adoption or
official PMP certification.
