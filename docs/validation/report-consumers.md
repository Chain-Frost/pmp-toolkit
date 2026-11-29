# WP15 report consumer verification

This is report and output verification for PR #45 and issue #17. It is not
scientific requalification, an engineering adoption decision or a release.
Use the [central WP18 register](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7257816469)
for the existing private and scientific evidence; no source archive extraction,
ellipse fitting, full private worksheet campaign or native model rerun is
required solely for these reporting changes.

## Implemented consumer scope

- Canonical climate scenarios and monthly candidates, retaining all historical
  stages, blocked/partial cases, explicit unprojected durations, baseline/rate/
  temperature evidence and independent uncertainty choices.
- Scenario temporal and scaled-array appendices using their original objects,
  clocks, dry intervals, precision and optional physical areas/volumes.
- Editable GTSMR maps, explicit CRS/stage and raw diagnostic versus normalized
  candidate use. Source shapes and physical numerical attributes remain separate.
- Canonical GSDM ring, subarea and spatial-grid appendices, editable maps,
  three-layer GeoPackage and lossless seven-band float64 GeoTIFF. Missing and
  empty spatial results, explicit scaling and parent associations remain visible.
- Gross-storm model provenance with exact STM/TUFLOW payload hashes, source
  IDs/model mappings, PyRORB versions and physical clocks. The low-level export
  receipt lacks independent parent-target verification and is labelled diagnostic.
- Standard-style A4 DOCX with 25 mm horizontal/15 mm vertical margins, table and
  figure widths at most 160 mm, table captions above and figure captions below.
  Caption Table and Caption Figure inherit Caption independently.

## Automated evidence

The unblocked reporting increment first passed 331 source tests. The combined
candidate, reconciled with main `7a54ec42b29a2acc8b4645e2da675b07904ca8c3`
and accepted #44 `3eff0f362852382e529273c4e40c9c60eb290183`, passed
**436 source tests with zero skips** on Linux Python **3.11.18**. Ruff
lint/format passed (104 files); strict Pyright reported zero errors, warnings
or informations. Two upstream Rasterio affine deprecation warnings occurred
in GeoTIFF output tests. Three narrow third-party typing annotations in the
new layout test preserve strict checking without suppressing whole tests.
The independent review
identified a mixed-case scenario DOCX section that could imply a shared computed
status. Separate case sections and a standalone-DOCX regression resolved it.
No scientific numerical implementation was added or changed by reporting.

The tests compare reports to actual canonical values, reopen generated DOCX,
inspect unmodified built-in style definitions and caption inheritance, check
table/figure extents and caption order, and retain missing values distinctly
from zero. Model checks hash the actual serialized payloads and preserve exact
Decimal codec fields. The complete source suite is the repository software
gate; it is not a rerun of the private scientific qualification.

Distribution verification uses the repository's allowlist and offline isolated
wheel smoke workflow. The final commit, current hosted CI, distribution hashes
and installed specimen-generation evidence are recorded on PR #45 and #17
after the final candidate is frozen.

## GSDM dependency evidence

The ring/grid consumers were first developed against the earlier #44 API,
then reconciled with accepted head `3eff0f362852382e529273c4e40c9c60eb290183`
and integrated into #45. The corrected dependency's bounded technical
acceptance is recorded in the
[spatial receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/13#issuecomment-7258004080).
Twelve spatial report/output tests (eight GSDM plus four GTSMR) passed on
Python 3.11.18, including independent review execution. These checks cover canonical ring and
cell ordinates, empty rings, explicit parent association, lossless float64
GeoTIFF bands/masks/affine/CRS, GeoPackage attributes and coordinate-only output
CRS changes, and editable diagnostic plots. Two Rasterio affine deprecation
warnings were observed. No test skips or source data requalification occurred.

The same bounded checks passed against the corrected dependency, whose
consumed dataclass interfaces are unchanged. Its accepted geometry correction
is preserved without modification. See [the GSDM consumer record](gsdm-report-consumers.md)
for output contracts and the limits of caller-supplied parent associations.
Main-branch merge ordering belongs to the coordinator. Existing scientific
receipts remain applicable; reporting does not repeat their qualification.

## Remaining Word inspection

Run `python scripts/preview_reports.py NEW_DIRECTORY` and
`python -m scripts.preview_spatial_reports ANOTHER_NEW_DIRECTORY` from the
repository root to create the actual synthetic report specimens and their
machine records. The spatial command uses module execution so its sibling
synthetic-pack helper imports correctly. Inspect all three documents
in Microsoft Word for pagination, line wrapping, table headings, caption
placement, clipping and legibility. Modify the two caption styles separately
and apply a corporate template later when one is available. Automated reopening
and OOXML checks cannot establish Word's rendered pagination.

No Word runtime, automated PDF export, HTML renderer or LibreOffice dependency
is introduced. The unavailable corporate template does not block the standard
style implementation. Owner-local real-data report comparison remains part of
the final integrated WP18 replay; reuse existing canonical receipts and do not
repeat completed scientific tests.
