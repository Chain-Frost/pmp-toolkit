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
- Current main checkpoint (3 December 2026): Toolkit `1cfa7a9465709c11464b83ff8415cf9dbcfb66ba`, tree
  `7a8a77e966be4975b10d6f1637cf9e6ab70cba05`, [successful Windows 3.11 main CI](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46913478583) and
  [retained checked artifact](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46913478583/artifacts/15623571998) (outer archive SHA-256
  `56d359a908cc3311141fb7812ddaa4c94f148ca298dad6e90213ccd6f3e37b6e`,
  expires 1 January 2027 unless retained separately); Datapack
  `ed04ed96e2691bb3900bd2549b25ee532fee6119`, [CI](https://github.com/Chain-Frost/pmp-datapack/actions/runs/46913479345).
  The current checked build includes #59's canonical PyRORB namespace correction
  and #61's CI/test changes. It is not the already published dev1 wheel.
  Its historical distribution metadata reports 0.1.0.dev1. Do not overwrite
  the immutable tag or misidentify the two different builds. The next development
  preview candidate is 0.1.0.dev2; the prepared profile assets remain unchanged.

  The retained main-push artifact was downloaded and independently rehashed;
  its build receipt identifies the source, tree and Windows 3.11.9 run above.
  All 47 package members match between the wheel and sdist. The exact identities
  below apply to this checkpoint, not later PR or final integration artifacts.

  | Artifact | Bytes | SHA-256 |
  |---|---:|---|
  | `pmp_toolkit-0.1.0.dev1-py3-none-any.whl` | 159390 | `99993c2869ab52375244fa77f7302a764da1d9ad33afd114ddfd5d15df0b1ce3` |
  | `pmp_toolkit-0.1.0.dev1.tar.gz` | 131254 | `afdff1c913f8d34f2bfb0f1ee5e8891f6e6c3940c3bf74470689cfd12b4bad4b` |
  | `build-receipt.json` | 5153 | `b1ac103783d4d8e22f53c8957434b4d6c845ccb8c8fbfbe7ad13351c14b382d7` |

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
4. Use that exact wheel with the accepted prepared profiles for the focused
   installed acceptance, or use the already retained identical-tree
   owner-local wheel following the prior handoff. Where a documentation
   or build change produces a different distribution, record the new
   identity and compare package members; requalify the affected gate.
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
preview remains unchanged. Publication of any new version requires owner approval.

Check repository rulesets and immutable-release settings through an
authorised administration path. Both repositories have active main and tag rulesets (Toolkit 28281478,
28392532, 28392533; Datapack 28281882, 28281885, 28281884). The owner
previously enabled immutable releases in both repositories. Re-read the
actual settings and tag safeguards before any new publication. Require
owner-only version-tag creation and immutable tags with no update/deletion
or bypass. Do not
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

The narrowly path-filtered PR trigger validates changes to the release
automation on the exact base-main build with read-only permissions. It never
stages a release. A successful main dispatch retains the four exact staged
files, per-interpreter receipts and data/build identities for 90 days.
When requested, the separate main-dispatch draft job creates only a draft
development prerelease, downloads the attachments again and verifies their
identities. It refuses to replace an existing release or tag. It cannot
publish, change tag protections or upload to PyPI. The owner must still
review the receipts, immutable-release settings and protected-tag target
before publication. The main-dispatch job records the passing acceptance and,
when requested, verified unpublished draft under #1 automatically.
Site-specific private acceptance remains separate.
