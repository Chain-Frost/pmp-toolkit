# Practical polygon assessment

This workflow composes the existing source-qualified methods, spatial/temporal
engines and exporters. It produces preliminary assessment evidence, not an
automatically adopted PMP. Keep the returned rule decisions, candidates and
source references with the engineering assessment. The examples are executable
after substituting your own input paths, feature IDs and reviewed engineering
choices. Numbers in the examples are illustrative input values, not regional
recommendations.

## 1. Select data once

Install the [verified Toolkit wheel](RELEASE.md#current-standard-release) with `gis,reports`
(and `models` for exports). Follow the [v1.4.0 data setup](DATAPACK.md#use-datapack-v140)
and run these examples from the extraction directory unless the example
specifies another working directory.
The supplied `project.json` selects the same `complete` profile for GSDM,
GTSMR and ordinary GSAM. Keep all paths relative to this folder.
No source checkout or original reference files are needed.

The same configuration is used for every CLI command and Python call
within its selected pack version. Its relative paths are resolved relative
to the configuration file, and the selected profile hashes are checked.

For the published dev4 wheel on Linux Python 3.12, use the tested pyproj 3.7.2
wheel (PROJ 9.5.1) in the project environment. With pyproj 3.8.0
(PROJ 9.8.1) the coastal rule failed containment validation before the
GSDM control ran. See [issue #86](https://github.com/Chain-Frost/pmp-toolkit/issues/86).
Toolkit 0.1.1 and source builds with the fix retain projected regions that already pass the
containment check. The workaround below applies only to the affected wheel.

```sh
python -m pip install --only-binary=:all: "pyproj==3.7.2"
python -m pip check
```

### Run a constructed GSDM polygon control

The following invented interior WA polygon is the one used by the dev3
automated release acceptance; it is not a real catchment. Save the Python
block as `make-control.py` in the project directory and run
`python make-control.py` to generate `control.geojson`. The explicit
GDA94 geometry and subdivision match the release control; no CRS relabelling
or terrain inference is performed.

```python
import json
from pathlib import Path

west, south, east, north = 120.1017, -26.2023, 120.2983, -26.0017
corners = [(west, south), (east, south), (east, north), (west, north), (west, south)]
ring = [
    (x1 + (x2 - x1) * i / 50, y1 + (y2 - y1) * i / 50)
    for (x1, y1), (x2, y2) in zip(corners, corners[1:], strict=False)
    for i in range(50)
] + [corners[0]]
polygon = {
    "type": "FeatureCollection",
    "crs": {"type": "name", "properties": {"name": "EPSG:4283"}},
    "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}],
}
with Path("control.geojson").open("x", encoding="utf-8") as stream:
    json.dump(polygon, stream)
```

From the installed environment:

```powershell
pmp-toolkit assess-polygon control.geojson --config project.json --method gsdm --season annual --duration-s 3600 --area-evidence "Invented release regression polygon" --eaf 1 --input-evidence "Invented unit EAF" --result-json control-result.json --report-docx control.docx
if ($LASTEXITCODE -ne 0) { throw "Control assessment failed" }
```

The [release closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439842748) records 251.020406877 mm adjusted and 250 mm
preliminary for this polygon and invented unit EAF, with no adopted depth.
`control-result.json` is the canonical result; `control.docx` is editable.
The stdout trace retains rule decisions, input references and candidates.
The added report command uses the existing reporting interface, not a
separately qualified site result.

Remove the EAF and its evidence to check the blocked path (do not request
the existing output files again):

```powershell
pmp-toolkit assess-polygon control.geojson --config project.json --method gsdm --season annual --duration-s 3600 --area-evidence "Invented release regression polygon"
if ($LASTEXITCODE -ne 8) { throw "Expected incomplete assessment" }
```

The applicable case remains visible as blocked with no depths. Exit 8 is
not an invitation to supply invented terrain for a real site. Use the actual
reviewed elevation/EAF and terrain fractions for real assessments.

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
pmp-toolkit assess-polygon catchments.gpkg --config project.json --layer catchments --id-field catchment_id --feature-id A --method gsdm --season annual --duration-s 3600 --duration-s 7200 --area-evidence "Project GIS revision 1" --mean-elevation-m 1200 --smooth-fraction 0.6 --rough-fraction 0.4 --input-evidence "Project terrain assessment revision 1" --report-docx assessment.docx --result-json assessment.json --run-json assessment-run.json
```

Use either `--mean-elevation-m` or `--eaf`; provide both terrain fractions
when required. Missing inputs or unresolved applicable cases remain visible
in the result. Select only supported durations. Repeated method, season and
duration options form the existing assessment selection; omit them to discover
the available rule axes. The report and JSON outputs are optional and refuse
to overwrite existing files. They are not a single atomic publication.
Use `--run-json` with `assess` or `assess-polygon` to archive the complete
standard output record. It includes the resolved catchment, decisions and
candidate traces, including factor options and eligibility references for
calculated cases. Keep the original input geometry with the record. Use a
separate `--result-json` file as input to `scenario`. Both files use the
existing versioned formats and require distinct new paths.

Equivalent Python on builds containing PMP-R7 and PMP-R8, retaining the typed records and numerical values:

```python
from pathlib import Path

from pmp_toolkit.core.models import Method, Season, SeasonKind
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.reporting import write_assessment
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

record = write_assessment(
    run,
    report_docx=Path("assessment.docx"),
    result_json=Path("assessment.json"),
    run_json=Path("assessment-run.json"),
)
# run.decisions and run.candidates retain numeric evidence.
```

## 3. Multiple independent catchments and duration envelopes

### Try two adjoining polygons

[catchments.geojson](../examples/catchments.geojson) contains two invented
GDA94 tributaries with a shared boundary and text IDs. The matching
[catchments.csv](../examples/catchments.csv) deliberately reverses the
feature order. Its elevation adjustment factors and terrain fractions
are synthetic test inputs. Keep them out of project assessments.

From the repository root, replace `project.json` below with the path to the
[extracted Datapack configuration](DATAPACK.md#use-datapack-v140). Use new output paths.

```powershell
pmp-toolkit assess-polygon examples/catchments.geojson --config project.json --id-field site_id --features-csv examples/catchments.csv --method gsdm --season annual --duration-s 3600 --duration-s 7200 --area-evidence "Invented tributaries" --summary-csv summary.csv > assessments.json
```

Check the decisions for `002` first, then `001`. Compare areas and durations
with the JSON. If a grid lacks coverage or no valid grid centre falls
inside a small polygon, retain the refusal. The example tests GIS selection
and reporting and supplies no adopted depths. To try a GeoPackage, export
the layer in QGIS as `catchments` with the original CRS and text IDs, change
the input path to the new GeoPackage and add `--layer catchments`.

### Apply the workflow to a project layer

For separate assessments of A and B in the same layer, save the following
example as `terrain.csv`. Replace the invented values and evidence references
with reviewed inputs. Keep feature IDs as text when editing in a spreadsheet.

```csv
feature_id,mean_elevation_m,smooth_fraction,rough_fraction,input_evidence
A,1200,0.6,0.4,Project terrain assessment revision 1 A
B,350,0.9,0.1,Project terrain assessment revision 1 B
```

```powershell
pmp-toolkit assess-polygon catchments.gpkg --config project.json --layer catchments --id-field catchment_id --features-csv terrain.csv --method gsdm --season annual --duration-s 3600 --duration-s 7200 --area-evidence "Project GIS revision 1" --summary-csv project-summary.csv > assessments.json
```

Inspect `rows` in `assessments.json` in CSV order. An exit of 8 retains
successful assessments alongside blocked or invalid rows. Check each
`exit_code` and the decisions in each returned `run`. A catchment inside
another remains independent. Repeating `--feature-id` in a single call
instead combines the selected features. See the [CSV input and output
contract](CLI.md#independent-polygons-from-a-csv).

### Reuse a Python assessment session

On builds containing PMP-R7, use the same CSV and version-1 JSON configuration
as the CLI. The session opens pinned registries once. Each batch indexes one
vector layer and checks its source files again before returning results.
A changed source invalidates the batch. A missing feature or invalid terrain
value affects just its own row. Duplicate identifiers invalidate the table.

```python
from pathlib import Path

from pmp_toolkit import AssessmentSession
from pmp_toolkit.core.models import Method, Season, SeasonKind
from pmp_toolkit.reporting import write_assessment

with AssessmentSession.open("project.json") as session:
    batch = session.assess_batch(
        "catchments.gpkg",
        parameters="terrain.csv",
        layer="catchments",
        id_field="catchment_id",
        methods=(Method.GSDM,),
        seasons=(Season(SeasonKind.ANNUAL),),
        durations_s=(3600, 7200),
        area_evidence="Project GIS revision 1",
    )
    batch.write_summary("python-summary.csv")
    for row in batch.rows:
        if row.run is None:
            print(row.feature_id, row.error)
            continue
        for case in row.run.cases:
            print(row.feature_id, case.case_id, case.calculation)
        if row.feature_id == "A":
            write_assessment(
                row.run,
                result_json=Path("a-result.json"),
                run_json=Path("a-run.json"),
                report_docx=Path("a-report.docx"),
            )
```

Use `session.assess_polygon(...)` for a single catchment. It takes the same
polygon inputs as `workflow.assess_polygon` with the registry and qualification
bound to the session. Matching durations, area evidence and base directory
reuse the prepared rules until context exit. Omit area evidence for eligibility
only. A new session reads updated project selections.

`run.write_json("result.json")` writes the canonical result for replay.
`run.write_docx("assessment.docx")` writes a report with shared evidence.
Use `run.write_docx("worksheet.docx", full_worksheet=True)` for expanded
evidence, or add `--full-worksheet` alongside `--report-docx`. For related
outputs, use one `write_assessment` call as above. It checks destinations,
stages every file and rolls back files it created if publication fails.
Existing files are never overwritten. A crash or power failure can interrupt
publication between files. Use distinct paths for each run.

For long-duration tropical calculations use the native GTSMR route; GSDM
terrain inputs are not required for this method. The rule mapping determines
the candidate zone, not the user's desired zone. For an independently
reviewed annual GTSMR polygon, the direct CLI is:

```powershell
pmp-toolkit assess-polygon catchments.gpkg --config project.json --layer catchments --id-field catchment_id --feature-id A --method gtsmr --season annual --duration-s 86400 --area-evidence "Project GIS revision 1" --result-json gtsmr-result.json --report-docx gtsmr.docx
```

Replace the example input paths, feature selection and evidence with your
actual project records. Inspect the eligibility, calculation status and
diagnostics; do not assume an arbitrary polygon is eligible. Exit 8 can
retain a supported alternative alongside blocked cases. For the typed
multi-duration API:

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
season independently from the depth-case label. The coastal catalogue
groups its 24-hour patterns under summer. Pass `SeasonKind.SUMMER` explicitly
when using that source group with an annual coastal 24-hour depth case. Common
boundary vertices and exact partition coverage are required.

```python
from pyproj import CRS

from pmp_toolkit.core.models import Applicability, CalculationStatus, VectorCatchment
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
    candidate = dict(long_run.candidates)[case_id].gtsmr
    if candidate is None or len(candidate.grid_means) != 3:
        raise ValueError("Select a native GTSMR assessment with EPW, DAF and TAF receipts")
    _, _, parent_taf = candidate.grid_means
    distribution = distribute_from_registry(
        registries,
        selected,
        expected_catchment_taf=parent_taf,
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

The [accepted ordinary GSAM workflow](GSAM_QUALIFICATION.md) is available
with the GSAM and vector resources in the [complete profile](DATAPACK.md#use-datapack-v140).
Reuse the configuration from step 1. Verify eligibility for each case.

### Ordinary GSAM candidate: source-area arithmetic control

This area-only installation example uses the published inland Victoria
Test B worksheet area (436 km²) and ordinary annual 24 h source duration
from the October 2006 BoM GSAM guide (Table 1.1 and Test B; see the
[reviewed interpretation](GSAM_QUALIFICATION.md)). The EPW and modified
TAF values below are deliberately constructed unit-adjustment inputs, not
the Test B site factors or a reproduced native depth. This is arithmetic
replay within the source example's reviewed area/duration domain, not
eligibility for any real catchment. The 590 mm receipt used different,
independently reviewed native inputs and is not the expected output here.

Save as `make-gsam-request.py` and run `python make-gsam-request.py`:

```python
from pathlib import Path

from pmp_toolkit.core.codec import request_to_json
from pmp_toolkit.core.models import (
    AssessmentRequest,
    ManualCatchment,
    ManualOverride,
    Method,
    ParameterValue,
    Season,
    SeasonKind,
)

request = AssessmentRequest(
    ManualCatchment(436),
    methods=(Method.GSAM,),
    seasons=(Season(SeasonKind.ANNUAL),),
    durations_s=(86400,),
    overrides=tuple(
        ManualOverride(ParameterValue(name, value, unit, "Constructed unit-factor control"), "Example only")
        for name, value, unit in (
            ("summer_epw_mm", 80.80, "mm"),
            ("autumn_epw_mm", 71.00, "mm"),
            ("taf", 1.0, "dimensionless"),
        )
    ),
)
with Path("gsam-control.json").open("x", encoding="utf-8") as stream:
    stream.write(request_to_json(request))
```

Explicitly choose the reviewed log-area interpolation interpretation
(the default is exact; no extrapolation).

```powershell
$eligibility = "BoM Oct 2006 GSAM guide Table 1.1 and Test B inland Victoria 436 km2 annual 24 h; area-only arithmetic control, not site eligibility"
pmp-toolkit calculate gsam-control.json --config project.json --route manual --zone inland --area-evidence "Published Test B worksheet area; example only" --gsam-eligibility-reference $eligibility --gsam-interpolation log-area --report-docx gsam-control.docx
if ($LASTEXITCODE -ne 0) { throw "GSAM candidate failed" }
```

Expect a computed preliminary candidate receipt with seasonal depths,
raw/adjusted and rounded values, applicability not assessed, review
required and no adopted depth. A report is not engineering adoption.
To check the required evidence refusal:

```powershell
pmp-toolkit calculate gsam-control.json --config project.json --route manual --zone inland --area-evidence "Published Test B worksheet area; example only" --gsam-interpolation log-area
if ($LASTEXITCODE -ne 2) { throw "Expected missing eligibility refusal" }
```

The latter command produces an input diagnostic and no successful result.
For typed numerical values from the same candidate, save as
`gsam-values.py` and run `python gsam-values.py`:

```python
from pathlib import Path

from pmp_toolkit.core.codec import request_from_json
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.methods.gsam import AreaInterpolation
from pmp_toolkit.workflow import CandidateOptions, FactorRoute, calculate_candidate

request = request_from_json(Path("gsam-control.json").read_text(encoding="utf-8"))
registries = read_project_config(Path("project.json")).open_registries()
run = calculate_candidate(
    request,
    registries,
    CandidateOptions(
        FactorRoute.MANUAL,
        "Published Test B worksheet area; example only",
        zone="inland",
        gsam_eligibility_reference=(
            "BoM Oct 2006 GSAM guide Table 1.1 and Test B inland Victoria 436 km2 annual 24 h; "
            "area-only arithmetic control, not site eligibility"
        ),
        gsam_interpolation=AreaInterpolation.LOG_AREA,
    ),
)
for depth in run.depths:
    print(depth.duration_s, depth.adjusted_mm, depth.preliminary_rounded_mm, depth.adopted_mm)
print(run.applicability, run.calculation, run.review, run.diagnostics)
```

### Native ordinary GSAM for a real reviewed polygon

For an actual ordinary inland annual 24 h case, replace the area-only input
with `VectorCatchment("catchment.gpkg", layer="catchment")` (import
`VectorCatchment` from the common models) and remove all manual overrides.
Save as `gsam-native.json`. The polygon must be independently qualified
against the source region, zone, area and duration provisions, with a real
reviewed evidence record; the example below requests those references rather
than assigning eligibility to an unknown site. Choose the appropriate zone
and interpolation policy only after that review.

```powershell
$area = Read-Host "Reviewed polygon area evidence reference"
$eligibility = Read-Host "Independent ordinary inland 24 h eligibility and log-area policy reference"
pmp-toolkit calculate gsam-native.json --config project.json --route native --zone inland --area-evidence $area --gsam-eligibility-reference $eligibility --gsam-interpolation log-area --report-docx gsam-native.docx
```

Use only reviewed interpolation where warranted. For a different eligible
zone or duration, change the request and explicit options consistently.
Review exit status and all diagnostics; the engine does not verify a
reference string as proof of geographic eligibility.

For assessed cases, use Python `assess_with_rules` with independently
qualified spatial rules covering the exact region, zone, area and duration
and explicit GSAM case options. A reference string alone cannot establish
geographic eligibility. National `assess` and `assess-polygon` continue
to report GSAM eligibility and blocked cases without calculating GSAM.
Use `--gsam-interpolation log-area` only when the reviewed source
interpretation permits interpolation between adjacent available nodes;
the default is exact. Calculation remains preliminary, not adopted PMP.
The national rules do not qualify automatic ordinary GSAM
or WA Inland transition calculation. For the explicit WA route, see
[WA transition assessment](WA_TRANSITION.md): retain supported Coastal
GTSMR and blocked Inland GSAM with separate pinned contexts, rather than
inferring WA eligibility from ordinary rules. See the qualification record
for the conditional envelope and design pattern routes.
