# Release history and replay instructions

Use [installation](INSTALL.md) for new projects. The versions, commands and gates below apply only to the named historical builds.

## Toolkit 0.1.1

[v0.1.1](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.1) is the first immutable standard release.
See its [verified receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7904094948).
For newer versions use the [latest release](https://github.com/Chain-Frost/pmp-toolkit/releases/latest)
and the matching hashes on [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1).
Substitute that version throughout the example below.

This release adds [independent polygon batches and CSV summaries](CLI.md#independent-polygons-from-a-csv),
preserves complete assessment traces and corrects GSAM duration, source
and adoption checks. The former 0.1.0 acceptance does not authorise this build.

Download the wheel from the immutable GitHub release.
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

## Linux workaround for dev4 only

For the published dev4 wheel on Linux Python 3.12, use the tested pyproj 3.7.2
wheel (PROJ 9.5.1) in the project environment. With pyproj 3.8.0
(PROJ 9.8.1) the coastal rule failed containment validation before the
GSDM control ran. See [issue #86](https://github.com/Chain-Frost/pmp-toolkit/issues/86).
Toolkit 0.1.1 and source builds with the fix retain projected regions that already pass the
containment check. The workaround below applies only to the affected wheel.

```sh
python -m pip install --only-binary=:all: "pyproj==3.7.2"
python -m pip check
```
