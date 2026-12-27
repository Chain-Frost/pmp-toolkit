# Compare historical PMP depths

Use `pmp_toolkit.historical` to review an authorised transcription against one
[canonical assessment](COMMON_CONTRACTS.md). The comparison records agreement
and discrepancies. It cannot establish independent verification, change a
calculation or confer engineering adoption.

## Prepare the reference

Transcribe only a table that you may use. Preserve the original, its file
digest, the mapping notes and the CSV digest in the authorised project folder.
Use UTF-8 and the exact `HISTORY_HEADER` shown in this invented example.

```csv
schema,study_id,edition,locator,catchment_id,geometry_reference,area_km2,case_id,method,season,duration_s,climate_basis,stage,component,adoption,depth,unit,resolution
pmp-history/1,S,2001,"p2, T1",A,polygon-1,20,east,gtsmr,annual,86400,historical,adjusted,,not_adopted,12.30,cm,0.01
```

- Record the edition and page/table or source cell. Keep text on one line
  without padded whitespace. Use the reviewed catchment identity, evidence
  of the same boundary and area in km². For polygons prefer the resolved
  `CatchmentReceipt.geometry_sha256` and its `area_km2`. Verify the association
  independently. Never fill an unknown historical boundary from the new result.
  A documented manual worksheet may use a shared worksheet reference for
  arithmetic review alone.
- Supply a Toolkit `case_id` for a specific zone or alternative. A blank ID
  resolves only where method and season identify a single case. Supported
  methods are `gsdm`, `gtsmr` and `gsam`. Use `annual`, `summer`, `winter` or
  `monthly-01` through `monthly-12`. Durations are positive integer seconds.
  This route accepts only historical assessments. Never relabel a scenario.
- Match `raw` with its exact component, or leave component empty for
  `adjusted`, `preliminary_rounded`, `candidate` and `adopted`. The candidate
  is the canonical unrounded envelope value. Set adoption to `adopted` for
  the adopted stage and `not_adopted` otherwise. The current case's review
  status is reported independently. Separate envelope files and preliminary
  calculation receipts require their own evidence and are outside this API.
- Use nonnegative decimal text for depth and a positive printed increment
  for resolution. The unit applies to both values and accepts `mm`, `cm`,
  `m` and `in` (25.4 mm), and their singular British and American spellings
  such as `millimetre`, `millimeter` and `inch`. Use plain decimal notation,
  up to 64 characters including the point. Record 10 for whole depths published to
  the nearest 10 mm. Import preserves the declared unit and the original
  decimal text, including trailing zeros.

## Run offline

```python
from pathlib import Path

from pmp_toolkit.core.codec import result_from_json
from pmp_toolkit.historical import compare_history, read_history

result = result_from_json(Path("assessment.json").read_text(encoding="utf-8"))
rows = read_history(Path("study.csv").read_text(encoding="utf-8"))
report = compare_history(result, rows, catchment_id="A", geometry_reference="polygon-1", area_km2=20)
with Path("comparison.csv").open("x", encoding="utf-8", newline="") as stream:
    stream.write(report.to_csv())
with Path("comparison.json").open("x", encoding="utf-8") as stream:
    stream.write(report.to_json())
```

Alternatively construct a tuple of immutable `HistoricalDepth` records using
the same named fields except schema. Use floats for area, integers for seconds
and strings for every other input.

A malformed table fails as a whole. Each valid source row is retained in a
stable order. Missing cases or durations are unmatched. Repeated source
coordinates or ambiguous zones are ambiguous. Different geometry references,
areas, climates, stages or methods are incompatible. No area tolerance, nearest
duration, stage substitution or averaging is applied. For a partial case only
existing depths can match.

Matched rows show Toolkit minus reference in mm. Relative difference is that
difference divided by the reference, as a fraction. A zero denominator gives
JSON null and a blank CSV field. In the example, a Toolkit result of 124 mm
would give +1 mm and +1/123, outside the printed half-step of 0.05 mm.
The closed interval uses the original decimal endpoints converted once to
binary64. This checks displayed precision only. Retain all residuals.

The JSON includes a SHA-256 of the canonical result JSON, both sets of
identifiers, component stages and all unpaired numerical Toolkit rows.
The review CSV follows source rows only and prefixes formula-like labels
with an apostrophe. Preserve the JSON for exact strings. Neither output
is a replacement for the original assessment or study.
