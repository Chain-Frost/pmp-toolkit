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
- Gross-storm model provenance with exact STM/TUFLOW payload hashes, source
  IDs/model mappings, PyRORB versions and physical clocks. The low-level export
  receipt lacks independent parent-target verification and is labelled diagnostic.
- Standard-style A4 DOCX with 25 mm horizontal/15 mm vertical margins, table and
  figure widths at most 160 mm, table captions above and figure captions below.
  Caption Table and Caption Figure inherit Caption independently.

## Automated evidence

The reporting increment on main `7949789dce3504ba9a29f38ab75e7dc34919bb21`
passed **331 source tests with zero skips** on Linux Python **3.11.18**.
Ruff lint/format and strict Pyright passed after correcting three narrow
third-party typing annotations in the new layout test. The independent review
identified a mixed-case scenario DOCX section that could imply a shared computed
status. Separate case sections and a standalone-DOCX regression resolved it.
No scientific numerical implementation changed.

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

The ring/grid consumers were implemented in a separate validation worktree
against #44 at `413299ebad95f44fa37a51602ae0e1cf47492e7b`. Twelve spatial
report/output tests (eight GSDM plus four GTSMR) passed on Python 3.11.18,
including independent review execution. These checks cover canonical ring and
cell ordinates, empty rings, explicit parent association, lossless float64
GeoTIFF bands/masks/affine/CRS, GeoPackage attributes and coordinate-only output
CRS changes, and editable diagnostic plots. Two Rasterio affine deprecation
warnings were observed. No test skips or source data requalification occurred.

This is conditional consumer evidence only. It does not resolve #44's open
geographic partition finding or permit integration before that dependency is
accepted. Reconcile the prepared consumers with the accepted spatial head and
run their bounded output checks on the integrated candidate; preserve the
existing scientific receipts.

## Remaining Word inspection

Run `python scripts/preview_reports.py NEW_DIRECTORY` to create the actual
synthetic report specimens and their machine records. Inspect both documents
in Microsoft Word for pagination, line wrapping, table headings, caption
placement, clipping and legibility. Modify the two caption styles separately
and apply a corporate template later when one is available. Automated reopening
and OOXML checks cannot establish Word's rendered pagination.

No Word runtime, automated PDF export, HTML renderer or LibreOffice dependency
is introduced. The unavailable corporate template does not block the standard
style implementation. Owner-local real-data report comparison remains part of
the final integrated WP18 replay; reuse existing canonical receipts and do not
repeat completed scientific tests.
