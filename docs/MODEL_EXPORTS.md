# WP16 — model exports (neutral and codec preparation)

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
state; the export does not adopt the candidate. A new integrated synthetic
test replays a scenario from an installed pack through this public workflow.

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
The released [v26.11.29.1](https://github.com/Chain-Frost/pyrorb/releases/tag/v26.11.29.1)
contains the qualified direct/weighted codecs. Its reviewed source is
`dcfd6942eefa8071220d67714df06ed5980f49e8`; the protected
[publication](https://github.com/Chain-Frost/pyrorb/actions/runs/46240016700) succeeded.
The released wheel SHA-256 is
`d45e99485cfa723d62749da1b15ec295269741014750192eaa6166986aea6e85`.
The minimum version is 26.11.29.1, not an exact lock; CI checks the
actual compatible version installed from the package index, including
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
per-series and area-weighted interval volume. No native solver run or
CATG geometry/area verification is implied. Uniform direct format support
does not establish executable PyRORB RunModel support; use the separately
qualified native format where appropriate.

For offline wheel smoke, include the optional dependency in the wheelhouse
alongside the base runtime wheels: `python -m pip download --only-binary=:all:
--dest wheelhouse "pyrorb>=26.11.29.1"`.

## Native codec qualification and reuse

Historical readback at first preparation (superseded for STM by the release above):
- PyRORB main `8409ea4a23ca32d803f6ab541d38d8298f0c13c1` uses Sustainable Use License 1.0
  (same license family as Toolkit) and Python >=3.11; checkout metadata is 0.0.0.dev0.
  The latest GitHub release [v26.11.24.1](https://github.com/Chain-Frost/pyrorb/releases/tag/v26.11.24.1)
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
  The v26.11.29.1 release predates this merge; the prepared TUFLOW adapter remains deferred.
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

Next: verify a new released PyRORB wheel containing #259 (exact version,
source commit, wheel hash and license), and integrate the prepared TUFLOW writer. Compare
first/last bins, gross-only refusal, clock and per-series/aggregate closure. Record
exact model subarea mapping and caller-selected run horizon. RORB STM output is admitted as a bounded format adapter only; no model execution is performed. Native acceptance only if additional
evidence is needed and authorized; no duplicate native execution required merely
to recheck the previously accepted upstream control. Gridded NetCDF and other
formats remain deferred. No PMF certification or loss/runoff claim.
