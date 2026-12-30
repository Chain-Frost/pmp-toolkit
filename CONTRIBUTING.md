# Contributing

See [governance](docs/GOVERNANCE.md), [source admission](docs/SOURCES.md), [roadmap](docs/ROADMAP.md) and [verification](docs/VERIFICATION.md). Use a scoped issue and focused branch. Keep implementation and independent verification distinct. Use Python 3.11-compatible modern typing, Ruff, strict Pyright and pytest. State supported domains, source citations and precision, tests run and limitations. Keep restricted reference material, proprietary project data and credentials outside public Git and CI. Obtain owner authorisation and pass the applicable checks before publishing or merging.

## Local checks

Routine PR and main CI uses one Windows Python 3.11 job for source quality, the full test suite and the clean installed-wheel checks. Python 3.11–3.14 remains the supported target, subject to dependency compatibility. Additional platform or interpreter checks are targeted to material changes rather than run as a standing matrix.

In a fresh virtual environment, run the following commands from the repository root. Use a fresh build output directory for each interpreter.

```sh
python -m pip install --upgrade "pip>=25.1"
python -m pip install --group dev -e .
python -m ruff check .
python -m ruff format --check .
python -X utf8 -m numpydoc lint --config . src/pmp_toolkit/core/units.py src/pmp_toolkit/methods/gsam.py src/pmp_toolkit/methods/gsdm/dda.py src/pmp_toolkit/methods/gsdm/engine.py src/pmp_toolkit/methods/gtsmr.py src/pmp_toolkit/workflow.py
python -m pyright
python -m pytest --durations=30 --durations-min=0.1
python -m build --outdir build/verification
python -m pip download --only-binary=:all: --dest wheelhouse "jsonschema[format-nongpl]>=4.23,<5" "packaging>=24.2,<27" "ryan-core>=26.12.29.27" pyrorb "python-docx>=1.2,<2"
python scripts/smoke_wheel.py build/verification --wheelhouse wheelhouse
```

The wheel check inspects both distributions and installs the wheel offline in a fresh environment. The installed CLI provides help and version information. Track proposed request, result and provenance contracts in [#4](https://github.com/Chain-Frost/pmp-toolkit/issues/4).

Source and editable installations carry the checkout identity at build time.
Reinstall after switching branches or changing tracked files.
See [development versions](docs/RELEASE.md#development-build-identity).

## Datapack development checkout

The optional Datapack Git submodule allows both repositories to be browsed in one IDE workspace while keeping their histories, CI, dependencies and release policies independent.

```sh
git submodule update --init vendor/hydrology-datapack
```

In VS Code, the Git source control view can discover the initialized child repository; if needed, add `vendor/hydrology-datapack` as a workspace folder. A normal submodule checkout pins a detached HEAD. Create or switch to an appropriate Datapack branch before editing it, then commit/push and review those changes in Datapack. Advance the Toolkit gitlink in a separate reviewed Toolkit commit after the intended Datapack commit is available remotely. Do not blindly update to remote HEAD.

Toolkit quality checks, distributions and calculations do not require the submodule to be initialized. Run Datapack checks separately, using its own documented environment. See [the Datapack guide](docs/DATAPACK.md) for the exact relationship between the checkout and installed resources.

## Reference resource changes

Use the [prepared resource specification](docs/DATA_RESOURCES.md), [attribution requirements](docs/DATA_NOTICES.md) and [datapack work package #28](https://github.com/Chain-Frost/pmp-toolkit/issues/28). Canonical resource preparation and verification belong to the separate Datapack project. Do not manually edit or maintain duplicate library copies of admitted datasets; changes require source-backed provenance, explicit data version and independent verification. Original source formats and conversion tools must not be runtime dependencies. Keep all unadmitted material out of public Git, CI, distribution archives and release assets.

## Python docstrings

Use NumPy-style docstrings for public APIs and scientific calculations. Start
with a short summary. Describe inputs under `Parameters`, outputs under
`Returns` and actionable failures under `Raises`. State units, permitted ranges,
array order and missing-data behaviour where relevant. Keep straightforward
helpers and record types brief.

Use `Notes` for assumptions, interpolation, rounding and applicability limits.
Identify the manual edition and section or equation under `References` where
available. Distinguish raw, adjusted, preliminary and adopted rainfall. Keep
unresolved discrepancies visible. Use small offline `Examples` with synthetic
inputs or reviewed public controls.

The development-only numpydoc pilot checks the six modules listed above.
It checks public docstring presence, section names and order (GL06–08), parameter completeness and
formatting (PR01–10), Returns completeness and formatting (RT01–05), a Yields
section for generators detected by the static checker (YD01), and descriptions
for any See Also entries (SA02–04). RT01 applies to functions with a value
return. The static checks can miss generated constructor arguments and nested
yields. For result records, use Attributes to explain fields with engineering
meaning. Verify units, applicability, rounding and evidence against the
implementation and its independent controls.

The usual pytest command also collects doctests from the package. Use
explicit tolerances for approximate values and keep numerical qualification
in the regression suite.

Ruff checks public docstring presence and NumPy formatting in the package.
Reviewers check scientific meaning, units and references. Run examples with
`python -m pytest --doctest-modules src/pmp_toolkit` in the development environment.

## Test coverage

Pull request CI runs the lightweight units, input validation and core contract tests first and stops at the first failure on every attempt. Main CI and local pytest runs keep the default order and report all failures.

Run `python -m coverage run --branch --source=src/pmp_toolkit -m pytest` in the development environment,
then `python -m coverage report -m`. CI instruments the existing pytest run once.
The job summary shows missing statements and branches. Download `pytest-coverage`
for HTML and XML. Separate interpreters, including clean wheel probes, are outside this measurement.

Review new untested branches against the most recent successful main run. Prioritise
numerical boundaries, refusal paths and independent expected values. Start with advisory
targets of 90% statements and 80% branches overall, 95% and 90% for scientific kernels.
Establish a stable Windows baseline before enforcing a floor. Preserve independent
engineering evidence and never change tolerances to improve a coverage score.
