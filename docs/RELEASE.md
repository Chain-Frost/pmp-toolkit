# Release preparation and acceptance

The [central acceptance register (#20)](https://github.com/Chain-Frost/pmp-toolkit/issues/20)
is authoritative. This procedure does not itself allocate a release version,
admit data, publish a package or establish engineering fitness.

## Published baseline and current candidate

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
- Selected unpublished software candidate: **0.1.0.dev2**, the bounded
  GSDM/GTSMR build at `35d67062505a41cfa4f380337b2399f9ab689dce`, tree
  `e18b7db426bcb5f1b348b472090b0b32a6158b85`.
  [Successful main CI](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/47105159021)
  and [retained build artifact 15720165001](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/47105159021/artifacts/15720165001);
  see the [integration receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7379215100)
  and [independent automated acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7380706919).
  Windows Python 3.11 and 3.14 installed public.3 acceptance passed. The exact
  main-push archive was independently downloaded and verified; the checked
  wheel and sdist agree across all 47 runtime package members. Retain the
  original artifact before its 2 January 2027 expiry; do not rebuild it.

  | Artifact | Bytes | SHA-256 |
  |---|---:|---|
  | Main build artifact ZIP | 293003 | `ab877dd2a7848caba2776e351cee92e85fa472616f30acd8ef94ae3962514de7` |
  | `pmp_toolkit-0.1.0.dev2-py3-none-any.whl` | 161363 | `7f01c3b6c3bd0aa6291b06f725db1d7402eedaee323ebd767245de2590dfeeda` |
  | `pmp_toolkit-0.1.0.dev2.tar.gz` | 133408 | `6e4a1961bcd9f1a48ba744bff4da52c6271ecf253ae762b11a25c9212263b5de` |
  | `build-receipt.json` | See checked ZIP | `559ad8abc84c19baa9328262274bf7ffebc6805837d79df604bcfc0210dd0239` |
  | `SHA256SUMS.txt` | See acceptance artifact | `7b8797403ded7cde1859147d8c0cacd5d8af951e2b8bf81db8f8236869890394` |

- Main has subsequently integrated ordinary preliminary GSAM for separately
  authorised-local use. See the [PMP3 post-merge receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7387629064)
  for Toolkit `0c388460ecba593a82e8d4e572b4062c52e27bbd` and Datapack
  `6cfd9b77afa994aaf8951bb5d8732b84b89b579a`. The later documentation
  reconciliation is tracked in #75. These newer builds may retain the
  dev2 version label, but have different distribution identities and must
  not be substituted for the selected bounded dev2 release. See
  [current capability status](STATUS.md). The new GSAM resources are not
  part of public.3.


## Install the published preview

Download [the wheel](https://github.com/Chain-Frost/pmp-toolkit/releases/download/v0.1.0.dev1/pmp_toolkit-0.1.0.dev1-py3-none-any.whl)
and verify its SHA-256 against the [independently recorded acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277336817):
`94d7a52af3c5183af3edb9a53a84c3ee925474e94cd4d782332b04970dd0b09e`.
For example, in PowerShell:

```powershell
$wheel = "pmp_toolkit-0.1.0.dev1-py3-none-any.whl"
$expected = "94d7a52af3c5183af3edb9a53a84c3ee925474e94cd4d782332b04970dd0b09e"
if ((Get-FileHash $wheel -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) {
    throw "Unexpected wheel digest"
}
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install "./${wheel}[gis,reports,plots]"
pmp-toolkit --version
```

Use an appropriate Python 3.11–3.14 interpreter for the virtual environment.
The base wheel needs jsonschema and packaging; GIS, Word reports, plots and
model exports are optional extras. Prepare compatible dependency wheels in
advance for an offline installation (see [Contributing](../CONTRIBUTING.md));
use pip's `--no-index --find-links wheelhouse` with the verified wheel.
The published wheel predates the canonical `pyrorb` namespace change.
For current model-export interoperability use the checked current-main wheel
with the `models` extra in a separate environment, not an in-place same-version
upgrade. Current source declares bare `pyrorb` and rejects unsupported APIs
or versions below 26.11.30.1 at export time. See [model exports](MODEL_EXPORTS.md).

Install [public.3 prepared profiles](DATAPACK.md#install-public3) independently;
normal calculation is offline. No Datapack checkout or source conversions.
The same procedure applies to a compatible checked candidate, provided the
wheel identity and profile compatibility are verified.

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
No new Datapack release is required for a software-only version increment.

## Publication checklist

Before any tag or asset publication, record the exact reviewed version,
source SHA/tree, successful CI and verified artifacts, compatible public
profiles, scientific disposition and item-specific rights under #20/#3/#28.
The development candidate is `0.1.0.dev2`; the existing immutable dev1
preview remains unchanged. The reviewed Toolkit automatic publisher may
publish new development versions after successful main CI and release
acceptance. PyPI and Datapack publication remain separate owner decisions.

Keep the existing main and tag immutability rulesets (Toolkit 28281478,
28392533; Datapack 28281882, 28281885, 28281884) and immutable releases.
For Toolkit automation, disable the separate owner-only tag-creation
ruleset 28392532 once through an authorised administration path. Confirm
immutable releases remain enabled in repository settings. Do not remove
or bypass tag immutability or branch protections. Datapack governance
is unchanged.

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

## Automated release-only acceptance (#73)

The [PMP release acceptance workflow](../.github/workflows/release-acceptance.yml)
uses an already checked main-push build, not a rebuild. Ordinary required CI
remains Windows Python 3.11 only. Run the release workflow from main with the
exact reviewed candidate commit, successful CI run ID and reviewed outer ZIP
SHA-256. For the initial dev2 candidate these are
`35d67062505a41cfa4f380337b2399f9ab689dce`, `47105159021` and
`ab877dd2a7848caba2776e351cee92e85fa472616f30acd8ef94ae3962514de7`.
The candidate's configuration must match the reviewed public.3 pins.
The workflow verifies the exact artifact, installs all seven immutable
profiles and checks 20 resources in fresh Windows 3.11 and 3.14 environments.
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

The narrowly path-filtered PR trigger validates changes to release
acceptance against the exact base-main build, with read-only permissions.
It never stages or publishes a release. The existing manual main
dispatch remains available for a specifically pinned acceptance or draft
staging run; it does not publish.

## Automatic Toolkit publication (#77)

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
substituted with a later same-version build. The existing dev1 and
public.3 releases remain unchanged.

No PyPI publishing, data publication or private evidence access is
introduced. Site-specific engineering adoption remains separate.
