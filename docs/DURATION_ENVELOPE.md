# Duration envelope (WP09 / #11)

This pure Python numerical candidate consumes one catchment/zone/season's eligible
GSDM and GTSMR preliminary depth records. The source method results and provenance
remain separate. No applicability, resource admission, climate multiplier, temporal
pattern, PMF or engineering adoption is inferred.

## Source conventions and proposed objective

BoM GTSMR guidebook (September 2005), §§2.4–2.5, Figure 2.4 and worked
examples §§5.1–5.2: use preliminary nearest-10-mm depths; preserve GSDM
points, envelope the preliminary values, increase with duration, preferentially
retain the 24-hour estimate and flag departures greater than 10 mm. The
guidebook recommends a hand-drawn curve, not a specified numerical optimiser.
The issue explicitly uses nondecreasing depth. Flat segments are therefore
permitted in this candidate, and must be reviewed.

The proposed, unqualified policy is `least_concave_majorant_long_linear_12h_v1`:

1. Keep every eligible GSDM preliminary depth fixed. A decrease between fixed
   anchors is infeasible. Minimise the 24 h departure first: hold its preliminary
   value unless a fixed short anchor forces a higher value (explicit review flag).
2. From 24 h onward take the prefix maximum of the lower bounds, then the
   upper concave hull in **linear duration / linear depth** coordinates. It
   is the pointwise least concave nondecreasing majorant of those knots.
   A nondecreasing concave function must bound the prefix maxima and every
   chord between them; this construction attains those bounds. The additional
   long-duration concavity is a design choice, not a BoM requirement.
   Piecewise linear segments may have slope discontinuities.
3. Interpolate a 12-hour candidate between the last eligible GSDM anchor and
   the 24-hour fit only when explicitly selected and source-qualified. HRS8
   (2003), §5.1, describes the usual 6–24 h bridge. A shorter available GSDM
   anchor requires case-specific qualification; no fabricated 6 h input.
4. Without GSDM, §2.5 explicitly permits backward extrapolation, illustrated
   in Test A (Fig 5.5). The optional candidate extends the first fitted
   long-duration segment to 12 h; refuse negative or decreasing values.
   There is no default extrapolation and no extrapolation with GSDM anchors.
   A separate provided policy records an explicitly referenced manual curve
   reading at 12 h, checks its monotone bounds, and leaves adoption separate.
   Prefer an engineer-reviewed curve reading when a provisional linear fit
   is not suitable.
5. Keep raw, adjusted, rounded preliminary, unrounded candidate and
   separately rounded candidate (nearest 10 mm, half-up) stages. Report
   departures greater than 10 mm before final rounding. Use exact rational
   chord calculations internally, with float output at the contract boundary.

The caller must supply references identifying the case and eligibility decision
(including why GSDM is absent where appropriate). These are explicit assertions,
not independently validated source qualifications. A 12 h policy requires its
own reference; an omitted 12 h has a diagnostic. Only standard long durations
24, 36, 48, 72, 96 and 120 h are accepted, starting at 24 h. Subsets are allowed;
case-specific duration completeness, zone/season compatibility and data readiness
remain the caller's responsibility. No interpolation API at other durations.
The 12 h temporal alternatives are separate #12 scope.

## API

`fit_duration_envelope` accepts tuples of common `DepthEstimate` records
(no existing candidate/adoption). Returned depths retain original fields. The
rounded tuple follows result duration order; it is not an adopted envelope.
`review_envelope` compares a complete proposed or published set of final depths
against the candidate constraints and records discrepancies without correcting
the input. `adopt_envelope` requires an explicit adoption reference and rejects
hard-constraint violations; it does not claim the reference was independently
authenticated. A 24 h deviation and >10 mm departures are review warnings.
`check_scenario_envelope` retains separately supplied scenario depths and flags
decreasing adjacent durations as errors. No automatic reconciliation, and no
scenario adoption API. #15 owns qualified climate factors, scenario identifiers
and reconciliation decisions.

## Validation and open gates

A desk comparison using the owner-held worksheet images (Figs 5.3 and 5.8)
was performed with an independent linear-programming formulation (SciPy HiGHS,
minimise the sum of long-duration nodes with the same hard bounds, 24 h
priority and decreasing segment slopes). Using the printed preliminary values,
the rounded long-duration candidate matches 16 of 17 published final values;
the sole mismatch is the winter 36 h source inconsistency. The provisional
rounded 12 h candidate differs from the printed final by +230 mm (A), -10 mm
(B annual) and +40 mm (B winter). These differences show why linear 12 h
estimation, particularly extrapolation, is not an accepted replacement for
an engineering curve. The exact envelope source blob at `66acf20` was then copied from GitHub
and verified by Git blob hash before running on Linux Python 3.13 with the
relevant common model definitions copied from main (not an installed wheel).
All three worksheet candidates matched the independent objective; the
published winter lower-bound violation was detected. The provided 12 h route
accepted each published 12 h reading within its monotone bounds. Another
100 deterministic (seed 11) generated six-node problems with random fixed
GSDM anchors matched independent SciPy LP solutions within 1e-9 mm.
This is bounded method validation, not scientific admission or a full
integrated installation check.
No worksheet table has been committed. Do not tune to these cases.


