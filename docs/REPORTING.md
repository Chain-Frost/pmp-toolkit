# Assessment reporting (WP15)

The calculation API and reporting projections are independent of document
generation and plotting. No rainfall arithmetic, applicability decisions
or adoption is performed by the report layer.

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

## Remaining acceptance

Further WP15 work: add spatial appendices (#13/#14), climate worksheet (#15),
diagnostic maps and GIS exports. Keep the public scientific data objects
accessible without Word or Matplotlib. Verify actual DOCX reopening, named
style inheritance and page layout in Word on representative synthetic cases and permitted
private worked examples under #20. No copied publisher template, mandatory
commercial Office installation, restricted public example or scientific
qualification is introduced.
