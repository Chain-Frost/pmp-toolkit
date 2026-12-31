# Release preparation and acceptance

The [central acceptance register (#20)](https://github.com/Chain-Frost/pmp-toolkit/issues/20)
is authoritative. This procedure does not itself allocate a release version,
admit data, publish a package or establish engineering fitness.

## Current standard release

Open the [latest standard release](https://github.com/Chain-Frost/pmp-toolkit/releases/latest).
The publisher generates the wheel link and verification and installation
commands from the accepted version. Match the tag and SHA-256 with the
release's `SHA256SUMS.txt` asset before installing. Check the successful
[publication workflow](https://github.com/Chain-Frost/pmp-toolkit/actions/workflows/auto-publish.yml)
for that commit if verification is pending.
Use the [v1.4.0 complete ZIP](DATAPACK.md#use-datapack-v140) for data.
See [installation and upgrades](INSTALL.md) for user instructions.
The remaining sections are for maintainers. See [release history](RELEASE_HISTORY.md)
for earlier wheels, preview installation commands and scientific receipts.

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
4. Use that exact wheel with the accepted prepared profiles in the automated
   release-only acceptance below. The bounded public.3 regression no longer
   requires a separate owner-local installation. Where a documentation or
   build change produces a different distribution, record the new identity
   and compare package members; requalify only the affected gate.
   Reuse earlier evidence where its identities and scope still apply.

## Remaining candidate gates

The previous local-data scientific and public-admission gates have passed
for the published bounded selection. Do not repeat the historical campaigns
or re-open their completed issues. Preserve the accepted 5 km project screen
(unknown source positional error), three-hour automatic GSDM floor, supported
area/season/duration limits, known discrepancies and review-required outputs.
For the next software build, independently review the affected changes,
verify exact wheel/sdist identities, package contents, dependency compatibility
and applicable installed checks, and record the new candidate under #1.
Use targeted real-project workflow evidence from PMP2-G where available;
site-specific adoption is not blanket software certification. #54 and #19
are separate extension tracks, not a gate for bounded GSDM/GTSMR release.

Toolkit and Datapack release versions advance independently. Public.3 was
checked with 0.1.0.dev1; its manifest's `toolkit_versions` list retains that
test history. Current Toolkit validates the supported index/manifest schema,
resource schema/format and method-specific decoder instead of requiring an
exact software version match. Reuse unchanged profiles without editing their
manifests or rebuilding assets. Confirm the current wheel's compatibility in
routine installed checks and retain exact versions/hashes in assessment evidence.
An unchanged compatible transport does not require a new data release for
a software-only increment. The v2 cutover requires the new pinned data
selections.

## Publication checklist

Review scope, scientific limits and rights before merging. The protected owner
merge authorises the [automatic standard release](#automatic-standard-releases).
GitHub Actions records the build, installed acceptance and publication evidence
on #1. Datapack publication remains separate.

Keep the existing main and tag immutability rulesets (Toolkit 28281478,
28392533; Datapack 28281882, 28281885, 28281884) and immutable releases.
For Toolkit automation, the separate owner-only tag-creation ruleset
28392532 was disabled through an authorised administration path for #77.
Confirm immutable releases remain enabled in repository settings. Do not remove
or bypass tag immutability or branch protections. Datapack governance
is unchanged.

For development versions the Toolkit automatic publisher stages and verifies the draft for the exact
accepted main build as described below. The authorised Datapack release
custodian separately prepares and verifies data assets and records the
data-specific disposition before owner-authorised publication. Follow the
[Datapack governance sequence](https://github.com/Chain-Frost/pmp-datapack/blob/ef694013d6a346d6a424ed25d23b796a9a6060d6/docs/DISTRIBUTION.md).
The existing owner approval is not a blanket publisher licence or a
verification of a not-yet-built draft. Development previews remain on GitHub. No credentials or publishing permissions are
introduced by the artifact retention step.

Publish only after all applicable gates pass. Corrections use a new
immutable version; preserve prior releases and replay identities.
Record final disposition in #1/#3/#20/#28. Site-specific engineering
adoption remains outside software/data release acceptance.

## Automated release-only acceptance (#73)

The [PMP release acceptance workflow](../.github/workflows/release-acceptance.yml)
uses an already checked main-push build, not a rebuild. Ordinary required CI
remains Windows Python 3.11 only. For an optional diagnostic replay, run the workflow from main with the
exact reviewed candidate commit, successful CI run ID and reviewed outer ZIP
SHA-256. For the initial dev2 candidate these are
`35d67062505a41cfa4f380337b2399f9ab689dce`, `47105159021` and
`ab877dd2a7848caba2776e351cee92e85fa472616f30acd8ef94ae3962514de7`.
Earlier dev2/dev3 acceptance used the archived public.3 pins. Current
acceptance extracts the pinned [Datapack v1.4.0 ZIP](DATAPACK.md#use-datapack-v140)
and verifies the 27 baseline resources through `project.json` and nine pre-burst
resources through `preburst.json` in fresh Windows 3.11 and 3.14 environments.
The installed wheel must reproduce the GTSMR and GSAM exact-node controls
and the separate hypothetical Coastal complete storm, including its missing-limit
refusal and reopened RORB and TUFLOW files.
Dependency wheels are staged from the package index, then installed offline
with a recorded installation report and wheel hashes; they are not asserted
to be byte-identical to the earlier owner-local wheelhouses.

A fixed invented inland WA GDA94 polygon is a transport regression control,
not a real engineering catchment. Independently project its fixed vertices
into EPSG:9473, sample enclosed native EPW centres, interpolate the published
one-hour DDA curve in log-area and apply unit EAF and EPW/104.5 once. Compare
area (relative 1e-10), raw/adjusted depth (absolute 1e-9 mm), preliminary
rounding, applicable/computed/review-required state and missing-input refusal.
The existing scientific and real-project evidence carries forward; no
historical private test inputs, new scientific qualification or adoption.

Release-only acceptance runs from main through the automatic publisher or
manual main dispatch. Ordinary PR CI does not publish or depend on
unpublished v2 data.

## Development build identity

The [build version helper](../.github/scripts/build_version.py) uses the same
Perth calendar calculation for development installs and CI. A source build or
editable install adds `+g<12-hex-commit>` and, for a modified checkout,
`.dirty`. A feature branch can have a different date from its eventual
squash merge. Only the stamped main build determines the published version.
A shallow checkout reports `0+g<commit>.shallow` with a dirty
suffix when applicable. Unavailable Git provenance gives `0+unknown`.
Reinstall after changing an editable checkout because the metadata describes
installation time. Use a verified release wheel for an engineering record.

An unpacked sdist retains its recorded version without consulting a parent
repository. The installed package and CLI read local distribution metadata.
They do not need Git. CI stamps a clean release number before building in
a disposable checkout. Never stamp a working source installation.

## Automatic standard releases

An owner merge into protected main is the publication decision. The
[automatic publisher](../.github/workflows/auto-publish.yml) follows successful
main-push PMP CI. No version edit, approval file, tag, dispatch or second
confirmation is needed. To opt out, apply the `skip-release` PR label before
merge or include `[skip release]` in the final merge message.

1. With `.github/release-base` set to `calendar`, CI uses the Perth date of
   the checked commit and the next daily revision (`YY.M.D.N`). The commit
   time keeps the build and publisher consistent over midnight. The allocator
   advances beyond all calendar tags and reuses the tag on a released commit.
   Fetch full history and tags before reproducing a build. Legacy releases
   and explicit development previews retain their original identities.
2. In a full clean checkout, `python .github/scripts/release_publish.py stamp`
   reproduces the CI version in the working copy of pyproject.toml before the
   wheel and sdist are built. CI records the version and the original commit
   and tree. Only main-push artifacts qualify for publication.
3. The selector checks the latest main tip, PR and tag protections. Hosted
   Windows 3.11 and 3.14 acceptance uses that exact build. The write job
   rechecks the owner merge, opt-out, main, both ZIP digests and receipts.
4. The publisher verifies the staged assets, publishes the immutable standard
   release, checks the direct tag and all four public downloads and verifies
   GitHub attestations. It records the GitHub receipt in the Actions job summary;
   the immutable release retains the build receipt and checksums. No issue comment is posted.
5. The separate `pypi` job downloads only the accepted wheel and source archive,
   checks both SHA-256 values and the main tip, and publishes using OIDC.
   It checks the public PyPI version, filenames, hashes and withdrawal status.
   The GitHub receipt alone confirms only GitHub publication.

### PyPI publisher setup and recovery

Register a pending publisher once at [PyPI](https://pypi.org/manage/account/publishing/)
for project `pmp-toolkit`, owner `Chain-Frost`, repository `pmp-toolkit`,
workflow `auto-publish.yml` and environment `pypi`. Only the upload job can
request an identity token. It runs without a checkout or long-lived token.

If registration or upload fails, correct the cause and rerun the failed
job while the accepted commit remains current. Already uploaded files are
skipped on retry and both hashes must still match. Investigate any mismatch
before releasing a new version. Never replace an existing distribution.
If main has advanced, use the next accepted merge. Manual GitHub recovery
and preview jobs do not upload to PyPI.

After creating a draft, the publisher allows up to 60 seconds of waiting
between release-list reads if the tag is absent. It creates the draft once.
A conflicting identity, duplicate, incomplete upload or API error stops the job.
If interrupted, inspect the run and release before retrying the failed job.
Only a matching complete draft on unchanged main can be resumed. Never move a
tag or overwrite a draft. An already published version is skipped by selection.
The owner dispatch workflow remains available for recovery with exact verified
pins. It checks the successful Windows job for the exact acceptance ZIP
attempt, even if a subsequent publication step failed or was cancelled.
Run `python .github/scripts/test_standard_release.py` for offline checks.

## Automatic Toolkit development publication (#77)

The [automatic publication workflow](../.github/workflows/auto-publish.yml)
runs after successful main-push PMP CI for a merged PR. It ignores PR
runs, superseded main CI and already published versions. It does not
rebuild software or request another manual release dispatch.

The [dev2 bootstrap record](../.github/release-bootstrap.json) is historical.
No draft or approval file selects an earlier build. Recovery uses the
owner dispatch with the exact acceptance pins described above.
An unused development version selects the successful main build,
runs the existing release-only
Windows 3.11/3.14 acceptance and stages its draft automatically.
Same-version merges do not replace published artifacts. Use a new
package version when releasing changed distribution bytes.

The write job verifies the acceptance artifact digest, matching
candidate and installed receipts, exact staged assets and tag target.
It publishes the existing draft, verifies the resulting immutable
prerelease and exact tag, re-downloads all four assets and records their
identities in the Actions job summary. Keep repository immutable releases enabled; the
workflow cannot change repository settings. A failed publication must
be investigated and retried for the same accepted candidate, never
substituted with a later same-version build. The existing dev1, dev2 and
public.3 releases remain unchanged.

Data publication and private evidence access remain separate. Site-specific engineering adoption remains separate.
