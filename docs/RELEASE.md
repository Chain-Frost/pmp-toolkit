# Release preparation and acceptance

The [central acceptance register (#20)](https://github.com/Chain-Frost/pmp-toolkit/issues/20)
is authoritative. This procedure does not itself allocate a release version,
admit data, publish a package or establish engineering fitness.

## Accepted baseline and retained evidence

The software baseline is Toolkit `0e5d23a02018610be1a1d8fc3641e1760d2fd764`, tree
`ac68945f39ba95e983147a27acac2da2ae87e969`, with [main CI 5/5](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46343498266)
and [independent review](https://github.com/Chain-Frost/pmp-toolkit/pull/55#issuecomment-7267380243).
Datapack main `ef694013d6a346d6a424ed25d23b796a9a6060d6`
passed [main CI](https://github.com/Chain-Frost/pmp-datapack/actions/runs/46341870613).
The actual owner-local transport tooling remains
`485f58d04c64ad50803baf58268a0d14c1c7742a`.
The [owner authorised proceeding with a bounded release](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7267420871);
the normal qualification and source-specific rights gates remain mandatory.

The existing immutable `0.1.0-local.dist.3` has 20 resources/seven profiles,
with the 19 dist.2 payloads unchanged.
Use the [dist.3 receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/28#issuecomment-7266857466)
and [exact integrated handoff](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7267401108).
Do not rebuild donor assets, repeat Word/QGIS or historical numerical
campaigns, or move restricted inputs into public Git or hosted CI.

## Obtain a checked software distribution

The ordinary read-only CI workflow retains the checked wheel, sdist and a
build receipt from the Windows Python 3.11 quality/wheel lane as a short-lived
Actions artifact. It does not upload private data, dependency wheels,
logs or secrets, create Git tags, upload to PyPI or publish a release.
Only the public source distribution members already checked by
`scripts/smoke_wheel.py` are retained, plus the receipt.

1. Select the successful **main push** run for the exact intended revision.
   Check the applicable main CI and exact-head independent review. A PR artifact
   records the actual checkout (normally a synthetic merge commit); do not
   treat it as a main release artifact.
2. Download its `pmp-software-<commit>-<attempt>` artifact. Verify
   `build-receipt.json`: checkout commit/tree, run ID/attempt, Python,
   archive filenames, sizes and SHA-256. The wheelhouse identities describe
   the downloaded offline wheel set; the isolated build and installation
   logs remain evidence of the actual build and resolved dependencies.
3. Verify the inner wheel/sdist SHA-256 values, not just the outer GitHub
   artifact ZIP digest. Preserve the receipt and exact artifacts before
   retention expires (30 days). Do not infer byte-identical rebuilding
   from source-tree equality. No new artifact is claimed for the earlier
   accepted main run, which predates this retention step.
4. Use that exact wheel with the accepted prepared profiles for the focused
   installed acceptance, or use the already retained identical-tree
   owner-local wheel following the prior handoff. Where a documentation
   or build change produces a different distribution, record the new
   identity and compare package members; requalify the affected gate.
   Reuse earlier evidence where its identities and scope still apply.

## Outstanding local-data gates

- Independently compare the exact original/revised applicability JSON,
  bound manifest and provenance in #25. The 5 km screen is a conservative
  project review distance, not measured positional accuracy; retain the
  three-hour automatic GSDM floor and exact coverage/area/season limits.
- Complete the [single bounded installed replay](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7267401108):
  eligible short and long cases, representative geographic refusal,
  normalized unequal-area TAF independent parent target, one supported
  scenario, canonical report/machine results and RORB/TUFLOW consumption;
  nonclosing raw design route must refuse. Preserve existing discrepancies.
- For public data, make a separate immutable rights-admitted version, not
  a renamed owner-local dist.3. Exclude climate-projection unless its
  specific terms are cleared; at most 19 resources in six profiles if
  every remaining resource is admitted. Use the existing Datapack
  [distribution acceptance procedure](https://github.com/Chain-Frost/pmp-datapack/blob/ef694013d6a346d6a424ed25d23b796a9a6060d6/docs/DISTRIBUTION_ACCEPTANCE.md)
  and verify actual delivered notices, source links, transformation records
  and archive/index identities. No original archives or private fixtures.

## Publication checklist

Before any tag or asset publication, record the exact reviewed version,
source SHA/tree, successful CI and verified artifacts, compatible public
profiles, scientific disposition and item-specific rights under #20/#3/#28.
The current development version remains `0.1.0.dev1`; this procedure does
not select the release number or change the package metadata.

Check repository rulesets and immutable-release settings through an
authorised administration path. Toolkit's main ruleset is not tag
protection. Use the already established Datapack model as the reference:
separate `refs/tags/v*` creation restriction with narrowly scoped owner
authority, and immutable version tags (no update/deletion/non-fast-forward
or bypass). Datapack rulesets 28281885 and 28281884 were verified active
at the baseline; re-read both repositories before publication. Do not
bypass branch or tag protections.

The authorised release custodian prepares a draft release for the exact
admitted revision, attaches only the verified assets and independent
checksum inventory, re-downloads and verifies the draft attachments, and
records the release-specific disposition before publication. Follow the
[Datapack governance sequence](https://github.com/Chain-Frost/pmp-datapack/blob/ef694013d6a346d6a424ed25d23b796a9a6060d6/docs/DISTRIBUTION.md).
The existing owner approval is not a blanket publisher licence or a
verification of a not-yet-built draft. PyPI remains disabled; establish
and independently review a fail-closed Trusted Publishing mechanism
before any PyPI upload. No credentials or publishing permissions are
introduced by the artifact retention step.

Publish only after all applicable gates pass. Corrections use a new
immutable version; preserve prior releases and replay identities.
Record final disposition in #1/#3/#20/#28. Site-specific engineering
adoption remains outside software/data release acceptance.
