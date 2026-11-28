# Contributing

See [governance](docs/GOVERNANCE.md), [source admission](docs/SOURCES.md), [roadmap](docs/ROADMAP.md) and [verification](docs/VERIFICATION.md). Use a scoped issue and focused branch. Keep implementation and independent verification distinct. Use Python 3.11-compatible modern typing, Ruff, strict Pyright and pytest. State supported domains, source citations and precision, tests run and limitations. Keep restricted reference material, proprietary project data and credentials outside public Git and CI. Obtain owner authorisation and pass the applicable checks before publishing or merging.

## Local checks

In a fresh virtual environment with Python 3.11–3.14, run the following commands from the repository root. Use a fresh build output directory for each interpreter.

```sh
python -m pip install --upgrade "pip>=25.1"
python -m pip install --group dev -e .
python -m ruff check .
python -m ruff format --check .
python -m pyright
python -m pytest
python -m build --outdir build/verification
python scripts/smoke_wheel.py build/verification
```

The wheel check inspects both distributions and installs the wheel offline in a fresh environment. The installed CLI provides help and version information. Track proposed request, result and provenance contracts in [#4](https://github.com/Chain-Frost/pmp-toolkit/issues/4).

## Reference resource changes

Use the [prepared resource specification](docs/DATA_RESOURCES.md), [attribution requirements](docs/DATA_NOTICES.md) and [datapack work package #28](https://github.com/Chain-Frost/pmp-toolkit/issues/28). Canonical resource preparation and verification belong to the proposed separate datapack project. Do not manually edit or maintain duplicate library copies of admitted datasets; changes require source-backed provenance, explicit data version and independent verification. Original source formats and conversion tools must not be runtime dependencies. Keep all unadmitted material out of public Git, CI, distribution archives and release assets.
