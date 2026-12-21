# Release preparation and acceptance

The [central acceptance register (#20)](https://github.com/Chain-Frost/pmp-toolkit/issues/20)
is authoritative. This procedure does not itself allocate a release version,
admit data, publish a package or establish engineering fitness.

## Toolkit 0.1.1

Check [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1) for the
candidate status, main commit, distribution hashes and publication decision.
A version in the source tree does not establish publication.
Until the standard release is public, use the [published dev4 installation](#install-the-v2-preview-dev4)
for general use. Its [Linux workaround](PRACTICAL_WORKFLOW.md#1-select-data-once)
is unnecessary in this candidate.

This candidate adds [independent polygon batches and CSV summaries](CLI.md#independent-polygons-from-a-csv),
preserves complete assessment traces and corrects GSAM duration, source
and adoption checks. The former 0.1.0 acceptance does not authorise this build.

For an authorised candidate check use the wheel from the recorded CI build.
After publication obtain the same wheel from the immutable GitHub release.
Compare its SHA-256 with the independent receipt in #1 before installation.
For public downloads also run `gh release verify v0.1.1 --repo Chain-Frost/pmp-toolkit`
and `gh release verify-asset v0.1.1 pmp_toolkit-0.1.1-py3-none-any.whl --repo Chain-Frost/pmp-toolkit`.

In a fresh Python 3.11–3.14 virtual environment run

```sh
python -m pip install "./pmp_toolkit-0.1.1-py3-none-any.whl[gis,reports,models]"
python -m pip check
pmp-toolkit --version
```

Confirm 0.1.1 and install the [complete v1.2 profile](DATAPACK.md#install-datapack-v12).
The [projected coverage correction](https://github.com/Chain-Frost/pmp-toolkit/pull/88)
preserves the existing scientific limits. No new method or geographic domain
is qualified by this release.

## Toolkit dev4 and Hydrology Datapack v1.2

[Toolkit #84](https://github.com/Chain-Frost/pmp-toolkit/pull/84) added the
NetCDF support required to install the [complete profile](DATAPACK.md#install-datapack-v12).
The [release workflow](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/50571577484)
checks the main build on Windows Python 3.11 and 3.14. See the
[installation procedure](#install-the-v2-preview-dev4) for verification.
The 27 resources include PMP baseline, GSAM, ARR climate and WA design
rainfall data. Archive and index formats are v2.

## Historical published software and data (v1)

[Toolkit v0.1.0.dev3](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev3)
is an immutable software prerelease at `32d1befec34334531940f2c8f7991d72da5ff450`,
tree `48c5cfeaf91db088ec26ef4a487f00ecd98d9ba6`. The 172,370-byte wheel has SHA-256
`b507b0bf2d98feb65b2d083ec2fcadd5b714e0889a5dffe7d3674c6f3443c466`.
The [release closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439842748) records successful Windows Python 3.11/3.14 installed
acceptance with all seven public.3 profiles and 20 resources, and signed
release verification. The [exact installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962) records the separate public.4
GSAM/vectors pairing on Windows Python 3.11.16: two profiles, ten resources,
590 mm preliminary for the retained inland Victoria 24 h control, and
missing-eligibility refusal (exit 2, no result). The separate
[Datapack v0.1.0-public.4](https://github.com/Chain-Frost/pmp-datapack/releases/tag/v0.1.0-public.4) supplement was published and subsequently retired;
see the [verified publication receipt](https://github.com/Chain-Frost/pmp-toolkit/pull/82#issuecomment-7443640260) and [data guide](DATAPACK.md#gsam-supplement). Neither release nor a completed
calculation establishes engineering adoption.

## Historical baseline and scientific integration receipts

- [Toolkit v0.1.0.dev1](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev1): immutable software-only prerelease at
  `18148f454a55a5aa3db7353ac431597480efe0e3`, tree
  `61bc40c25a9a873a89c43ef874ee34c81606a424`. Bounded scientific and installed
  acceptance passed on Windows 3.11.16/3.14.6; see [#20 receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277336817)
  and [coordinator disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277935764).
- [Datapack v0.1.0-public.3](https://github.com/Chain-Frost/pmp-datapack/releases/tag/v0.1.0-public.3): immutable prerelease at
  `ef694013d6a346d6a424ed25d23b796a9a6060d6`, all 20 unchanged sealed dist.3
  payloads/seven profiles plus QGIS companion. [Final receipt](https://github.com/Chain-Frost/pmp-datapack/issues/11#issuecomment-7296341904);
  #3/#20/#28 and Datapack #11 closed. No remaining rights holdback for this
  admitted selection; consult each delivered notice. Do not rebuild or republish it.
- [Toolkit v0.1.0.dev2](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev2): immutable software-only prerelease, the bounded
  GSDM/GTSMR build at `35d67062505a41cfa4f380337b2399f9ab689dce`, tree
  `e18b7db426bcb5f1b348b472090b0b32a6158b85`.
  [Successful main CI](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/47105159021)
  and [retained build artifact 15720165001](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/47105159021/artifacts/15720165001);
  see the [integration receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7379215100)
  and [independent automated acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7380706919).
  Windows Python 3.11 and 3.14 installed public.3 acceptance passed. The exact
  main-push archive was independently downloaded and verified; the checked
  wheel and sdist agree across all 47 runtime package members. Automatic
  publication verified all four attachments against the original build and
  acceptance. See [publication](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7437302576) and
  [integration and attestation](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7437315453).
  This release predates ordinary GSAM; do not substitute a later dev2-labelled wheel.

  | Artifact | Bytes | SHA-256 |
  |---|---:|---|
  | Main build artifact ZIP | 293003 | `ab877dd2a7848caba2776e351cee92e85fa472616f30acd8ef94ae3962514de7` |
  | `pmp_toolkit-0.1.0.dev2-py3-none-any.whl` | 161363 | `7f01c3b6c3bd0aa6291b06f725db1d7402eedaee323ebd767245de2590dfeeda` |
  | `pmp_toolkit-0.1.0.dev2.tar.gz` | 133408 | `6e4a1961bcd9f1a48ba744bff4da52c6271ecf253ae762b11a25c9212263b5de` |
  | `build-receipt.json` | See checked ZIP | `559ad8abc84c19baa9328262274bf7ffebc6805837d79df604bcfc0210dd0239` |
  | `SHA256SUMS.txt` | See acceptance artifact | `7b8797403ded7cde1859147d8c0cacd5d8af951e2b8bf81db8f8236869890394` |

- **Ordinary GSAM integration leading to dev3.** Main integrated
  ordinary preliminary GSAM at `0c388460ecba593a82e8d4e572b4062c52e27bbd`,
  with [independent installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7381279248)
  using the two sealed `0.1.0-local.gsam.1` profiles. See the
  [PMP3 post-merge receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7387629064)
  and [qualification and limits](GSAM_QUALIFICATION.md). These historical
  distributions are not the published dev3 wheel identified above.
  Includes [WA transition #76](https://github.com/Chain-Frost/pmp-toolkit/pull/76)
  integrated at `3c21dd69bbfad1f1cd1b94f49947a631d912a6d7`, tree
  `06ae63ff29d2f3dd5b156033507278358db0cb92`. The [independent exact-head disposition](https://github.com/Chain-Frost/pmp-toolkit/pull/76#pullrequestreview-6203481851)
  and [owner-local installed receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7439157984)
  accept the bounded WA refusal and supported Coastal GTSMR calculation:
  1,327 mm raw, 612.7799893974006 mm adjusted, 610 mm preliminary at 24 h
  on the retained 100 km² control. Both GSAM-present/unqualified and
  GSAM-omitted variants return incomplete status 8, empty GSAM depths and
  no adopted depth. National ordinary GSAM coverage excludes the WA
  transition, including partial overlaps (uncertain, not eligible).
  Neither retained BoM guide supplies a real WA Inland GSAM numerical
  domain. The explicit route preserves separate pinned method contexts;
  no broader paired GSAM qualification or final engineering adoption.
  See [WA transition use](WA_TRANSITION.md).

  Ordinary GSAM is an explicit preliminary assessment within the reviewed
  regional area and duration bands, with independent eligibility evidence
  and explicit interpolation policy. It does not establish national
  automatic GSAM, final envelopes, 12-hour alternatives or engineering
  adoption. The automated seven-profile public.3 release acceptance covers
  the existing public baseline, not GSAM. The staged public.4 GSAM and
  vectors supplement passed [independent byte-level package review](https://github.com/Chain-Frost/pmp-datapack/pull/16#pullrequestreview-6203205140)
  and its admission record was integrated at Datapack `d1d13e047577b34b5daa844518942746e1d55348`.
  Exact dev3 wheel compatibility and separately authorised public
  distribution subsequently passed.
  See [GSAM supplement](DATAPACK.md#gsam-supplement).

## Install the v2 preview (dev4)

The [immutable dev4 release](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev4)
was built from `583e3117c5af4d691100be6d33a7522006d5293d`.
The [Windows acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7879305320)
and [publication receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7879309951)
identify the exact 172,621-byte wheel. The acceptance data was the v1.2 complete profile.
Use Python 3.11–3.14, subject to dependency compatibility.
Obtain the expected wheel SHA-256 from the independently recorded final
release receipt, not from the download itself. GitHub CLI users can also
run `gh release verify v0.1.0.dev4 --repo Chain-Frost/pmp-toolkit`.

In a clean project directory (PowerShell):

```powershell
$ErrorActionPreference = "Stop"
$expected = "804e727795e9381bc47efcdfe2f34cc7592b655644d402245b25f1afce94fe39"
$wheel = "pmp_toolkit-0.1.0.dev4-py3-none-any.whl"
$release = "https://github.com/Chain-Frost/pmp-toolkit/releases/download/v0.1.0.dev4"
Invoke-WebRequest -Uri "$release/$wheel" -OutFile $wheel
if ((Get-FileHash $wheel -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) {
    throw "Unexpected wheel digest"
}
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed" }
.\.venv\Scripts\Activate.ps1
python -m pip install ("./" + $wheel + "[gis,reports]")
if ($LASTEXITCODE -ne 0) { throw "Wheel installation failed" }
python -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency check failed" }
pmp-toolkit --version
if ($LASTEXITCODE -ne 0) { throw "Toolkit invocation failed" }
```

Confirm version 0.1.0.dev4. Add `plots` and `models` extras as needed.
On other systems use equivalent hash and environment commands. For offline
installation, stage compatible dependency wheels and use
`--no-index --find-links wheelhouse`. Retain exact dependency hashes.
Continue with the [v2 data selections](DATAPACK.md#install-datapack-v12); do not install v1 packs.

## Install the published preview

Historical dev3/v1 replay only; this procedure is not for dev4.

Use Python 3.11–3.14, subject to dependency compatibility. Obtain the exact
[published dev3 wheel](https://github.com/Chain-Frost/pmp-toolkit/releases/download/v0.1.0.dev3/pmp_toolkit-0.1.0.dev3-py3-none-any.whl)
from the immutable release, not a new source build or a PR artifact carrying
the same version. Compare the downloaded bytes with the independently
recorded digest in the [release closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439842748); do not derive the expected
digest from the download. The release also supplies the build receipt,
sdist and SHA256SUMS.txt. GitHub CLI users can additionally run
`gh release verify v0.1.0.dev3 --repo Chain-Frost/pmp-toolkit`.

Run the following in PowerShell in a new project directory (Windows):

```powershell
$ErrorActionPreference = "Stop"
$wheel = "pmp_toolkit-0.1.0.dev3-py3-none-any.whl"
$release = "https://github.com/Chain-Frost/pmp-toolkit/releases/download/v0.1.0.dev3"
Invoke-WebRequest -Uri "$release/$wheel" -OutFile $wheel
$expected = "b507b0bf2d98feb65b2d083ec2fcadd5b714e0889a5dffe7d3674c6f3443c466"
if ((Get-FileHash $wheel -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) {
    throw "Unexpected wheel digest"
}
python -m venv .venv
if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed" }
.\.venv\Scripts\Activate.ps1
python -m pip install "./${wheel}[gis,reports]"
if ($LASTEXITCODE -ne 0) { throw "Wheel installation failed" }
python -m pip check
if ($LASTEXITCODE -ne 0) { throw "Dependency check failed" }
pmp-toolkit --version
if ($LASTEXITCODE -ne 0) { throw "Toolkit invocation failed" }
```

Confirm the version is 0.1.0.dev3. On other operating systems use the
equivalent SHA-256 verification and virtual-environment activation;
if PowerShell script activation is disabled, use the Python and
`pmp-toolkit` executables in `.venv\Scripts` directly.
The base wheel needs jsonschema and packaging; `gis` enables polygon
and native-grid workflows, and `reports` enables editable DOCX output.
Use `./${wheel}[gis,reports,plots,models]` instead for the complete
optional plotting and model export dependencies. The `models` extra
uses canonical `pyrorb`; export-time checks require its supported API
and version at least 26.11.30.1. See [model exports](MODEL_EXPORTS.md).

For offline installation, stage compatible dependency wheels in advance
(for example with `pip download --only-binary=:all:` and the same extras)
and install using `--no-index --find-links wheelhouse` with the verified
local wheel. Retain the resolved dependency versions and hashes for exact
replay; dependencies from a current package index are not necessarily
identical to the historical acceptance environment.

Continue in the same project directory with
[public.3 prepared profiles](DATAPACK.md#install-public3) and, for ordinary
GSAM, the separate published [public.4 selection](DATAPACK.md#gsam-supplement).
Neither original BoM data nor source
repositories are required by calculations. Software publication does not
publish data.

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

Before any tag or asset publication, record the exact reviewed version,
source SHA/tree, successful CI and verified artifacts, compatible public
profiles, scientific disposition and item-specific rights under #20/#3/#28.
The immutable dev1, dev2 and dev3 previews remain unchanged. An authorised
protected merge of an unused development version selects it for automatic publication after successful main
CI and release acceptance. Confirm scope and independent review before
that merge. Record software publication, exact GSAM wheel/profile pairing
and public data availability separately under #1. PyPI and Datapack
publication remain separate owner decisions.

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
verification of a not-yet-built draft. PyPI remains disabled; establish
and independently review a fail-closed Trusted Publishing mechanism
before any PyPI upload. No credentials or publishing permissions are
introduced by the artifact retention step.

Publish only after all applicable gates pass. Corrections use a new
immutable version; preserve prior releases and replay identities.
Record final disposition in #1/#3/#20/#28. Site-specific engineering
adoption remains outside software/data release acceptance.

## Automated release-only acceptance (#73)

The [PMP release acceptance workflow](../.github/workflows/release-acceptance.yml)
uses an already checked main-push build, not a rebuild. Ordinary required CI
remains Windows Python 3.11 only. Run the release workflow from main with the
exact reviewed candidate commit, successful CI run ID and reviewed outer ZIP
SHA-256. For the initial dev2 candidate these are
`35d67062505a41cfa4f380337b2399f9ab689dce`, `47105159021` and
`ab877dd2a7848caba2776e351cee92e85fa472616f30acd8ef94ae3962514de7`.
Earlier dev2/dev3 acceptance used the archived public.3 pins. Current
acceptance uses the immutable Datapack v1.2 release and
`examples/hydrology-project.json`. The workflow checks the exact software
artifact and Datapack bundle, installs the complete profile and verifies
all 27 resources in fresh Windows 3.11 and 3.14 environments.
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

## Standard release rehearsal and owner decision (#89)

A merged standard version such as `0.1.1` selects the checked main build for
Windows installed acceptance. The automatic workflow skips the draft and
publication jobs. Its read-only candidate job independently retrieves the
original build and both acceptance receipts, matches the four files, checks
main and tag policy and writes the candidate identifiers to the run summary.
It creates no draft, tag or release. Existing development tags with the same
prefix are distinct versions.

Review [the checklist](RELEASE_READINESS.md) and record the scientific
disposition, independent review and exact owner decision in the release issue
and #1. Choose one publication route below. Both require the original build
and rehearsal artifacts to remain available. Neither publishes to PyPI or
writes to Datapack.

### Approval by protected PR for future candidates

Use this route only for a candidate rehearsed **after** the approval workflow
has been integrated. A repository comment alone cannot authorise a release.
The owner can use the authenticated GitHub integration without a workstation
or personal access token for the publisher.

1. Confirm explicit approval for the exact candidate, review the successful
   rehearsal summary and verify that its commit is still main. Require a
   successful main-push build and Windows acceptance. Check the original
   artifact identities and the supported scientific scope.
2. As the repository owner, branch from that commit in this repository.
   Add exactly one new file named
   `.github/standard-approvals/vMAJOR.MINOR.PATCH.json`. Use the exact
   version tag in the filename. Copy the five strings from the candidate
   summary, replacing every placeholder in the example below. Use the
   **acceptance ZIP** digest, not the wheel or main build archive digest.
3. Open the single-file PR as the owner, link its decision and independent
   review, and obtain the required checks. Compare every pin independently.
   **The owner squash merge instructs GitHub to publish.** Do not merge an
   example. Do not update the branch onto another revision for approval.
   If main moved, stop and review the new candidate and its evidence.
4. Monitor main CI and the [automatic workflow](../.github/workflows/auto-publish.yml).
   Its read-only selector checks the owner-authored and owner-merged PR, the
   single parent and file addition, the successful earlier rehearsal and the
   approved artifacts. The standard write job repeats those checks. The tag
   and distributions belong to the original **parent** candidate. The
   approval merge must remain the tip of main through publication. Do not
   edit, recycle or remove earlier approval records.

```json
{
  "candidate_sha": "<40 lowercase hex digits>",
  "build_run": "<main CI run ID>",
  "acceptance_run": "<successful automatic rehearsal run ID>",
  "acceptance_sha256": "<64 lowercase hex digits>",
  "confirm_tag": "vMAJOR.MINOR.PATCH"
}
```

### Approval by fresh owner dispatch

For a still-current candidate without a merged record, the owner can use the
[standard release workflow](../.github/workflows/standard-release.yml).
Select main and copy the same five inputs from the successful candidate
summary. Dispatch means publish those bytes. Never dispatch for testing.
Use a fresh owner dispatch for this route. A rerun cannot grant approval.

### Verification and recovery

The publisher stages a standard GitHub release and verifies all four assets
before publication. It then verifies the immutable tag, metadata, downloads
and signed release and asset attestations. Record the run and public URL in
the release issue and #1.

If interrupted, inspect the release and run summary first. For a merged
approval record, the owner may retry the failed automatic job on the same
unchanged approval commit. For the dispatch route, use a fresh owner dispatch
with the same still-current pins. Either route can resume a complete matching
draft or verify an already published release. A partial or changed draft,
moved main, expired artifact, stale digest or conflicting tag requires
investigation. Never overwrite a draft or move a tag. If verification fails
after publication, check the public state before retrying. Run the offline
fixtures with `python .github/scripts/test_standard_release.py`.

## Automatic Toolkit development publication (#77)

The [automatic publication workflow](../.github/workflows/auto-publish.yml)
runs after successful main-push PMP CI for a merged PR. It ignores PR
runs, superseded main CI and already published versions. It does not
rebuild software or request another manual release dispatch.

The first publication reuses the existing accepted dev2 draft and the
exact historical acceptance artifact pinned in the
[bootstrap record](../.github/release-bootstrap.json). That candidate
remains the original source commit, not the newer automation merge.
Subsequent unused development version metadata in `pyproject.toml`
selects the exact successful main build, runs the existing release-only
Windows 3.11/3.14 acceptance and stages its draft automatically.
Same-version merges do not replace published artifacts. Use a new
package version when releasing changed distribution bytes.

The write job verifies the acceptance artifact digest, matching
candidate and installed receipts, exact staged assets and tag target.
It publishes the existing draft, verifies the resulting immutable
prerelease and exact tag, re-downloads all four assets and records their
identities under #1. Keep repository immutable releases enabled; the
workflow cannot change repository settings. A failed publication must
be investigated and retried for the same accepted candidate, never
substituted with a later same-version build. The existing dev1, dev2 and
public.3 releases remain unchanged.

No PyPI publishing, data publication or private evidence access is
introduced. Site-specific engineering adoption remains separate.
