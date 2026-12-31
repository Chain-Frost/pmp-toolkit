# Install PMP Toolkit

Use Python 3.11–3.14, subject to dependency wheel availability for your
platform and Python version. Install the Toolkit in a fresh virtual environment.
Download the Hydrology Datapack separately from GitHub.

## Install from PyPI

Once the first [standard release on PyPI](https://pypi.org/project/pmp-toolkit/) is available, run

```sh
python -m pip install --upgrade "pmp-toolkit[gis,reports,models]"
python -m pip check
pmp-toolkit --version
```

Use `python -m pip install pmp-toolkit` for the base package. For a specific
engineering record, match the version and wheel hash against the GitHub
receipt using the procedure below. This also works while a PyPI upload is pending.

## Install the Toolkit wheel

1. Open the [latest standard Toolkit release](https://github.com/Chain-Frost/pmp-toolkit/releases/latest)
   and download its `.whl` asset. Match the release tag and the wheel's
   SHA-256 with the corresponding [publication receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1).
   Wait for the receipt if it is pending.
2. From the download directory, create a virtual environment and activate
   it for your shell.

   **Windows PowerShell**

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   **macOS or Linux (Bash or Zsh)**

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Use the verification and installation commands on the release page.
   The following shows the command pattern. Replace `TAG` and `WHEEL`
   with the exact release tag and downloaded filename. The SHA-256
   command works with the active Python environment on all three platforms.

   ```sh
   python -c "import hashlib, sys; print(hashlib.file_digest(open(sys.argv[1], 'rb'), 'sha256').hexdigest())" WHEEL
   gh release verify TAG --repo Chain-Frost/pmp-toolkit
   gh release verify-asset TAG WHEEL --repo Chain-Frost/pmp-toolkit
   ```

   Compare the printed SHA-256 before proceeding. Run the `gh` checks
   with GitHub CLI while connected. Resolve any verification failure
   before installing.

   ```sh
   python -m pip install "./WHEEL[gis,reports,models]"
   python -m pip check
   pmp-toolkit --version
   ```

Confirm the reported version matches the release tag. The example includes
`gis` for polygon and grid workflows, `reports` for editable Word reports,
and `models` for PyRORB/RORB export. Add `plots` for Matplotlib or `netcdf`
for native NetCDF reading or [experimental grid export](PMP10.md).

## Set up the Datapack

Download and verify the [single Hydrology Datapack v1.4.0 ZIP](DATAPACK.md#use-datapack-v140).
Extract it into an empty directory and run both data verification commands
from that directory with the Toolkit environment active. Use `project.json`
for the 27 baseline resources and `preburst.json` for the nine optional GSAM
pre-burst series. Open `pmp-gis.qgs` from the same directory for QGIS.

Continue with the [practical assessment guide](PRACTICAL_WORKFLOW.md).
For automatic GSAM complete storms, follow the
[pre-burst workflow](MODEL_EXPORTS.md#automatic-gsam-pre-burst) with both
registry selections and the required independent evidence.

## Upgrade

Verify and install the new wheel in a fresh environment. Keep the previous
wheel, dependency versions and hashes, and the data selections used in
existing assessments for replay. Run `pip check`, confirm the new Toolkit
version and verify the profiles you intend to use. Toolkit and Datapack
versions advance independently. Reuse a compatible, verified v1.4.0
extraction across Toolkit environments.

To move from the earlier separate data downloads to v1.4.0, extract the
complete ZIP into a new directory. Keep earlier configurations and data
roots intact for historical replay. Use the new extraction's configuration
files together with its own indices and registry.

## Offline installation

On a connected machine with the target operating system, CPU architecture and
Python version, download and verify the Toolkit wheel and the
[Datapack ZIP](DATAPACK.md#use-datapack-v140). Stage binary dependency wheels
using the same extras you will install. Replace `WHEEL` with the verified
wheel filename.

```sh
python -m pip download --only-binary=:all: --dest wheelhouse "./WHEEL[gis,reports,models]"
```

Record the resolved wheel filenames, versions and SHA-256 values. Transfer
the verified Toolkit wheel, the wheelhouse, the Datapack ZIP and the recorded
hashes to the target. Recheck the hashes after transfer. Create and activate
a fresh environment on the target, then install and check the wheel.

```sh
python -m pip install --no-index --find-links wheelhouse --only-binary=:all: "./WHEEL[gis,reports,models]"
python -m pip check
pmp-toolkit --version
```

Extract the Datapack and verify both selections using the
[data setup instructions](DATAPACK.md#use-datapack-v140). Assessments can run
offline with the installed dependencies and extracted prepared resources.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Wheel or ZIP SHA-256 differs from the publication receipt | Confirm the exact release and asset filename, then download it again and recheck the digest. |
| PowerShell blocks environment activation | Use `.venv\Scripts\python.exe -m pip` for package commands and `.venv\Scripts\pmp-toolkit.exe` for Toolkit commands. |
| `pmp-toolkit` is missing or reports a different version | Confirm the intended environment is active and run `python -m pip show pmp-toolkit`. Repeat the installation in that environment if needed. |
| pip cannot find a compatible dependency offline | Check the target Python version and architecture, the extras selected, and whether the wheelhouse contains a compatible binary for each dependency. |
| Data verification fails | Run verification from the complete extraction directory or supply the path to its configuration file. Check that its indices and `registry/` are still in their original relative locations. If integrity checks fail, verify the ZIP and extract into a fresh directory. |
| Baseline or pre-burst resources are missing | Check whether the failing command uses `project.json` for baseline or `preburst.json` for antecedent rainfall. For older configurations check the corresponding [historical profile instructions](DATAPACK.md#installation-and-replay). |