Synthetic controls exercise constraints, impossible fixed anchors, optional 12 h,
review/adoption, crossing/noncrossing scenarios and deterministic generated
monotone/concave majorants. No numerical publisher tables are included.

## Follow-up: working depth policy and 12-hour diagnostic comparison

The [working policy decision](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7253075667)
retains the implemented long-duration majorant and selects log-area
GTSMR input interpolation. Use current compatible integrated Toolkit and
authorised-local candidate resources. Run the standard-duration replay
without waiting for an automatic 12 h estimation policy. Keep the 12 h
omission default and explicitly referenced supplied-curve route. No
automatic engineering adoption.

A separate desk comparison on the existing worksheet examples (Figs 5.3
and 5.8) used the same fixed short anchors and long-duration majorant.
For each case, use the existing bridge's bracketing pair (last eligible
short anchor and 24 h, or first two long-duration nodes without GSDM).
For pair (t1, d1), (t2, d2), define w = log(12/t1)/log(t2/t1).
Compare semilog-duration depth d1 + (d2 - d1) * w and local power-law depth
d1 * exp(log(d2/d1) * w) with the implemented linear-duration fit.
Power-law comparison requires positive depths. This is a diagnostic
evaluation of the three cases, not a production algorithm or a source
prescription. Report nearest-10-mm half-up residuals (candidate minus
published final, mm); no worksheet node tables redistributed.

| Example | Linear duration | Semilog duration | Local power law |
| --- | ---: | ---: | ---: |
| A annual | +230 | +110 | +170 |
| B annual | -10 | +20 | +10 |
| B winter | +40 | -20 | +20 |

All three alternatives stayed within the case's monotone depth bounds on
these examples. Semilog duration reduces the maximum absolute residual
but is still 110 mm above the published A estimate. No extrapolator is
qualified by three hand-drawn examples, and a monotone interpolator does
not ensure safe extrapolation. Investigate curvature-constrained and
shape-preserving alternatives separately, with predeclared criteria,
additional independent cases and explicit outside-domain behavior.
Do not tune to these examples or change existing runtime policy on this
evidence.

For integrated diagnostic replay and subsequent engineering acceptance,
use the same September 2005 guidebook cases (Figs 5.3/5.5 and 5.8/5.10)
with the current compatible build and versioned authorised-local
resources. Record actual wheel/commit/hash and resource identities per
run. Reuse the existing preliminary arithmetic evidence;
the hand-drawn curve need not equal this numerical candidate. The documented winter 36 h published final below
preliminary (see #11 and #36) must be reported as a lower-bound violation, not
tuned away. Retain the BoM [erratum](https://www.bom.gov.au/water/designRainfalls/pmp/gtsmr_cd.shtml).
Independent review under #20 must qualify the objective, 24 h priority,
rounding, interpolation/extrapolation and any alternative policy before
engineering use. Integration with #8/#10 and the installed authorised resources
is separate. Do not admit source values or publish a release from this PR.

## Replaying installed cases

Run the verifier from an environment with a compatible Toolkit wheel and its GIS
extra installed. The profile pins, case inputs, and resulting report stay in
owner-local storage.

```sh
python -I scripts/verify_depth_envelope.py PINS_JSON PINS_SHA256 CASES_JSON CASES_SHA256 DATA_ROOT REPORT_JSON
```

The pins file contains a `profiles` list. Each entry gives an `index` path and
its `index_sha256`, plus the `archive` path. Paths are relative to the pins file.
The normal Toolkit installer checks the archive and manifest through the trusted
index and enforces the manifest's declared distribution compatibility.
The private case file is a JSON array using the verifier's `Case` fields. Use
published worksheet area and stage values, a verified polygon in the working CRS,
and independently bound native grid controls. Supply short-duration anchors only
where eligible and cite their origin. Figure 5.8 gives B annual's rounded GSDM
anchors. Reconstructing those depths from the DDA requires the original elevation
and terrain inputs as well.

The report retains per-duration comparisons for both worksheet and native
factors, all three 12 h alternatives, and the published-envelope diagnostics.
The verifier checks the omission and supplied-depth routes, fixed anchors, 24 h
priority, long-duration bounds, and monotonicity and concavity. Published
discrepancies appear in the report for review.

### Supplied short anchors

Both envelope entry points check each supplied GSDM anchor against the
engine's inclusive 900–21,600 second range, including manually transcribed
records. A valid duration does not establish geographic eligibility. Keep
the separate eligibility evidence, GSAM strict increase and GTSMR
nondecreasing review criteria.
