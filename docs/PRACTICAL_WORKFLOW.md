# Practical polygon assessment

This workflow composes the existing source-qualified methods, spatial/temporal
engines and exporters. It produces preliminary assessment evidence, not an
automatically adopted PMP. Keep the returned rule decisions, candidates and
source references with the engineering assessment. The examples are executable
after substituting your own input paths, feature IDs and reviewed engineering
choices. Numbers in the examples are illustrative input values, not regional
recommendations.

## 1. Select data once

Install the toolkit with GIS, reporting and (for model exports) models extras,
as described in [RELEASE.md](RELEASE.md). Obtain the immutable
[public.3 datapack](https://github.com/Chain-Frost/pmp-datapack/releases/tag/v0.1.0-public.3).
Copy [public3-project.json](../examples/public3-project.json) into your working
directory as `project.json`, and place the seven profile ZIPs and detached
indices in `downloads/`. The example configuration pins the SHA-256 of every
published detached index. Verify the release identity and trust the pins before
installation; do not generate a new trust pin from an untrusted download.

For example, with PowerShell in the working directory:

```powershell
$config = Get-Content project.json -Raw | ConvertFrom-Json
foreach ($index in $config.indices) {
    $archive = $index.path -replace '\.index\.json$', '.zip'
    pmp-toolkit data install $archive --data-root $config.data_root --index $index.path $index.sha256
    if ($LASTEXITCODE -ne 0) { throw "Datapack installation failed: $archive" }
}
pmp-toolkit data verify --config project.json
```

The same configuration is used for every CLI command and Python call.
Its relative paths are resolved relative to the configuration file, and the
selected profile hashes are checked. No network access, implicit latest version,
source workbook or original reference GIS files are needed at runtime.

## 2. Single catchment: eligibility and depth

For a single-feature Shapefile omit the layer and feature selectors.
For a GeoPackage with multiple features, select the layer, ID field and
feature explicitly. First inspect eligibility without supplying terrain values:

```powershell
pmp-toolkit assess-polygon catchments.gpkg --config project.json --layer catchments --id-field catchment_id --feature-id A --eligibility-only
```

Calculate a selected GSDM case, requesting a Word worksheet and a canonical
assessment result suitable for subsequent scenario replay:

```powershell
pmp-toolkit assess-polygon catchments.gpkg --config project.json --layer catchments --id-field catchment_id --feature-id A --method gsdm --season annual --duration-s 3600 --duration-s 7200 --area-evidence "Project GIS revision 1" --mean-elevation-m 1200 --smooth-fraction 0.6 --rough-fraction 0.4 --input-evidence "Project terrain assessment revision 1" --report-docx assessment.docx --result-json assessment.json
```

Use either `--mean-elevation-m` or `--eaf`; provide both terrain fractions
when required. Missing inputs or unresolved applicable cases remain visible
in the result. Select only supported durations. Repeated method, season and
duration options form the existing assessment selection; omit them to discover
the available rule axes. The report and JSON outputs are optional and refuse
to overwrite existing files. They are not a single atomic publication.
The standard output remains the complete assessment trace, not the canonical
result file used by the existing `scenario` command.

Equivalent Python, retaining the typed records and numerical values:

```python
from pathlib import Path

from pmp_toolkit.core.codec import result_to_json
from pmp_toolkit.core.models import Method, Season, SeasonKind
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.reporting import render_docx, rule_assessment_report_data
from pmp_toolkit.workflow import assess_polygon

registries = read_project_config(Path("project.json")).open_registries()
path = Path("catchments.gpkg").absolute()
annual = Season(SeasonKind.ANNUAL)
run = assess_polygon(
    path,
    registries,
    layer="catchments",
    id_field="catchment_id",
    feature_ids=("A",),
    methods=(Method.GSDM,),
    seasons=(annual,),
    durations_s=(3600, 7200),
    area_evidence="Project GIS revision 1",
    mean_elevation_m=1200,
    smooth_fraction=0.6,
    rough_fraction=0.4,
    input_evidence="Project terrain assessment revision 1",
)
for case in run.result.cases:
    print(case.case_id, case.applicability, case.calculation, case.diagnostics)
    for depth in case.depths:
        print(depth.duration_s, depth.adjusted_mm, depth.preliminary_rounded_mm, depth.adopted_mm)

report = rule_assessment_report_data(run)
with Path("assessment.docx").open("xb") as output:
    output.write(render_docx(report))
with Path("assessment.json").open("x", encoding="utf-8") as output:
    output.write(result_to_json(run.result))
# report.depth_rows, run.decisions and run.candidates retain numeric evidence.
```

## 3. Multiple independent catchments and duration envelopes

Reuse the opened registry set rather than building data providers for each
catchment. Use one assessment per independent catchment; supplying several
feature IDs in one call instead describes their combined polygon.

```python
from pmp_toolkit.core.models import CalculationStatus

# Example per-catchment inputs; replace with actual independently checked values.
terrain = {"A": (1200, 0.6, 0.4), "B": (350, 0.9, 0.1)}
results = {}
for identifier, (elevation, smooth, rough) in terrain.items():
    results[identifier] = assess_polygon(
        path,
        registries,
        layer="catchments",
        id_field="catchment_id",
        feature_ids=(identifier,),
        methods=(Method.GSDM,),
        seasons=(annual,),
        durations_s=(3600, 7200),
        mean_elevation_m=elevation,
        smooth_fraction=smooth,
        rough_fraction=rough,
        area_evidence=f"Project GIS revision 1: {identifier}",
        input_evidence=f"Project terrain assessment revision 1: {identifier}",
    )
```

For long-duration tropical calculations use the native GTSMR route; GSDM
terrain inputs are not required for this method. The rule mapping determines
the candidate zone, not the user's desired zone.

```python
long_run = assess_polygon(
    path,
    registries,
    layer="catchments",
    id_field="catchment_id",
    feature_ids=("A",),
    methods=(Method.GTSMR,),
    seasons=(annual,),
    area_evidence="Project GIS revision 1",
)
for case in long_run.result.cases:
    print(case.case_id, case.zone_id, case.calculation, case.diagnostics)
```

If an envelope is supported, select the exact complete GTSMR and GSDM
candidate traces for the same catchment, season, area evidence and pack
selection. No missing short-duration anchor is invented.

```python
from pmp_toolkit.workflow import fit_candidate_envelope


def envelope_for(long_run, short_run, long_case_id, short_case_id, eligibility_reference):
    return fit_candidate_envelope(
        dict(long_run.candidates)[long_case_id],
        dict(short_run.candidates)[short_case_id],
        case_reference=f"{long_case_id}; {short_case_id}",
        eligibility_reference=eligibility_reference,
    )
```

Use all required native durations for an envelope, rather than assuming that
the two short durations in the earlier example suffice. The existing
[envelope contract](DURATION_ENVELOPE.md) specifies the supported anchor
combinations, the explicit no-GSDM reason when appropriate, and the special
12-hour policy. The default omits 12 hours. The fit is still preliminary.

## 4. Historical and climate-adjusted depth selection

For a historical storm, select a depth stage explicitly from a computed and
applicable case. For a climate-adjusted storm, retain the historical assessment
and calculate a separate scenario. This example uses a user-supplied warming
assumption and the installed ARR rate resource. It is explicitly development-only
because a fresh calculation is unreviewed. Supply the correct historical
baseline, warming reference and offset evidence; the illustrative equal
periods below make the offset zero. For other periods follow
[CLIMATE_SEASONAL.md](CLIMATE_SEASONAL.md).

```python
from pmp_toolkit.rainfall.climate import (
    DepthStage,
    Evidence,
    Period,
    RateChoice,
    Warming,
    calculate_assessment_scenario,
)
from pmp_toolkit.rainfall.scenario_data import RATE_ID, load_rates


def climate_example(long_run, case_id):
    baseline = Period(1961, 1990)
    return calculate_assessment_scenario(
        long_run.result,
        case_id,
        DepthStage.ADJUSTED,
        baseline,
        Evidence("Illustrative historical baseline", "example only"),
        Warming(
            "example-2C",
            2,
            baseline,
            0,
            Evidence("Illustrative warming input", "example only"),
        ),
        load_rates(registries.resolve(RATE_ID)),
        RateChoice.CENTRAL,
        durations_s=(86400,),
        development_only=True,
    )
```

Select a complete case ID from the actual long-duration result. The scenario
returns typed depth records; the selected 24-hour record's `depth_mm` is
already adjusted. Do not apply its multiplier again. Unsupported climate
durations, missing baseline evidence and unresolved case status are not silently
accepted. A reviewed design needs genuine review records, not removal of the
development-only flag to bypass validation.

## 5. Catchment with subcatchments: GTSMR spatial rainfall, temporal rainfall and models

For an exact native GDA94 source partition, read the parent and children from
your own polygon files. This example uses GTSMR. The caller selects the event
depth, its historical/scenario reference, applicable case, temporal pattern ID,
pattern season, timestep, and an explicit normalization reference. Use the
source-backed [temporal catalogue](TEMPORAL.md) to choose the pattern at the
correct duration, zone, season and standard area. Select the temporal catalogue
season independently from the depth-case label. The public.3 coastal catalogue
groups its 24-hour patterns under summer. Pass `SeasonKind.SUMMER` explicitly
when using that source group with an annual coastal 24-hour depth case. Common
boundary vertices and exact partition coverage are required.

```python
from pyproj import CRS

from pmp_toolkit.core.models import Applicability, VectorCatchment
from pmp_toolkit.gis.catchments import resolve_catchment
from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, distribute_from_registry
from pmp_toolkit.rainfall.model_exports import (
    ParentGrossTarget,
    design_storm_from_spatial_depths,
    render_rorb_stm,
    render_tuflow_csv,
)
from pmp_toolkit.rainfall.temporal import load_pattern
from pmp_toolkit.spatial_reporting import write_gtsmr_geopackage


def native_wkt(receipt):
    if receipt.source_geometry is None or receipt.source_crs_wkt is None:
        raise ValueError("A real source polygon is required")
    if CRS.from_wkt(receipt.source_crs_wkt) != CRS.from_epsg(4283):
        raise ValueError("This example requires native GDA94 geometry; do not relabel")
    return receipt.source_geometry.wkt


def partition_storm(
    long_run,
    case_id,
    selected,
    depth_kind,
    pattern_id,
    pattern_season,
    eligibility_reference,
    normalization_reference,
    *,
    timestep_seconds=900,
):
    case = next(case for case in long_run.result.cases if case.case_id == case_id)
    if (
        case.method is not Method.GTSMR
        or case.applicability is not Applicability.APPLICABLE
        or case.calculation is not CalculationStatus.COMPUTED
        or case.zone_id is None
    ):
        raise ValueError("Select a complete applicable GTSMR case")
    if selected.duration_s not in {depth.duration_s for depth in case.depths}:
        raise ValueError("Select a duration present in the assessment")
    if not eligibility_reference.strip():
        raise ValueError("Explicit eligibility reference required")
    parent = resolve_catchment(long_run.result.request.catchment)
    if parent.geometry_sha256 != long_run.catchment.geometry_sha256:
        raise ValueError("Parent geometry has changed since the assessment")
    children = tuple(
        (
            identifier,
            resolve_catchment(
                VectorCatchment(
                    "subcatchments.gpkg",
                    "subcatchments",
                    "subarea_id",
                    (identifier,),
                )
            ),
        )
        for identifier in ("north", "south")
    )
    distribution = distribute_from_registry(
        registries,
        selected,
        catchment_wkt=native_wkt(parent),
        subareas=tuple((identifier, native_wkt(child)) for identifier, child in children),
        crs="EPSG:4283",
        normalization_reference=normalization_reference,
    )
    resource_id = f"gtsmr.temporal.{case.zone_id}"
    pattern = load_pattern(
        registries.resolve(resource_id),
        resource_id,
        duration_seconds=selected.duration_s,
        catchment_area_km2=parent.area_km2,
        pattern_id=pattern_id,
        season=pattern_season,
    )
    # Independently selected parent: not the sum of distributed subarea rainfall.
    target = ParentGrossTarget(
        "event-1",
        depth_kind,
        selected.depth_reference,
        selected.duration_s,
        parent.area_km2,
        selected.gross_depth_mm,
    )
    storm = design_storm_from_spatial_depths(
        parent=target,
        subareas=distribution.gross_subareas,
        selection=pattern,
        timestep_seconds=timestep_seconds,
    )
    return distribution, storm


def publish_gross_storm(distribution, storm, event_reference, model_order, columns):
    write_gtsmr_geopackage(
        distribution,
        Path("rainfall.gpkg"),
        event_reference=event_reference,
    )
    render_rorb_stm(storm, model_order, 200, title="PMP gross rainfall").write_stm(Path("event.stm"))
    render_tuflow_csv(storm, columns).write_csv(Path("rainfall.csv"))
```

Call `partition_storm` once for each selected historical or scenario depth.
For a historical event construct `SelectedGrossDepth(86400, historical_mm,
historical_reference)` and pass `"historical"`; for a scenario use
`SelectedGrossDepth(86400, scenario.depth_mm, depth_reference,
scenario_reference)` and pass `"scenario"`, where `scenario` is the selected
scenario depth record. Retain the corresponding depth/case/eligibility
evidence and the rationale for the selected temporal pattern season. The spatial
output keeps raw TAF depths and any explicitly normalized depths separate.
Use actual independently verified model order and BC mappings, e.g.
`("north", "south")` and `(("north", "Rain_N"), ("south", "Rain_S"))`.
Export uses the existing PyRORB codecs and validates numerical parent closure,
not physical CATG/BC association. No losses, ARF, runoff or resampling occur.

For a single polygon with no subdivision, use its parent polygon as the
only subarea with a unique identifier; the same closure checks apply.
Independent temporal generation without spatial rainfall remains available
through `generate_storm(StormRequest(...), registries)` or the existing
`storm` CLI. The Python example deliberately keeps these stages separate.

For plotting and further processing, `storm.time_edges_seconds`,
`storm.subareas[i].depths_mm` and `storm.interval_volumes_m3` contain
the original numeric clock, gross increments and interval volumes.

## 6. Short-duration spatial rainfall (GSDM)

GSDM uses the existing published ellipse template and Table 2, not a
GTSMR TAF distribution. Select a complete GSDM calculation and an explicit
storm placement. Optional adoption normalization and scenario scaling must
be supplied as engineering decisions. Use the method's spatial calculation
area, not a reprojected display area, for spatial volume and temporal exports.

```python
from pmp_toolkit.methods.gsdm.dda import RESOURCE_ID, load_dda
from pmp_toolkit.methods.gsdm.spatial import (
    Placement,
    SpatialScaling,
    aggregate_subareas,
    calculate_spatial,
)
from pmp_toolkit.methods.gsdm.spatial_resources import TEMPLATE_RESOURCE_ID, load_spatial_resources
from pmp_toolkit.gsdm_reporting import write_gsdm_geopackage


def gsdm_spatial_example(run, case_id, duration_seconds, placement, scaling):
    candidate = dict(run.candidates)[case_id]
    if candidate.calculation is not CalculationStatus.COMPUTED:
        raise ValueError("Select a complete GSDM candidate")
    parent = resolve_catchment(candidate.request.catchment)
    if parent.geometry_sha256 != candidate.catchment.geometry_sha256:
        raise ValueError("Parent geometry has changed since the assessment")
    estimate = next(d for d in candidate.gsdm if d.depth.duration_s == duration_seconds)
    dda = load_dda(registries.resolve(RESOURCE_ID))
    resources = load_spatial_resources(registries.resolve(TEMPLATE_RESOURCE_ID))
    return calculate_spatial(
        parent,
        resources.template,
        placement,
        estimate,
        dda,
        resources.table2.select(duration_seconds),
        scaling=scaling,
    )
```

Supply a `Placement` with independently selected anchor, CRS, rotation and
evidence and a `SpatialScaling` with explicit selected historical adoption
and/or scenario multiplier when applicable; otherwise `SpatialScaling()`
retains the raw spatial candidate. The function returns the typed ring and
physical-area arrays. `aggregate_subareas` accepts explicitly resolved child
geometries; `write_gsdm_geopackage` writes the ring and parent GIS outputs.
For a checked model storm use `design_storm_from_spatial_depths` with the
GSDM subarea receipts and a parent target from the selected spatial assessment
in its calculation frame, plus an explicitly chosen GSDM temporal pattern.
See [GSDM_SPATIAL.md](GSDM_SPATIAL.md), [MODEL_EXPORTS.md](MODEL_EXPORTS.md)
and [REPORTING.md](REPORTING.md) for the complete existing contracts.

## Boundaries

The direct polygon path does not implement automatic terrain classification,
DEM extraction, unresolved 3–6 hour geographic boundaries, automatic
GSAM calculation or engineering adoption. Preserve blocked cases and make any subsequent
engineering decisions explicitly. Existing request-based and standalone
stages remain supported; advanced spatial/scenario/model workflows are
Python compositions of those stages rather than a second monolithic CLI.

## GSAM ordinary preliminary extension (#19)

The [accepted ordinary GSAM workflow](GSAM_QUALIFICATION.md) is integrated
in main and remains separate from the bounded GSDM/GTSMR public.3 workflow.
Use a verified GSAM-capable wheel and the two reviewed prepared profiles
of a single pack version, with authorised access and an accepted pairing.
See [GSAM data availability](DATAPACK.md#gsam-supplement).
Do not replace the existing public.3 index pins or infer resource
compatibility from software version numbers.

For a preliminary replay use the common assessment request with method
`gsam`, annual season, explicit source durations, and the `calculate`
options in [the GSAM qualification record](GSAM_QUALIFICATION.md).
The CLI `calculate` route uses the same pinned project configuration,
explicit area and eligibility evidence, and optionally `--report-docx`.
For assessed cases, use Python `assess_with_rules` with independently
qualified spatial rules covering the exact region, zone, area and duration
and explicit GSAM case options. A reference string alone cannot establish
geographic eligibility. National `assess` and `assess-polygon` continue
to report GSAM eligibility and blocked cases without calculating GSAM.
Use `--gsam-interpolation log-area` only when the reviewed source
interpretation permits interpolation between adjacent available nodes;
the default is exact. Calculation remains preliminary, not adopted PMP.
The public.3 national rules do not qualify automatic ordinary GSAM
or WA Inland transition calculation. For the explicit WA route, see
[WA transition assessment](WA_TRANSITION.md): retain supported Coastal
GTSMR and blocked Inland GSAM with separate pinned contexts, rather than
inferring WA eligibility from ordinary rules. See the qualification record
for the conditional envelope and design pattern routes.
