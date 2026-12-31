# Release readiness

Use the [current installation instructions](RELEASE.md#current-standard-release),
[workflow checks](WORKFLOW_REGRESSION.md) and [numerical review](validation/numerical-dispositions.md).
Check the [latest standard release](https://github.com/Chain-Frost/pmp-toolkit/releases/latest)
against its `SHA256SUMS.txt` asset and the matching successful
[publication workflow](https://github.com/Chain-Frost/pmp-toolkit/actions/workflows/auto-publish.yml).
The verified [v0.1.7 checkpoint](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-8149117588)
passed installed acceptance on Windows Python 3.11 and 3.14 with the 27-resource baseline.
Automatic GSAM complete storms use both profiles in the
[v1.4.0 complete ZIP](DATAPACK.md#use-datapack-v140).
See the [published pair replay](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-8155445581).
Gross export requires independent longer-duration evidence.

## Native GSDM polygons

When an EPSG:4283 polygon touches a native EPW centre, replay previous
GSDM estimates from the original source. Compare the [geometry, centre count,
factor and depth](validation/numerical-dispositions.md) on the same data.
The synthetic one-hour control retains four centres and gives 140 mm
preliminary. No general rainfall correction applies.

## Native GTSMR polygons

The PMP8 correction preserves an EPSG:4283 source polygon when sampling
native GTSMR grids. Earlier releases could move a boundary across a cell
centre when projecting to equal area and back. Recheck affected assessments
from the original source geometry and compare EPW, DAF and TAF centre counts.
In the synthetic boundary regression the corrected count is four instead of
three and the preliminary estimate changes from 110 to 100 mm. This example
gives no general correction factor. Area still uses EPSG:9473. Saving a
reprojected polygon can change its edges and cannot recover the original.

## Historical 0.1.1 readiness

[0.1.1 passed publication verification](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7904094948).
For subsequent [automatic releases](RELEASE.md#automatic-standard-releases), the owner merge authorises GitHub publication after successful CI and installed acceptance.

The [release criteria](PROGRAMME_HISTORY.md#first-standard-release-011) apply to the exact candidate. The [dev4 Windows acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7879305320) and [installed Linux controls](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7879375977) establish the baseline. Record the final decision and the evidence for each row in [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1).

| Area | Evidence to retain | Required for the candidate |
|---|---|---|
| GIS applicability | [#86](https://github.com/Chain-Frost/pmp-toolkit/issues/86) documents the Linux coastal containment failure with pyproj 3.8.0 and the working 3.7.2 comparison. | Reproduce 251.0204068767 mm adjusted and 250 mm preliminary for the constructed GSDM control within existing tolerances. Missing EAF must return exit 8. Check real exclusions, shared edges and WA transition limits without expanding coverage. |
| Rainfall controls | The [scientific register](VERIFICATION.md) retains published discrepancies and original tolerances. The manual GSAM unit-factor control gives 620 mm preliminary. The separate native control gives 590 mm. | Replay supported GSDM, GTSMR and ordinary preliminary GSAM cases on the [complete v1.2 profile](DATAPACK.md#install-datapack-v12). Verify missing-evidence refusals and preserve blocked WA Inland GSAM alongside eligible Coastal GTSMR. |
| Engineering outputs | [Worked examples](PRACTICAL_WORKFLOW.md) and [export contracts](MODEL_EXPORTS.md) define the inputs and gross rainfall outputs. | Record polygon identity, manual inputs, clocks and IDs. Reopen DOCX, GIS, STM and TUFLOW outputs. Check raw and normalised spatial volumes separately and reconcile interval sums with the independent parent target. |
| Distribution | [Dev4](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev4) verified the v2 installer with 27 resources. | Pin source, wheel, sdist, dependencies and data hashes. Check imports, API and CLI on Python 3.11–3.14. Verify the exact installed wheel offline on Windows 3.11 and 3.14. |
| Publication | The [release process](RELEASE.md) protects immutable tags and checks the four release files. | Independently review the standard-release path, record owner approval and verify the exact tag, release type and public downloads. Check the two PyPI hashes against the GitHub receipt. Data publication remains separate. |

## Scope limits

Retain the three-hour automatic GSDM floor, conservative 5 km boundary screen and explicit terrain inputs. Preserve the [documented discrepancies](STATUS.md) for Sorell and GTSMR examples A and B. Keep GSAM eligibility evidence mandatory and exclude unqualified transition, envelope, anchor and 12-hour alternatives. DEM automation, geographic extensions beyond current evidence and specialist domains remain deferred. Use the [GSAM pre-burst profile](DATAPACK.md#current-profiles) for supported historical annual cases. [Rare-AEP interpolation](RARE_RAINFALL.md) remains experimental. A software release does not establish site-specific adoption or PMF.
