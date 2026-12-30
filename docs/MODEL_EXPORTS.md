# WP16 — gross rainfall model exports

`pmp_toolkit.rainfall.model_exports` is the model-neutral, gross interval-depth boundary.
It accepts explicitly chosen historical or scenario depth identity, a stable event ID,
a depth reference, integer-second time edges starting at zero, unique ordered subarea IDs,
positive physical areas (km²), declared gross depths and interval depths (mm).
`storm_from_series` consumes the WP10 `RainfallSeries` without scaling, rounding,
losses, ARF, interpolation, resampling, or added bins. Each input must have the same
contiguous clock and duration. The physical partition area is explicit: it need not
equal the catchment area used to select a temporal pattern. WP11/WP12 (#13/#14) own spatial
coverage, mapping and raw/adopted normalization; WP13 (#15) owns climate factors; WP14 workflow (#42)
owns the selected depth and resource provenance. Preserve those receipts via the
caller-supplied event/depth references; the neutral contract is not itself an assessment receipt.

`GrossStorm` checks per-area depth and volume closure and total interval-volume closure
with relative tolerance 1e-12 and zero absolute tolerance. The conversion is
1 mm × 1 km² = 1,000 m³. The total depth is area-weighted, not the sum of subarea depths.
Zero rainfall, dry first/last/interior intervals and shortened final intervals remain
unchanged. Point estimates (zero area), excess rainfall and incomplete clocks are refused.
`uniform_timestep_seconds` is None for a nonuniform clock: a fixed-step native writer
must refuse such an event rather than pad or resample it. No geometry or partition
verification is inferred from IDs and supplied areas.

`to_csv()` emits deterministic UTF-8-compatible long-form neutral interchange (integer
seconds and mm, with explicit gross/scenario identity in every row); `write_csv(path)`
uses exclusive creation. This is **not** a TUFLOW BC database/BC data CSV, or a RORB STM.
No terminal dry interval or initial placeholder is inserted in the neutral data.
An independent CSV consumer reconstructs the subarea series in the synthetic controls.

## Workflow and RORB argument preparation

The merged WP14 workflow (#42) returns a typed `StormRun` from an explicit
historical/scenario depth and a pinned prepared temporal resource. The export
consumer uses `run.series`, `run.request.depth_kind.value` and
`run.request.depth_reference` with the caller's event ID, physical subarea ID
and area. The source run retains its exact pack, selected pattern and review
state; the export does not adopt the candidate. An integrated synthetic
test replays a scenario from an installed pack through this public workflow.

For spatial results, `storm_from_spatial_depths` accepts the shared
`SubareaGrossDepth` receipts from merged WP12 (#46), also used by WP11.
It samples the selected parent pattern once per event. Each subarea uses
the same immutable time edges and fractions, including dry intervals and
a short final interval. This direct multiplication works with zero depths.
The method checks spatial duration, partition area against the selected
pattern area, and closure between supplied volumes and resulting intervals. This is internal closure, not an
independent parent target check. The parent method receipt owns case, geometry
and historical/scenario evidence; retain it and supply its selected depth
reference. The immutable `GrossStorm.spatial_depths` tuple retains those
receipts in the same order. A historical storm rejects any subarea with a
non-unit climate factor, even if its volume closes. A scenario already
scaled upstream uses a unit spatial climate factor. A scenario scaled by
the spatial method retains that method's factor. Normalisation is independent
of climate scaling. The adapters apply neither factor again.

For assessment/design use, bind an independently selected parent target
from the original method receipt, rather than deriving it from subarea
sums. The checked path is:

```python
from pmp_toolkit.rainfall.model_exports import ParentGrossTarget, design_storm_from_spatial_depths

target = ParentGrossTarget(
    event_id=event_id,
    depth_kind=depth_kind,
    depth_reference=depth_reference,
    duration_seconds=selected_duration_seconds,
    area_km2=parent_physical_area_km2,
    gross_depth_mm=parent_selected_gross_depth_mm,
)
storm = design_storm_from_spatial_depths(
    parent=target,
    subareas=spatial_receipts,
    selection=parent_pattern,
    timestep_seconds=timestep_seconds,
)
```

If you already have an unmodified parent `RainfallSeries` from
`generate_storm`, use `design_storm_from_series(parent=target,
series=run.series, subareas=spatial_receipts)` to reuse its timing.
The series must match the selected area, duration and gross depth.
The caller remains responsible for binding the series to the original
pattern and case. The method validates recorded fractions and depths
without repeating the interpolation.

The target includes any upstream adopted-depth normalisation and climate
adjustment exactly once. The constructor verifies exact event identity and
duration and independently compares physical area, gross depth and gross
volume (relative tolerance 1e-12, zero absolute tolerance). Nonclosing
raw TAF design candidates are refused; a raw receipt that already closes
may pass. Explicitly normalized historical/scenario receipts are retained
without further adjustment. The resulting storm exposes its target and
`parent_target_verified`; model report provenance records the target and
volume residual. This is a numerical design candidate, not engineering
adoption. Existing neutral and native-format APIs remain available for
diagnostic use without a target, but internal mass closure alone cannot
qualify a design storm. Use the typed checked route for design preparation.
The actual synthetic installed TAF provider test carries both native raw
and explicitly normalized scenario depths through the common consumer to
both native-format exporters. The GSDM consumer regression likewise uses
actual spatial calculations and complete subarea receipts, including native
projected areas, prescribed filled-contour and partial-intersection volumes,
raw, adopted-normalised and climate-adjusted stages. Both exporters preserve
the final gross depths, model/column ordering, wet and dry end intervals and
physical event volume without reapplying factors.

`prepare_rorb_inputs(storm, model_subarea_order, calculation_increments)`
prepares arguments for the canonical PyRORB DESIGN codecs, without importing
or writing them. The caller must provide the independently verified complete
CATG subarea order. All source IDs must occur exactly once; ordinal IDs
(`area_1`, `area_2`, ...) are derived in that order for the legacy codec.
The receipt keeps the original storm, source-ID order and ordered physical
depth totals. It does not infer correspondence with a CATG or verify that a
model's geometry/areas equal the supplied partition.

For identical interval vectors (including all-zero storms) use direct mm
increments. Otherwise choose the largest-total series as relative weights,
retain exact decimal sums of the original interval depths per model subarea,
and independently reconstruct each interval using exact rational arithmetic.
Every reconstructed bin must agree within 1e-12 relative tolerance, with
exact preservation of dry versus wet bins; arbitrary nonproportional
patterns are refused. Nonnegative area weighting preserves aggregate
interval volume under that bound. The weights are not rounded to integer
percentages, and no climate, ARF or loss factor is applied again.

Only uniform integer-second clocks and the qualified 1–2,000 increment
RORBwin 6.52 run-horizon domain are admitted; the chosen run horizon must
cover every rainfall bin. Convert the fixed timestep to decimal hours
rounded to 15 decimal places (half-even). Check both that decimal and its
binary64 step over the entire selected routing horizon against a one
microsecond encoding bound; this is not a native engine clock-precision
claim. Short final bins, invalid horizons, unmatched subarea order and
nonproportional rainfall fail without a file. The prepared object itself is
not a native STM. The released-codec adapter below produces native-format
bytes and retains the original event and mapping in its receipt.

## Optional RORB STM export

Install the optional `models` extra (no PyRORB dependency in a base installation).
Both model exporters use the canonical `pyrorb` import namespace introduced by
[PyRORB v26.11.30.1](https://github.com/Chain-Frost/pyrorb/releases/tag/v26.11.30.1),
source `f8cb603319ac63af88ae1dffb2a77a41cff20f96`.
The [independently authenticated wheel](https://github.com/Chain-Frost/pyrorb/issues/266#issuecomment-7280312939)
has SHA-256 `3781f16ed90f757d2b4a14dafe0e6f235cd0230fd42eb1e865b389db066c729e`.
The models extra sets a minimum supported PyRORB version and permits newer releases.
Export calls require version 26.11.30.1 or newer and the supported canonical
APIs; missing or older installations are refused with an installation/upgrade
diagnostic. No legacy namespace fallback is provided. To upgrade an existing
older installation, run `python -m pip install --upgrade pyrorb`.
CI checks the resolved dependency from the package index, including
the base wheel (no extra) and a separate offline optional-extra check.

```python
from pathlib import Path

from pmp_toolkit.rainfall.model_exports import GrossStorm, SubareaRainfall, render_rorb_stm

storm = GrossStorm(
    "event-1",
    "historical",
    "selected depth receipt",
    (0, 450, 900),
    (SubareaRainfall("A", 1.0, 5.0, (2.0, 3.0)),),
)
exported = render_rorb_stm(storm, ("A",), 200, title="Example PMP storm")
exported.write_stm(Path("event-1.stm"))
```

`RorbStormExport` retains the actual PyRORB distribution version, exact
serialized bytes and prepared inputs (including original scenario/depth
identity and verified model order). No-clobber STM creation is explicit.
The adapter delegates both layouts to the canonical serializers; independent
literal byte and parsing controls verify the expected timing, order, dry bins,
per-series and area-weighted interval volume.

The [routing regression](../tests/test_model_exports.py) binds an exported direct
STM to a synthetic 1 km² PyRORB catchment with one linear natural reach, zero
initial and continuing losses, and a 450 s timestep. Its three rainfall
intervals contain 2, 0 and 3 mm. Trapezoidal outlet volume plus final storage
recovers the input 5,000 m³, and an independent linear-reservoir calculation
gives an outlet peak of approximately 1.848 m³/s at 0.5 model hours.
This evidence is bounded to the synthetic PyRORB calculation. Native routing,
model geometry and event suitability require their own checks.

For offline wheel smoke, include the optional dependency in the wheelhouse
alongside the base runtime wheels: `python -m pip download --only-binary=:all:
--dest wheelhouse pyrorb`.

## Optional TUFLOW rainfall BC data export

The historical [PyRORB v26.11.29.2](https://github.com/Chain-Frost/pyrorb/releases/tag/v26.11.29.2)
release includes the canonical prepared-gross API from #259, merged at
`4911c83d7ee23d9dffadd39b66ca0889fa20073b`. The published source is
`1caf3a75b38285681cdc797c756e7f1cdac72641`; [automatic publication](https://github.com/Chain-Frost/pyrorb/actions/runs/46244183882)
succeeded. The verified wheel SHA-256 is
`9b0c993fb1515ac4bcd6ac0639ff92fae8901dd6adda531e10dd485537a0eedf`.
The [release coordinator](https://github.com/Chain-Frost/pyrorb/issues/213#issuecomment-7253378168)
verified the public wheel and 93 focused rainfall/STM tests. The license remains
Sustainable Use License 1.0 and the Python floor remains 3.11.

```python
from pathlib import Path

from pmp_toolkit.rainfall.model_exports import GrossStorm, SubareaRainfall, render_tuflow_csv

storm = GrossStorm(
    "event-1",
    "scenario",
    "selected scenario receipt",
    (0, 450, 900, 1350),
    (
        SubareaRainfall("A", 2.0, 4.25, (3.0, 0.0, 1.25)),
        SubareaRainfall("B", 3.0, 6.75, (1.25, 0.0, 5.5)),
    ),
)
exported = render_tuflow_csv(storm, (("B", "Rain_B_mm"), ("A", "Rain_A_mm")))
exported.write_csv(Path("rainfall.csv"))
```

Every source subarea must map exactly once to a caller-selected unique
BC data column. Column spelling, reserved names, dimensions and decimal
precision are validated by the canonical upstream writer. The receipt
retains the original storm, exact mapping, actual installed version and
prepared PyRORB boundary (integer-second physical edges, Decimal rows,
per-column totals and whether a dry boundary-only tail was added).
`to_csv()` and exclusive `write_csv()` delegate to that writer; there is no
duplicate native CSV grammar.

### Write a standalone TUFLOW BC database

For a new pair, replace the preceding `write_csv` call with this call.
The keys are storm subarea IDs. Values are the exact model RF names, which
can differ from both the subarea IDs and rainfall column headings.

```python
exported.write_bc_files(
    Path("bc_dbase.csv"),
    Path("rainfall.csv"),
    boundary_names={"A": "RF_01", "B": "RF_02"},
)
```

The writer stages both new files in the same existing directory and refuses
to overwrite either. It emits the following [BC database](https://docs.tuflow.com/classic-hpc/manual/2026.3/07-Boundaries-and-Initial-Conditions.html)
for the mapping above. Column order follows the explicit rainfall mapping.

```csv
Name,Source,Column 1,Column 2
RF_02,rainfall.csv,Time_hours,Rain_B_mm
RF_01,rainfall.csv,Time_hours,Rain_A_mm
```

For a new standalone model with both CSVs beside the TCF, use
`BC Database == bc_dbase.csv` and `Rainfall Boundaries == STEPPED`.
Match the names to the intended rainfall polygons. Check that no configured
event substitutions match these fields. For existing models, review and
integrate the rows with the existing database, retaining other boundaries.
The writer never edits a model, infers polygon names or runs TUFLOW.
Use simple ASCII letters, digits, underscores, dots and hyphens for the
rainfall filename, columns and RF names. Start each with a letter, digit
or underscore. RF names must be unique ignoring case.

The rainfall data file is metric STEPPED interval-end rainfall in mm with simulation
hours, not intensity or a BC database/control file. A zero anchor and a
conditional dry boundary-only tail are necessary for the documented
boundary convention; the latter does not extend the physical rainfall
event or contribute volume. Nonuniform time edges (including a shorter
last bin), invalid names, ambiguous or incomplete mappings and values
outside the upstream decimal domain refuse without resampling. The
caller sets the TUFLOW BC column mapping and appropriate metric STEPPED
boundary controls, no time shift or additional depth multiplier. The
existing #253 native 2026.3 HPC control covers the bounded uniform-clock
convention. Toolkit's synthetic independent reader checks literal rows,
interval-end timing, area-weighted interval mass and both wet/dry ends,
without a new native simulation or claim of model-specific correctness.

## Native codec qualification and reuse

Historical readback and retained upstream evidence:
- PyRORB main `8409ea4a23ca32d803f6ab541d38d8298f0c13c1` uses Sustainable Use License 1.0
  (same license family as Toolkit) and Python >=3.11; checkout metadata is 0.0.0.dev0.
  The historical GitHub release [v26.11.24.1](https://github.com/Chain-Frost/pyrorb/releases/tag/v26.11.24.1)
  lacks the direct codec and TUFLOW export. This older release is not used for model export.
- [#252](https://github.com/Chain-Frost/pyrorb/pull/252) merged at
  `175feac7b525e96eb7be1750f16926ef6d270e50`: `DirectDepthStorm` and
  `serialize_direct_design_stm` / `parse_direct_design_stm` are public explicit APIs.
  Uniform rain, fixed timestep, start zero, explicit 1–2,000 run increments. No added
  intervals. Weighted `StormModel` / `serialize_design_stm` has one common temporal
  pattern and source-ordered depths; verify proportional series and canonical subarea
  ordering against the model before using it. Do not collapse arbitrary nonuniform
  series or silently substitute weights. Clock hours and Decimal representation need
  qualification, including steps not exactly representable as decimal hours.
- [#253](https://github.com/Chain-Frost/pyrorb/pull/253) merged at
  `440410d18502b1966804047b1be6696717a263f6`. Its public `build_tuflow_rainfall`
  consumes printed RORB OUT reports, not prepared PMP storms. `RainfallBoundary.to_csv`
  is a serializer of a report-derived record; do not invent OUT report hashes, reported
  totals or provenance to reuse it. The prepared-input public writer was implemented in [PyRORB #259](https://github.com/Chain-Frost/pyrorb/pull/259)
  at `f10192aa999a3fe212740e756b1ac4b342146842`, with source/installed-wheel CI and independent review passed.
  It was squash-merged at `4911c83d7ee23d9dffadd39b66ca0889fa20073b`.
  Its supported clock is uniform integer seconds; it shares the existing serializer.
  The v26.11.29.2 release contains this merge; current Toolkit exports require the canonical
  namespace introduced in v26.11.30.1.
- The upstream [TUFLOW contract](https://github.com/Chain-Frost/pyrorb/blob/8409ea4a23ca32d803f6ab541d38d8298f0c13c1/docs/TUFLOW_RAINFALL_EXPORT.md)
  specifies metric STEPPED interval-end depths in simulation hours: a zero anchor
  at time zero; first wet depth at the first end; dry interiors preserved;
  one boundary-only dry tail if any final series is wet, no extra row otherwise.
  The tail is not part of the physical storm or its volume. Use explicit named
  columns, no depth multiplier or time shift. The upstream native 2026.3 HPC test
  in #253 independently checked two rain series and a dry interior. It qualifies
  that specific boundary convention, not this new Toolkit integration.
- [ryan-tools #118](https://github.com/Chain-Frost/ryan-tools/pull/118) is merged.
  Its paired native RORBwin 6.52 direct/weighted case is prior supporting evidence;
  the reverse converter remains owned there. Do not duplicate it.

Both RORB STM and TUFLOW BC data CSV are bounded format adapters. Retain the
original event, exact spatial/model association and source receipts; the
export does not certify engineering applicability or model execution.
The shared spatial consumer is exercised through actual WP11 GSDM receipts
and the merged WP12 provider.
The [experimental windowed NetCDF writer](PMP10.md#windowed-export-102) has format-level tests only.
Native consumer qualification remains open. No PMF certification or
loss/runoff claim.

## Optional complete storms

Run [the offline example](../examples/complete_storm.py) from the repository root
with `pmp-toolkit[models]` installed.

```sh
python examples/complete_storm.py
```

The example prints the gross rainfall series, a RORB DESIGN STM and TUFLOW BC
data. It uses synthetic inputs. No reference pack, network or model executable
is needed. To save the native outputs to new files, call
`stm.write_stm(Path("event.stm"))` and `boundary.write_csv(Path("rain.csv"))`
with `Path` imported from `pathlib`. Retain the component receipts and model
mapping alongside these files.

| Period | Elapsed minutes | Gross increments (mm) | Volume over 2 km² (m³) |
| --- | --- | --- | ---: |
| Pre-burst | 0–30 | 2, 3 | 10,000 |
| Dry gap | 30–45 | 0 | 0 |
| Burst | 45–75 | 30, 10 | 80,000 |
| Complete event | 0–75 | 45 mm total | 90,000 |

The selected burst remains 40 mm over 30 minutes. Use the 45 mm total only
for the complete event. To keep the original burst-only workflow, export the
burst directly.

### Using project inputs

1. Supply two `GrossStorm` objects on their own zero-based clocks. Use the
   same event, depth basis and physical subareas. Supply each independent
   `ParentGrossTarget` from its source assessment. Deriving a target from its
   distributed values would conceal spatial mass errors.
2. Record each component's source in its depth reference. Pass the evidence
   for using the pair as `applicability_reference` to
   `pmp_toolkit.rainfall.complete_storm.compose_complete_storm`. Check the
   region, duration, season, climate basis and spatial assumptions yourself.
   A supplied reference does not establish eligibility.
3. Set `dry_gap_seconds=0` for adjacent components. Give any additional dry
   separation explicitly in whole seconds. Preserve dry intervals already
   present in either source. Check `burst_start_seconds` against the project clock.
4. Inspect `event.gross_storm` and both components before export. A nonuniform
   clock can be exchanged in the neutral CSV. Both native writers require a
   uniform step. RORB also requires a representable common temporal pattern
   for the weighted route. No automatic resampling is performed.

[ARR v4.2 Book 8](https://www.arr-software.org/pdfs/ARR_190514_Book8_V4.2.pdf)
§§3.8 and 4.3 distinguish rainfall before the burst from loss assumptions.
Keep loss selection in the downstream model and avoid counting antecedent
rainfall twice through a burst loss adjustment. This operation adds no
losses, ARF, climate factor or runoff. Ordinary IFD pre-burst estimates are
not automatic PMP inputs.

### Historical GSAM with supplied HRS6 percentages

Use `compose_hrs6_storm` from the same module only for an independently
qualified historical GSAM burst. [BoM HRS6](https://www.bom.gov.au/water/designRainfalls/document/hrs6.pdf)
§§5.1–5.4 and Appendix B describe the applicable region, clock and spatial
choices. The supported subset is 24, 36, 48 and 72 h in either zone, plus
96 h for eligible Coastal NSW sites only. The Toolkit retains its
[ordinary GSAM](GSAM_QUALIFICATION.md) 1–40,000 km² outer bounds.
The caller must establish the actual zone, season, area and method eligibility
from the project evidence. Exclude GTSM–GSAM transition sites.

Supply the following keyword arguments.

| Argument | Required input |
| --- | --- |
| `burst` | Historical `GrossStorm` with its independent parent target |
| `zone` | `"coastal"` or `"inland"` |
| `increments_percent` | Tuple of (hours before burst, incremental percentage of burst depth) pairs, oldest first, at three-hour intervals |
| `total_percent` | Separately checked total percentage at the same precision as the increments |
| `spatial_basis` | `"uniform"` uses the parent areal depth throughout. `"burst"` uses each subarea's own burst depth. |
| `source_reference` | Source edition and exact table or project record for the supplied series |
| `applicability_reference` | Evidence for the site, zone, burst, spatial choice and source applicability |

For the 24 h Coastal case in Figure 26, Table B.1 starts 33 h before
the burst. The eleven intervals run from 33 h prior down to 3 h prior.
A percentage of 1.5 means 0.015 times the chosen burst depth. Keep the
original increments even if the printed cumulative column rounds differently.
Do not normalise to 100%. The burst begins immediately afterwards and ends
57 h from the start of the complete storm.

This API checks the supplied clock and arithmetic. It performs no lookup or
authentication of the percentages. For prepared percentages see the
[optional pre-burst profile](DATAPACK.md#current-profiles).
Keep the original input record and the returned component receipts.

### Automatic GSAM pre-burst

Use `pmp_toolkit.rainfall.design.generate_design_storm` with a `StormRequest`,
installed burst registries and an explicit `event_id`. Keep the eligibility
record described above. The returned `run` preserves the original temporal
selection and `burst` preserves its physical rainfall. Optional `subareas`
must conserve the independently chosen parent area and volume.

| Mode | Additional inputs |
| --- | --- |
| `burst_only` (default) | None |
| `complete_storm` | Separate `preburst_registries`, explicit `spatial_basis` of `uniform` or `burst`, and `basis_reference` |
| `custom_preburst` | A separately checked `custom_preburst` gross event, optional integer `dry_gap_seconds` and a `basis_reference` covering both applicability and comparison |

Use the two verified [profiles in the v1.4.0 complete ZIP](DATAPACK.md#current-profiles)
for automatic generation. The baseline supplies the burst AVM. The pre-burst
profile supplies five Coastal and four Inland historical annual antecedent series.
Keep the separate trusted index pins. The [offline example](../examples/gsam_complete_storm.py)
requires the models extra and both profiles. For the CLI, the extracted
`README.txt` gives the exact `--preburst` arguments.

```sh
python examples/gsam_complete_storm.py --burst ROOT INDEX SHA256 --preburst PRE_ROOT PRE_INDEX PRE_SHA256
```

The example uses hypothetical depths. Replace them with independently
established site values for an assessment. The workbook's leading zero marks
the origin. Each subsequent row contributes one three-hour interval.
The receipt preserves the source locator, hashes and cumulative rounding
differences. No ARF or loss is applied. Review initial losses and catchment
wetness before routing to avoid counting antecedent wetting twice.

For both complete modes supply independent `limits` and any additional
`required_durations_seconds`. Inspect `result.consistency` and its `storm`
components. Use `result.for_export()` for the checked gross input to either
adapter. Existing lower-level writers accept arbitrary gross storms and do
not perform these checks. Pass the original design to
[`model_export_report_data`](STORM_CONSISTENCY.md#reporting-the-decision)
to retain both the decision and the comparison evidence in JSON and Word.

The automatic rule includes every standard longer GSAM duration fully
covered by the event. Coastal 24 h requires 36 and 48 h, Inland 24 h requires
36 h, and both 36 h bursts require 48 h. For 48, 72 and 96 h bursts there
is no longer standard window inside the record. Export stays on hold unless
a separately justified longer comparison fits. A missing limit, incomplete
window or empty check set cannot establish consistency. The Toolkit never
extends the record with assumed dry weather or invents an intermediate PMP.
