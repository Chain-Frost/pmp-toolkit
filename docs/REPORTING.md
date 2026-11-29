# Assessment reporting (WP15, initial increment)

The reporting module is a pure renderer for canonical records, without GIS,
data lookup, rainfall arithmetic, source qualification or engineering adoption.
It uses only the standard library and existing Toolkit contracts.

```python
from pathlib import Path

from pmp_toolkit.core.codec import result_from_json
from pmp_toolkit.reporting import render_assessment

result = result_from_json(Path("assessment.json").read_text(encoding="utf-8"))
report = render_assessment(result)
# Choose an authorised local directory; do not publish restricted results.
for name, contents in (
    ("manifest.json", report.manifest_json),
    ("depths.csv", report.depths_csv),
    ("worksheet.html", report.worksheet_html),
):
    with Path(name).open("w", encoding="utf-8", newline="") as output:
        output.write(contents)
```

- The JSON manifest (report schema v1) embeds the original versioned common
  result under `record`; for envelope records it preserves the complete
  dataclass projection and explicit source kind. It has no clock, host path
  substitution or rounding. The CSV is a long-form depth projection in
  seconds and millimetres, with explicit stage and raw component; an empty
  numeric cell is unrecorded, not zero. Requested durations without results
  receive a no_estimate row. Case order is preserved; durations are sorted.
- Printable HTML is self-contained, with escaped text, A4 print styling,
  repeated table headers and natural pagination. Headings and status lines
  stay with the following content where possible. It preserves full
  round-trip float precision rather than applying a new rounding policy.
  Unknown/absent stages are displayed as Not recorded. Evidence includes
  input request, case statuses, manual overrides and parameter provenance,
  resource references, diagnostics and any explicit adoption reference.
- `render_envelope` accepts candidate, adopted or scenario envelopes
  separately from common assessments. Its historical section retains raw,
  adjusted, preliminary, candidate, candidate-rounded and adopted stages
  without recalculation. Scenario depth is a separate, review-required
  section; no climate rate, baseline conversion or uncertainty is inferred.

Reports can contain original input paths, WKT, coordinates, identifiers,
diagnostics and derived restricted values. Keep them local unless explicitly
authorised to share; notice paths are references, not permission. CSV text
fields are literal: import them as text, not spreadsheet formulas. JSON is
the authoritative full-precision machine record.

## Integration and acceptance remaining

This increment starts against the merged WP02/WP09 contracts while WP14 #42
is being integrated. CandidateRun intentionally differs from AssessmentResult
and must not be projected into an applicable MethodCaseResult simply for
reporting. Add a typed adapter for final CandidateRun/EnvelopeRun (and CLI
receipts if agreed), preserving the resolved catchment identity, factor route,
method-specific raw/used factors, interpolation, coverage, aggregation,
diagnostics, pinned resources and exact candidate status. Bind source cases
and envelope via the workflow receipt, not by guessing from durations.

Subsequent additions: duration curve SVG, spatial and temporal appendices
(#13/#14/#41), climate worksheet (#15), diagnostic maps and scoped GIS
exports. Verify original-layout print output and authorised private worked
examples under #20. No copied publisher worksheet, restricted public
example, PDF/Office dependency or scientific qualification is introduced.
