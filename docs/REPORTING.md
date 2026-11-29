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

## Editable Word report and PDF

Install the optional report extra (`pip install 'pmp-toolkit[reports]'`).
PDF conversion requires a local LibreOffice installation; alternatively,
export the same Word document to PDF in an installed word processor.

```python
from pmp_toolkit.reporting import export_pdf, render_docx

word_path = Path("assessment.docx")
word_path.write_bytes(render_docx(report))
export_pdf(word_path, Path("assessment.pdf"))
```

`export_pdf` converts the actual DOCX, using an isolated temporary LibreOffice
profile. Supply the full path to soffice if it is not on PATH. Conversion
refuses an existing PDF and fails clearly if unavailable. No HTML intermediate
or separately laid-out PDF is generated. Word tables contain editable,
full-precision values, explicit missing stages, review and calculation states,
parameter and resource provenance and recorded adoption references. Document
package timestamps and PDF renderer metadata are not guaranteed byte-identical
across runs; the canonical numerical record and CSV are deterministic.

Reports may contain original input paths, WKT, coordinates, identifiers,
diagnostics and restricted derived values. Keep them local unless explicitly
authorised. Notice paths are references, not permission. Import CSV text fields
as text, not spreadsheet formulas.

## Integration and acceptance remaining

After WP14 #42 merges, adapt its final CandidateRun/EnvelopeRun receipt without
representing preliminary arithmetic as an applicable MethodCaseResult.
Preserve the resolved catchment identity, factor route, native aggregation,
coverage, method-specific raw/used factors, diagnostics, pinned resources
and exact candidate status. Bind source cases and envelope through that
receipt rather than guessing from durations.

Further WP15 work: optional default figures and caller-controlled figures,
spatial and temporal appendices (#13/#14/#41), climate worksheet (#15),
diagnostic maps and GIS exports. Keep the public scientific data objects
accessible without Word/PDF or Matplotlib. Verify actual DOCX reopening,
PDF export and page layout on representative synthetic cases and permitted
private worked examples under #20. No copied publisher template, mandatory
commercial Office installation, restricted public example or scientific
qualification is introduced.
