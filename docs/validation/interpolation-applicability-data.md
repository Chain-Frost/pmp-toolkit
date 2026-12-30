# Interpolation, applicability and prepared data evidence

Use these method-specific checks with the
[engineering calculation standard](https://github.com/Chain-Frost/ryan-tools/blob/main/docs/ENGINEERING_CALCULATION_STANDARD.md#verification-evidence).
Evidence levels describe individual claims. Review project applicability and
adoption separately.

## GTSMR depth-area interpolation

BoM, *Guidebook to the Estimation of Probable Maximum Precipitation:
Generalised Tropical Storm Method* (September 2005), §2.2 and Appendix C,
describe reading curves or extracting workbook values. The
[GTSMR method record](../GTSMR.md#prepared-numerical-contract-proposal-for-246)
identifies the companion plot axis, numerical comparison and owner
decision. Working log-area is a reviewed implementation choice.
The pinned table declares this policy, exact-only or the explicit
linear-area alternative. The decode path requires a policy and evidence
locator. Choosing an alternative requires a table with that declared
policy. Exact source nodes are preserved. Missing adjacent depths,
unsupported durations and off-axis areas are refused.

V2, [depth-area tests](../../tests/test_gtsmr.py)
(`test_interpolation_axes_differ_at_same_area`). At 10 km² between 1
and 100 km², a change of one decade within the two-decade span gives a
half weighting under log-area. Between 200 and 100 mm the result is
150 mm. On a linear axis the same point is 9/99 of the span and gives
200 − 100/11 mm. The comparison uses an absolute 1e-12 mm tolerance
and zero relative tolerance for binary64 arithmetic. The source
bracket is identical under both policies. See `test_log_area_and_exact_samples`
for node preservation and exact-only refusal, and
`test_missing_samples_and_increase` for refusal to bridge a missing node
and preservation of a genuine source increase.

The V1/V2 [installed synthetic profile control](../../tests/test_gtsmr_registry.py)
(`test_gda94_split_profile_replay`) ties results to the selected table,
seasonal EPW, DAF and TAF resources and their pack identities. With the
fixture's effective factor of 0.5, the 150 mm raw value gives 75 mm
unrounded and 80 mm under the documented upward halfway rule.
The unrounded comparisons use the maximum of 1e-12 mm and 1e-6 times
the reference magnitude. The discrete rounded value, exact-only failure
and CRS mismatch refusal are checked separately. The
[worked-example disposition](numerical-dispositions.md) retains the
source residuals. The bounded independent release review is recorded in
[#20](https://github.com/Chain-Frost/pmp-toolkit/issues/20).

## GSDM automatic duration eligibility and uncertainty

BoM, *The Estimation of Probable Maximum Precipitation in Australia:
Generalised Short-Duration Method* (June 2003), §4.1 and Figure 2, are
the source for the geographic duration lines. The
[applicability record](../APPLICABILITY.md#qualification-record-schema-1)
describes the exact rule binding and the provisional distance convention.
Without qualified intermediate evidence, the automatic rule keeps
the three-hour floor. A valid manual maximum may constrain a case
further. The installed policy's boundary screen is a conservative
convention recorded in the qualification resource, not a measured
publisher position error. The rule applies its declared metre uncertainty
to the catchment. Equality with the region boundary screen is uncertain.
Incomplete source coverage, overlaps and unavailable rule resources
retain their own states.

V2, [duration rule tests](../../tests/test_bom_rules.py)
(`test_intermediate_uncertainty_widens_analytical_bounds`).
A 6 m × 8 m rectangle has a 10 m diagonal and sits 40 m and 54 m
from two parallel limits. At 2 m input uncertainty the proposed lower
fraction is 38/(38 + 66) and the upper is 52/(52 + 52). Applied to
the three-hour span starting at 10,800 s, the bounds are about
14,746.154 s and exactly 16,200 s. The test evaluates exact integer
duration classifications on either side. Widening the uncertainty
changes a previously applicable duration and a previously excluded
duration to uncertain. At an uncertainty of 40 m, the polygon
touches the inclusive boundary screen and remains uncertain.
This check covers the algorithm under synthetic geometry and assigns
no geographic qualification.

V1, `test_unqualified_and_incompatible` and
`test_installed_qualification_without_sidecar` in the same file
exercise digest binding, missing evidence, the three-hour floor and
a refused longer-duration partition. The real three-to-six-hour
qualification, alternative boundary estimates and held native
controls remain with [#54](https://github.com/Chain-Frost/pmp-toolkit/issues/54).

## Prepared data transformations and consumer checks

Datapack owns original source identifiers, notices, preparation and
immutable release membership. Use the
[admission and provenance register](https://github.com/Chain-Frost/hydrology-datapack/blob/b99ee3c5d423d440d048caefbd3effca01bb5afc/docs/PROVENANCE.md)
and the exact [published package receipt](https://github.com/Chain-Frost/hydrology-datapack/blob/b99ee3c5d423d440d048caefbd3effca01bb5afc/docs/CONSOLIDATED_RELEASE.md#published-complete-zip-v140).
Select and verify the prepared profile explicitly with the
[Toolkit installation checks](../DATAPACK.md#use-datapack-v140). There
is no automatic release upgrade or datum substitution.

| Transformation | Evidence and consumer boundary |
| --- | --- |
| BoM ASCII grids to Float64 TIFF and GDA94 metadata assignment | The [Datapack preparation record](https://github.com/Chain-Frost/hydrology-datapack/blob/b99ee3c5d423d440d048caefbd3effca01bb5afc/docs/REFERENCE_PREPARATION.md#adopted-crs--assign-only) specifies the independent decoded values, masks and registration comparison (V2, exact) and the unresolved source datum. The installed Toolkit control above covers profile, source-CRS and native-centre selection. In the [native registry tests](../../tests/test_gtsmr_registry.py), `test_no_point_refusal` and `test_nodata_refusal` exercise missing support. No fill or resampling enters this route. |
| ARR v4.2 rates and projections to prepared JSON | The [Datapack scenario ledger](https://github.com/Chain-Frost/hydrology-datapack/blob/b99ee3c5d423d440d048caefbd3effca01bb5afc/docs/SCENARIO_PREPARATION.md#reproduce-the-independently-compared-arr-candidates) records original and output digests, independent cell comparisons and published example replay (V2/V3). The [scenario calculation record](../CLIMATE_SEASONAL.md) distinguishes warming and rate bounds. The caller must select the rate bound and warming basis. An unlisted duration is refused unless the caller supplies an explicit development-only approximation with evidence. [Scenario tests](../../tests/test_climate_seasonal.py) `test_explicit_log_duration_approximation` and `test_gate_and_double_application` preserve the source brackets and refuse unsupported application. |
| WA 2016 depth packing in NetCDF | The [release receipt](https://github.com/Chain-Frost/hydrology-datapack/blob/b99ee3c5d423d440d048caefbd3effca01bb5afc/docs/CONSOLIDATED_RELEASE.md#published-complete-zip-v140) links the exact published grid and extraction comparison. The [Toolkit registry tests](../../tests/test_data_registry.py) `test_verified_netcdf_transport` checks exact transported bytes and required CRS (V1). The [Hydrology acceptance profile](https://github.com/Chain-Frost/ryan-hydrology/blob/96cf42b999f713db8e8acd494841dfdfba525054/AGENTS.md#published-wa-rainfall-acceptance-profile) owns decoding and checks point and polygon depths. Preserve its event tokens, zeroes, missingness and source digest for handoff. |
