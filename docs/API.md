# Python API

Use `pmp_toolkit.AssessmentSession` to assess polygons against locally
installed, pinned reference data. Start with the
[verified wheel](RELEASE.md#current-standard-release) and the
[Datapack project configuration](DATAPACK.md#use-datapack-v140).
Install the `gis` extra for the examples on this page and `reports` for Word
output. Use the version of this guide that accompanies your installed build.

## Installed capability examples

Read the wheel's curated capability entries with
`importlib.resources.files("pmp_toolkit").joinpath("capabilities.json")`.
The examples use synthetic inputs to check manual GSDM, preliminary GTSMR
and GSAM, polygon rule screening, temporal rainfall increments, and gross
rainfall export to RORB and TUFLOW. Each entry records its requirements and
qualification evidence. Use `gis` for the polygon example and `models` for
the exporters. Follow the practical workflow for verified project data and
engineering evidence.

## Assess one polygon

Save the example as a Python script and run it in the extracted Datapack
directory with the active Toolkit environment. Replace `catchment.geojson`
with your single-feature polygon file. For a multi-feature GeoPackage, pass
`layer="catchments", id_field="catchment_id", feature_ids=("A",)`, using
the actual layer, ID field and feature ID.

This example requests annual GSDM at one hour and checks eligibility. Choose
the method, season and durations for your assessment. With the default
selections, the national workflow considers every method and the annual and
winter season axes, using the installed rules for each duration selection.

```python
from pathlib import Path

from pmp_toolkit import AssessmentSession
from pmp_toolkit.core.models import Method, Season, SeasonKind
from pmp_toolkit.reporting import write_assessment

with AssessmentSession.open("project.json") as session:
    run = session.assess_polygon(
        Path("catchment.geojson"),
        methods=(Method.GSDM,),
        seasons=(Season(SeasonKind.ANNUAL),),
        durations_s=(3600,),
    )

print(f"Resolved area (km²): {run.catchment.area_km2}")
for case in run.cases:
    print(case.case_id, case.applicability, case.availability, case.calculation, case.review)
    for diagnostic in case.diagnostics:
        print(diagnostic.code, diagnostic.message)
    for depth in case.depths:
        print(depth.duration_s, depth.adjusted_mm, depth.preliminary_rounded_mm, depth.adopted_mm)

write_assessment(
    run,
    result_json=Path("assessment-result.json"),
    run_json=Path("assessment-run.json"),
)
```

Provide `area_evidence` with a reference to the reviewed area determination
to request native calculation. For GSDM, provide the reviewed
`mean_elevation_m` or `eaf` and any required `smooth_fraction` and
`rough_fraction`. Every supplied factor needs an `input_evidence` reference.
The [practical guide](PRACTICAL_WORKFLOW.md) shows a complete calculation with
a constructed control. For GTSMR use `Method.GTSMR` and eligible durations and
seasons. Ordinary GSAM requires a separately qualified route.
See [GSAM qualification](GSAM_QUALIFICATION.md).

Configuration paths within `project.json` resolve relative to that file.
Relative polygon paths in `assess_polygon` resolve against its `base`
argument, which defaults to the working directory. Multiple selected features
form one combined catchment under the [GIS contract](GIS_CONTRACT.md).
Use a batch for independent features.

## Read and save the output

| Object or field | Contents |
| --- | --- |
| `run.cases` | Typed cases from `run.result.cases`, including blocked and inapplicable cases. Inspect applicability, data availability, calculation, review and diagnostics together. |
| `case.depths` | One record per computed duration. Raw components, adjusted unrounded depth, preliminary rounded depth, candidate depth and adopted depth have separate fields. Unavailable optional depths are `None`. An eligibility-only case has an empty depth tuple. |
| `run.catchment` | Resolved area, area method and available geometry and source identities. |
| `run.decisions` and `run.candidates` | Per-duration rule decisions and pairs of case ID and numerical candidate trace. Use the case ID to match a trace to its case. |
| `run.result` | Assessment request, cases, Toolkit version and diagnostics. Cases retain their resource references. |

Calculation and engineering adoption have separate status fields. Keep the
source geometry, evidence references, pack pins and software build identity
with the assessment. Use the canonical `result_json` with
`pmp_toolkit.core.codec.result_from_json` or for supported scenario replay.
The `run_json` file adds the catchment, decisions and candidate traces. Add
`report_docx=Path("assessment.docx")` to the same `write_assessment` call for
an editable worksheet. Use distinct new paths for all requested files.
See [reporting](REPORTING.md) for expanded worksheets and templates.

## Assess independent polygons

Use a CSV containing a `feature_id` column with the text IDs to assess.
This example expects `features.csv` and a GeoPackage with a `catchments`
layer and a `catchment_id` field. For native calculation, supply the shared
`area_evidence` and provide reviewed factor fields per row as applicable.
See the [CSV contract](CLI.md#independent-polygons-from-a-csv).

```python
from pmp_toolkit import AssessmentSession

with AssessmentSession.open("project.json") as session:
    batch = session.assess_batch(
        "catchments.gpkg",
        parameters="features.csv",
        layer="catchments",
        id_field="catchment_id",
    )

for row in batch.rows:
    print(row.feature_id, row.exit_code, row.error)
    if row.run is not None:
        for case in row.run.cases:
            print(case.case_id, case.applicability, case.calculation)

batch.write_summary("batch-summary.csv")
```

Rows follow CSV order. A row with an assessment trace can include blocked
cases. In eligibility-only mode, a row exit code of 0 means at least one
case is applicable. If calculation was requested, all applicable cases
must also be computed for exit code 0. A row with an input or data error
can carry an error record instead. Check `batch.exit_code` for the aggregate
status and `batch.record()` for the complete JSON-compatible batch record. Errors opening the project or input
layer, invalid batch structure and a source change during processing can
raise before a batch is returned.

## Replay manual GSDM chart depths

Use `pmp_toolkit.methods.gsdm.engine.calculate_manual` to calculate a
preliminary GSDM depth from evidenced duration-depth-area (DDA) chart readings.
Supply the catchment area in km², the requested and applicable maximum
durations in whole seconds, and the dimensionless moisture and elevation
adjustment factors. Through one hour, use the combined terrain component.
Above one hour, supply smooth and rough area fractions and depths in mm for
each component with a positive fraction. The result retains the weighted
chart depth, factor-adjusted depth and preliminary depth rounded to the
nearest 10 mm.

The base wheel ships a [machine-readable capability manifest](../src/pmp_toolkit/capabilities.json)
for Ryan Tools discovery. Read it with
`importlib.resources.files("pmp_toolkit").joinpath("capabilities.json")`.
Its runnable example uses invented input values and needs no Datapack or
optional dependencies. For a real catchment, establish method applicability
and retain references for the area, duration limit, factors and chart
readings. Engineering adoption is a separate step.

## Units and further workflows

| Field | Unit |
| --- | --- |
| `duration_s`, `durations_s` and storm clock edges | Whole seconds |
| `area_km2` | Square kilometres |
| `depth_mm` and other depth fields ending in `_mm` | Millimetres |
| `mean_elevation_m` | Metres |
| `eaf`, `smooth_fraction`, `rough_fraction` | Dimensionless. Express terrain proportions as fractions from 0 to 1. |

Polygon coordinates retain their declared CRS. Use
[declared quantities](COMMON_CONTRACTS.md#declared-engineering-units) and the
documented model factories when importing data supplied in other units.

Use the [practical workflow](PRACTICAL_WORKFLOW.md) for candidate envelopes,
climate scenarios and storm construction. The [temporal guide](TEMPORAL.md),
[GSDM spatial guide](GSDM_SPATIAL.md) and [GTSMR spatial guide](GTSMR_SPATIAL.md)
cover pattern selection, spatial arrays and their diagnostics. See
[model exports](MODEL_EXPORTS.md) for gross rainfall with explicit clocks,
subarea IDs and areas.
