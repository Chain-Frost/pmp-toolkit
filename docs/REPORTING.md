# Assessment reporting (WP15)

The calculation API and reporting projections are independent of document
generation and plotting. No rainfall arithmetic, applicability decisions
or adoption is performed by the report layer.

For the original WP15 checks, see the [combined report and Word inspection
record](validation/report-consumers.md) and the [spatial output checks and
parent-association limits](validation/gsdm-report-consumers.md). For a new
template, follow the [corporate Word style requirements](PMP10.md#corporate-word-styles-103).

## Machine outputs and user-controlled plots

```python
from pathlib import Path

from pmp_toolkit.core.codec import result_from_json
from pmp_toolkit.reporting import assessment_report_data

result = result_from_json(Path("assessment.json").read_text(encoding="utf-8"))
report = assessment_report_data(result)
for name, contents in (
    ("manifest.json", report.manifest_json),
    ("depths.csv", report.depths_csv),
):
    with Path(name).open("w", encoding="utf-8", newline="") as output:
        output.write(contents)
```

The original typed result objects remain available; use them directly for
method-specific and spatial/temporal plots. The report also exposes
`report.depth_rows`, a tuple of typed numerical records containing case ID,
duration in seconds, depth in millimetres, raw component, stage, calculation
status and review status. No CSV, Word or PDF parsing is needed.

Example using an independently installed Matplotlib (not a required Toolkit
dependency), with an explicitly selected case and stage:

```python
import matplotlib.pyplot as plt

rows = [
    row
    for row in report.depth_rows
    if row.record_id == "selected-case"
    and row.stage == "preliminary_rounded"
    and row.duration_s is not None
    and row.depth_mm is not None
]
fig, ax = plt.subplots()
ax.plot([row.duration_s / 3600 for row in rows], [row.depth_mm for row in rows], marker="o")
ax.set(xlabel="Duration (h)", ylabel="Preliminary depth (mm)")
fig.savefig("depth-duration.svg")
```

The JSON manifest preserves the original versioned assessment result or
complete envelope projection. CSV is a long-form depth projection in seconds
and millimetres; an empty value is unrecorded, not zero. Requested missing
durations receive a no_estimate row. Case order is preserved, durations sorted.
Machine outputs preserve full round-trip float precision. `envelope_report_data`
supports candidate, adopted and climate-scenario envelopes, with historical
and scenario values kept separate.

## Optional default plots and temporal appendix

The optional `plots` extra installs Matplotlib. A default figure is available
for an explicitly selected case, stage and (for raw components) component.
It retains gaps where estimates are absent, and returns a normal Matplotlib
Figure so callers can change its axes, annotations and layout or export SVG.

```python
from io import BytesIO

from pmp_toolkit.plotting import depth_duration_figure
from pmp_toolkit.reporting import ReportFigure

fig = depth_duration_figure(report, record_id="selected-case", stage="preliminary_rounded")
fig.savefig("depth-duration.svg")
image = BytesIO()
fig.savefig(image, format="png")
figure = ReportFigure("Preliminary rainfall depth-duration", image.getvalue())
```

Users may instead create their own figures and pass PNG bytes through the same
ReportFigure interface. The plotting extra is separate from the reports extra.

A canonical RainfallSeries from the temporal calculation engine can be
projected separately with `temporal_report_data`. It preserves the exact
pattern selection/resource, gross depth, native and selected duration,
time edges, fractions, interval and cumulative depths, including dry and
shortened final intervals. Its independent manifest and interval CSV can be
saved alongside the assessment outputs. Event and depth references must be
explicit and are not a verification of the relationship to the parent
assessment, an adoption decision or a historical/scenario classification.
The original series remains available for custom plotting.

```python
from pmp_toolkit.reporting import temporal_report_data

appendix = temporal_report_data(series, event_reference="storm-1", depth_reference="candidate depth receipt")
Path("storm-1.json").write_text(appendix.manifest_json, encoding="utf-8")
with Path("storm-1.csv").open("w", encoding="utf-8", newline="") as output:
    output.write(appendix.intervals_csv)
```

## Editable Word report

Install the optional report extra (`pip install 'pmp-toolkit[reports]'`).
The Toolkit generates DOCX only. Any subsequent PDF export or corporate
template application takes place separately in Word; no office application,
PDF converter or HTML intermediate is required by the Toolkit.

```python
from pmp_toolkit.reporting import render_docx

word_path = Path("assessment.docx")
word_path.write_bytes(render_docx(report, temporal=(appendix,), figures=(figure,)))
```

The default report opens with the recorded catchment identity, then gives
each case's calculation, review, applicability and resource status where
available. Read the warnings and the duration and depth-stage table together.
Blocked cases retain their reasons and missing estimates. A missing adopted
depth remains explicit even when the calculation succeeded.

Each case points to its evidence by document-local references. The appendix
records each distinct catchment input, resolved geometry, native sample,
parameter, factor, dataset and pack once. A repeated resource ID with a
different pack pin, checksum, source or notice has a separate reference.
A dataset points to its pack. The rule qualification appears in a single
editable cell. Diagnostic codes and messages have separate cells.
These labels only link entries within this
document. Use the canonical receipts for comparisons across runs.

For a field-by-field audit, request the full worksheet. It keeps the results
first and expands the original nested records, including repeated entries,
indexed paths and empty collections. This choice leaves the JSON and CSV
unchanged. The same keyword is available on `write_assessment`.

```python
Path("assessment-full.docx").write_bytes(render_docx(report, full_worksheet=True))
```

The document uses Word's built-in Title, Heading 1, Heading 2, Body Text,
Normal, Strong and Table Grid styles without modifying their definitions.
Headings remain semantic and additional subdivisions can use Heading 3.
The two distinct paragraph styles **Caption Table** and **Caption Figure**
inherit the built-in Caption style. Table captions precede their tables;
figure captions follow their figures. Each caption style can be modified
independently or replaced with the same named style from a corporate template.
No direct font names, sizes, colours, bolding or paragraph spacing are applied
to report text. Paper defaults to A4 portrait (210 × 297 mm), with 25 mm left/right and
15 mm top/bottom margins. Tables proportionally fit within the 160 mm text
width, and figures are bounded by the same width. Table widths, repeated
headers and keep-with-next settings remain structural layout controls.

Word tables contain editable, full-precision values, explicit missing stages,
review and calculation states, parameter and resource provenance and recorded
adoption references. Document package timestamps are not guaranteed
byte-identical across runs; the canonical numerical record and CSV are deterministic.

Reports may contain original input paths, WKT, coordinates, identifiers,
diagnostics and restricted derived values. Keep them local unless explicitly
authorised. Notice paths are references, not permission. Import CSV text fields
as text, not spreadsheet formulas.

## Integrated preliminary workflow receipts

The merged WP14 workflow is available directly in Python. Use
`candidate_report_data(candidate_run)` for `calculate_candidate` results,
`envelope_run_report_data(envelope_run)` for `fit_candidate_envelope` results,
and `storm_report_data(storm_run, event_reference="storm-1")` for
`generate_storm` results. These preserve the actual workflow receipts,
including the same versioned JSON record as the CLI, raw and used factors,
geometry fingerprints, native grid aggregation and coverage, route and
eligibility evidence, calculation and review states, exact pack pins, and
historical/scenario gross depth identity. Native nonfinite NoData sentinels
use the existing workflow JSON string representation; all rainfall
numerics remain finite and full precision.

Preliminary runs are not promoted to applicable MethodCaseResult records.
Record IDs for plotting are `preliminary` for standalone candidates and
`gsdm_preliminary`, `gtsmr_preliminary`, and `historical` for the paired
envelope. The 12-hour estimate and candidate rounding remain separate.
Storm appendices retain the actual depth reference from the workflow;
a caller-supplied event reference does not independently qualify their
relationship to the parent assessment.

For the merged rule-based workflow, use
`rule_assessment_report_data(rule_run)` on an `assess_with_rules` result.
The canonical common result is retained in the manifest, alongside the
resolved catchment, caller-supplied qualification reference, exact duration
decisions and case-ID-bound candidate traces. The Word worksheet presents
the common case statuses and associated numerical/eligibility evidence;
an uncalculated duration is not a zero depth. This does not qualify the
supplied rules or create engineering adoption.

## Method-specific appendices

`ReportTable` and `ReportAppendix` let method adapters append labelled tables
of canonical numerical records with explicit column units and widths. Pass
`appendices=(appendix, ...)` to `render_docx`. Missing values remain distinct
from zero. This is a document projection, not a new spatial or climate
calculation API. Keep each method's full-precision JSON/CSV and geometry
identity alongside the document. Concrete WP11/WP12/WP13 adapters should
supply actual result values and review/normalisation/scenario evidence.

## GTSMR spatial calculations

```python
from pmp_toolkit.spatial_reporting import gtsmr_spatial_report_data

spatial = gtsmr_spatial_report_data(native_distribution, event_reference="storm-1")
Path("storm-1-spatial.json").write_text(spatial.manifest_json, encoding="utf-8")
Path("storm-1-spatial.csv").write_text(spatial.subareas_csv, encoding="utf-8")
word_path.write_bytes(render_docx(report, appendices=(spatial.appendix,)))
```

The adapter accepts the merged native TAF result or the pure arithmetic result.
It preserves selected historical/scenario depth identity, physical area, raw
ratios, raw and optional normalised depths and volumes, signed imbalance,
explicit normalisation evidence and available native grid/geometry provenance.
It does not apply another climate multiplier or assert adoption. Geometry
and grid receipts remain accessible on the original result; the report
manifest records their identities rather than serialising Shapely objects.
The native reference and full-precision numerical values must accompany GIS
output. Keep spatial/parent event association explicit.

```python
from pmp_toolkit.spatial_reporting import write_gtsmr_geopackage

write_gtsmr_geopackage(native_distribution, Path("storm-1.gpkg"), event_reference="storm-1")
# Or pass output_crs="EPSG:28355" for an independently selected projected CRS.
```

The GeoPackage contains the `gtsmr_subareas` layer. It defaults to the
input CRS, supports an explicit output CRS, preserves the canonical physical
area and rainfall attributes without recalculating them from output geometry,
and retains geometry/resource identity and historical/scenario references.
Unrequested normalisation is null, not zero. Keep the JSON report manifest
alongside the GeoPackage for complete source notices, native grid metadata
and the original distribution totals. Existing files are never overwritten.
The writer requires the optional GIS dependencies; no Matplotlib or Word
installation is needed.

`gtsmr_spatial_figure(native_distribution, event_reference="storm-1",
stage="raw" | "normalized", output_crs=...)` in `spatial_plotting` returns an
editable Matplotlib `Figure`. Choose the actual Python value `"raw"` or
`"normalized"`; there is no default stage. The map retains polygon holes,
uses canonical subarea depths and labels both event identity and output CRS.
The raw route is a diagnostic; missing normalization is refused for a
normalized plot. Report and GeoPackage records distinguish diagnostic raw
depths from the explicitly normalized candidate and preserve the actual
selected target volume, raw imbalance and normalization factor. Neither
path claims engineering adoption.

## GSDM rings and spatial grids

```python
from pmp_toolkit.gsdm_reporting import (
    gsdm_grid_report_data,
    gsdm_spatial_report_data,
    write_gsdm_geopackage,
    write_gsdm_geotiff,
)
from pmp_toolkit.gsdm_plotting import gsdm_grid_figure, gsdm_spatial_figure

spatial = gsdm_spatial_report_data(spatial_result, event_reference="storm-1", subareas=subareas)
grid = gsdm_grid_report_data(gridded_result, spatial_result, event_reference="storm-1")
word_path.write_bytes(render_docx(report, appendices=(spatial.appendix, grid.appendix)))
write_gsdm_geopackage(spatial_result, Path("storm-1.gpkg"), event_reference="storm-1", output_crs="EPSG:4283")
write_gsdm_geotiff(grid, Path("storm-1.tif"))
ring_figure = gsdm_spatial_figure(spatial_result, event_reference="storm-1")
grid_figure = gsdm_grid_figure(grid, field="full_cell_gross_depth_mm")
```

The spatial adapter retains original typed results, prescribed and physical
ring areas, source and spatial-area estimates, raw ring depths/volumes, explicit
normalization and climate scaling, adoption evidence and resource identities.
`rings_csv`, `subareas_csv` and `manifest_json` remain independent of DOCX.
Empty rings retain missing depth and null geometry instead of becoming zeros.
Subarea receipts have no duration field: report checks establish their recorded
IDs, factors, areas and volumes, not an independently verified event association.

The grid adapter retains all seven original float64 arrays. `cells_csv` and
`manifest_json` preserve their full precision, with missing depths represented
as empty CSV values and JSON nulls. Its DOCX appendix is a compact grid summary.
The grid must pass the [cell and parent checks](GSDM_SPATIAL.md#conservative-grid-arrays).
Before writing, the exporter compares the complete grid manifest against the
current arrays, metadata and event reference. A stale manifest prevents
publication. The caller remains responsible for the association between
the grid, the spatial parent and the physical event.

GeoTIFF uses lossless float64 encoding of full-cell area, covered-cell area,
raw volume, gross volume, raw covered-cell depth, gross covered-cell depth and
full-cell-equivalent gross depth. Original row order, north-up affine transform
and CRS are unchanged. NaN marks absent depths; meaningful outside-catchment
area and zero-volume values remain present. There is no raster reprojection,
resampling or downcast. GeoPackage contains `gsdm_rings`, `gsdm_contours` and
`gsdm_catchment`; output CRS changes coordinates without recalculating physical
areas or rainfall. Both writers refuse overwrite. Maps return editable
Matplotlib Figures, preserve holes and explicitly label stage and output CRS.

## Climate and seasonal results

The climate consumer accepts the canonical `ScenarioDepth` or
`AssessmentScenario` from the merged climate and scenario workflows. It
retains all historical cases and stages, including blocked and partial cases,
and records unselected scenario durations as `not_projected`. It does not
substitute a historical value for a missing scenario value.

```python
from pmp_toolkit.climate_reporting import (
    monthly_report_data,
    scenario_report_data,
    scenario_temporal_report_data,
)

climate = scenario_report_data(assessment_scenario, event_reference="storm-1")
monthly = monthly_report_data(monthly_result, event_reference="july")
scenario_time = scenario_temporal_report_data(scaled_series, event_reference="storm-1")
word_path.write_bytes(
    render_docx(
        climate.report,
        appendices=(climate.appendix, monthly.appendix, scenario_time.appendix),
    )
)
```

Each adapter retains the original typed object as `result` and has independent
JSON and CSV exports. `climate.report.depth_rows` provides every historical
stage and the actual scenario depths for caller plots; `climate.depths_csv`
is the selected historical/scenario comparison. The document retains the
selected historical stage, rate row and uncertainty choice, temperature
choice, baseline period and offset evidence, multiplier, source references,
explicit interpolation evidence and recorded envelope crossings. Rainfall
rate and temperature selections remain separate uncertainties. Source review
does not establish engineering adoption.

`monthly_report_data` retains the annual source stage and unrounded monthly
candidate. `scenario_temporal_report_data` preserves both historical and
scenario interval clocks, fractions, cumulative depths, dry intervals and
short final intervals. `scaled_depth_report_data` handles canonical
`ScaledDepths` arrays and their optional physical areas and volumes. These
plain arrays have no cell identifiers, time edges or CRS: the report uses
zero-based positions and leaves missing metadata unavailable. Use the
spatial or temporal receipts when those identities are needed.

## Gross rainfall model export provenance

```python
from pmp_toolkit.model_reporting import model_export_report_data

models = model_export_report_data(
    design_storm,
    rorb=rorb_export,
    tuflow=tuflow_export,
    source_references=resource_references,
)
word_path.write_bytes(render_docx(report, appendices=(models.appendix,)))
```

The consumer retains the actual `GrossStorm`, `RorbStormExport` and
`TuflowStormExport` objects. Export receipts must identify the same complete
storm as the report. It records historical/scenario identity, exact physical
clock, all wet and dry intervals, physical subarea areas, canonical depths
and volumes, caller model mappings, PyRORB version and the SHA-256 of the
actual serialized STM and TUFLOW CSV. Decimal codec values remain exact
strings in machine records. A TUFLOW boundary-only dry tail is explicitly
separate from the physical storm intervals. Missing exports are null; an
unexported event is still reportable without a model dependency.

`intervals_csv` is the canonical neutral gross-storm CSV, unchanged;
`mappings_csv` retains each model's own source-subarea order. Source references
are explicit caller inputs and do not independently verify the association
to a parent calculation or a physical model boundary. This is format and
provenance reporting, not native model execution, new rainfall scaling or
engineering acceptance.

For a complete event, pass the original `DesignStorm` or `StormConsistency`
to preserve the longer-duration decision in the schema v2 report. A detached
combined `GrossStorm` is diagnostic only, even when the total volume closes.
A standalone spatial burst with an independently verified parent target can
still be a design candidate. Parent verification records the target area,
depth, volume and residual. The report performs no normalisation or
engineering adoption. See [reporting the decision](STORM_CONSISTENCY.md#reporting-the-decision)
for the decision fields and migration example.

See the [WP18 acceptance register](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7257816469).

## Remaining acceptance

Generate the public synthetic Word inspection specimens from a development
environment, or from an isolated wheel with `reports,plots,models` installed:

```sh
python scripts/preview_reports.py /path/to/new/word-review
```

The destination must not exist. `assessment.docx` covers calculated, partial,
blocked and missing stages; `scenario.docx` includes the complete actual
climate, seasonal, temporal and model-export appendices. The illustrative
adoption fields and all numerical inputs are explicitly synthetic. The
directory also contains original-precision machine records, SVG/PNG figures,
actual synthetic model outputs and an inventory with file hashes and
dependency versions. The longer integrated specimen intentionally retains
the complete adapter evidence rather than suppressing it for pagination.

With the `gis,reports,plots` extras installed, create the separate spatial
inspection specimen in another new directory:

```sh
python -m scripts.preview_spatial_reports /path/to/new/spatial-word-review
```

Run the command from the repository root. This uses an explicitly synthetic
GSDM catchment with a hole, an empty inner
ring, two subareas and a 48-cell grid. It writes `spatial.docx`, editable-derived
SVG/PNG maps, all canonical CSV/JSON records, a seven-band GeoTIFF, a three-layer
GeoPackage and an inventory with hashes. Reopening checks cover page geometry,
all table/figure extents and captions; GIS and CSV checks compare directly to
the original numerical arrays and records. No source qualification is rerun.

GSDM ring/grid reports, maps, GeoPackage and GeoTIFF consume the corrected
spatial head from #44. The integrated reporting candidate retains both branch
histories; the coordinator controls main merge ordering. Existing GTSMR,
climate, seasonal and temporal consumers remain independent of GIS execution.

The corporate template is not required to generate the standard-style report.
Automated checks reopen DOCX files, inspect style inheritance, caption order,
page geometry and table/figure extents, and compare report values directly
with canonical objects. Actual pagination, line wrapping and subsequent
corporate-template application require a visual inspection in Microsoft Word.
No PDF conversion or LibreOffice step is part of that check.

Reuse the existing authorised private calculation receipts under #20 for
report-value comparisons; do not repeat source extraction, scientific
qualification or native-model acceptance solely for a reporting change.
Synthetic fixtures establish report behavior, not site-specific engineering
acceptance. Keep restricted inputs and generated private reports outside
public Git and CI.
