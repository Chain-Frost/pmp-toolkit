# WP16 — model exports (first increment)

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

## Native codec qualification and reuse

Readback at preparation:
- PyRORB main `8409ea4a23ca32d803f6ab541d38d8298f0c13c1` uses Sustainable Use License 1.0
  (same license family as Toolkit) and Python >=3.11; checkout metadata is 0.0.0.dev0.
  The latest GitHub release [v26.11.24.1](https://github.com/Chain-Frost/pyrorb/releases/tag/v26.11.24.1)
  lacks the direct codec and TUFLOW export. **No dependency pin or native writer admitted.**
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
  totals or provenance to reuse it. Coordinate a public neutral-input writer or a
  supported projection from the upstream codec before native integration.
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

Next: verify a released compatible PyRORB wheel (exact version, source commit,
wheel hash and license); qualify direct and proportional weighted projections with
independent expected bytes/reader, and neutral TUFLOW writer entry point. Compare
first/last bins, gross-only refusal, clock and per-series/aggregate closure. Record
exact model subarea mapping and caller-selected run horizon. No actual native
model files are produced by this increment. Native acceptance only if additional
evidence is needed and authorized; no duplicate native execution required merely
to recheck the previously accepted upstream control. Gridded NetCDF and other
formats remain deferred. No PMF certification or loss/runoff claim.
