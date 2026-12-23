# Longer-duration PMP consistency

The [BoM GSAM Guidebook (2006)](https://www.bom.gov.au/water/designRainfalls/pmp/gsam_cd.shtml)
§4.3, printed p. 16, and [Minty and Meighen, HRS6](https://www.bom.gov.au/water/designRainfalls/document/hrs6.pdf#page=37)
§4.6, printed p. 32, give the example of a 24 h PMP burst plus the preceding
12 h of rainfall. Their combined depth must be **less than** the 36 h PMP.
BoM scaled the design distributions during development. The check leaves
the burst, pre-burst and any explicit dry interval unchanged.

## Inputs and scope

Use a `CompleteStorm` with a verified parent burst target. Supply independently
established longer-duration `ParentGrossTarget` values and a reference documenting
why they are comparable. The caller specifies any additional durations and
establishes that the catchment, physical support, method, zone, season, scenario,
depth stage and adjustment basis are compatible. The function checks event ID,
depth kind and parent area for agreement. A reference identifies the evidence
but cannot establish its scientific validity.

For a custom pre-burst, supply the required duration scope explicitly. A storm
composed by the HRS6 adapter retains its pre-burst method. Every consistency
check of that event also includes the standard GSAM durations longer than
the burst and contained within the storm. For example, a 24 h burst following
33 h of antecedent rainfall requires both 36 h and 48 h limits. Supplying
only the 48 h limit leaves a hold for the missing 36 h comparison, including
when reconstructing the check independently of the design workflow.

For a **synthetic** historical event named `event` over 4 km², take 33 h of
rainfall in successive 3 h increments of 1, 2, 1, 2, 1, 2, 1, 1, 2, 3, 4 mm
followed immediately by two 12 h increments of 300 mm each. Given this
`storm`, the check is

```python
from pmp_toolkit.rainfall.consistency import check_storm_consistency
from pmp_toolkit.rainfall.model_exports import ParentGrossTarget

hour = 3600
result = check_storm_consistency(
    storm,
    limits=(
        ParentGrossTarget("event", "historical", "36 h receipt", 36 * hour, 4, 611),
        ParentGrossTarget("event", "historical", "48 h receipt", 48 * hour, 4, 618),
    ),
    required_durations_seconds=(36 * hour, 48 * hour),
    basis_reference="Synthetic historical profile for the same catchment",
)
gross = result.require_pass()
```

The last 12 h of pre-burst contribute 10 mm and the last 24 h contribute
16 mm. The peaks are 610 and 616 mm, leaving 1 and 2 mm of headroom.
The 620 mm storm total would give the wrong comparison for both durations.

## Window calculation

Each entry in `result.checks` retains the window ending at burst completion
(`ending`) and the largest rolling window (`peak`). Testing every window is
an additional conservative toolkit safeguard. A pre-burst peak can shift
the critical window earlier. Times are seconds from the complete storm origin.

The calculation integrates each original interval's gross volume and divides by
1,000 times the total physical area in km² to obtain mean depth in mm. It
assumes uniform intensity within each interval, equivalent to a piecewise linear
cumulative rainfall curve. This assumption determines partial interval depths.
It supplies no evidence of finer scale intensity. For a fixed duration, the
moving total varies linearly between crossings of source boundaries by either
endpoint. Evaluating both sets of crossings therefore covers the continuous
clock, including nonuniform intervals, without resampling. Exact ties retain
the earliest window.

## Reading the result

Durations must be unique within each input and exceed the burst duration.
All supplied and required durations are checked in ascending order. The signed
`margin_mm` equals the limit minus the peak, or is absent for a missing limit.

| Status | Interpretation |
| --- | --- |
| `missing_limit` | The observed rainfall is retained without a comparison depth. |
| `exceeded` | Any positive excess fails, including for a partial record. |
| `at_limit` | Equality or a shortfall within the gross arithmetic closure tolerance (relative 1e-12, absolute zero) fails. |
| `incomplete_window` | The record is shorter than the duration and cannot demonstrate compliance. |
| `below_limit` | A full window is available and its maximum is strictly below the limit outside tolerance. |

If `fully_observed` is false, both windows span only the available record.
Nonnegative rainfall makes its depth a lower bound and its margin an upper
bound. No dry padding is inferred. Missing limits, exceedance and equality
take precedence over the incomplete status.

Following GSAM Guidebook §2.5(ii) and the toolkit's envelope review, the
burst target and supplied limits must increase strictly with duration.
`declining_durations_seconds` and `equal_depth_durations_seconds` record
violations without replacing individual results. This conservative condition
also applies to custom checks. `passed` requires at least one check, a
strictly increasing profile and
only `below_limit` outcomes. `require_pass()` returns the unchanged gross
storm on success and raises `ValueError` otherwise. Success covers only the
durations tested. It does not confer scientific qualification or engineering
adoption, or estimate a flood.

## Reporting the decision

Pass the `StormConsistency` result above or the `DesignStorm` returned by
`generate_design_storm` to `model_export_report_data`. This works even
when export is held. Use the original result for the export decision.
For example, migrate a complete-storm report from
`model_export_report_data(result.storm.gross_storm)` to the following.

```python
import json

from pmp_toolkit.model_reporting import model_export_report_data

report = model_export_report_data(result)
record = json.loads(report.manifest_json)
assert record["schema_version"] == 2
print(record["evidence"]["longer_duration_verification"])
for row in record["duration_checks"]:
    print(row["duration_seconds"], row["status"], row["margin_mm"])
```

The v2 `model_export_report` manifest keeps parent-volume verification
separate from the longer-duration decision. The Word appendix
(`report.appendix`) and JSON give the comparison basis, required durations,
limits, observed ending and peak windows, signed margins and profile
violations. The component spatial receipts preserve any separate
normalisation and climate factors.

| Complete event input | `longer_duration_verification` | `use` | `duration_checks` |
| --- | --- | --- | --- |
| All required checks passed | `passed` | `design_candidate` | Results in duration order |
| Failed, incomplete or missing comparison | `held` | `held` | Results, or an empty list when no durations were checked |
| Detached complete `GrossStorm` | `not_recorded` | `diagnostic_only` | `null` |

A v1 report cannot establish longer-duration compliance. Retain the
original checked event or repeat its comparison with the same evidence.
A standalone burst with a verified parent can still be a design candidate
without an antecedent comparison. Every case requires engineering review.
