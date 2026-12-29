# Runtime data providers (WP04)

The Toolkit installs prepared profiles using the paired Hydrology Datapack v2 index and manifest schemas.
The wheel ships the same transport schemas as the canonical Datapack builder. Each scientific resource
retains its own payload schema. The validator, installer and synthetic fixture derive from the Datapack
reference code under the Sustainable Use License 1.0. Installation uses local files and a reviewed index hash.

## Selection, trust and installation

The caller supplies an independently trusted index SHA-256 (for example a reviewed project pin)
and the local detached index. A checksum obtained only from the same untrusted download does not
establish authenticity. The trusted index pins version, profile, archive name, length, archive hash
and manifest hash. `install_pack` validates the archive, supported envelope schema, member allowlist,
portable paths, source notices, verification and rights records, and payload byte hashes, stages into
a unique directory on the destination filesystem and publishes by rename. Existing verified identical
installations may be reused; conflicting identities are refused. Exact index bytes are retained as
`installed-index.json`. The externally trusted index digest is required again at replay; the retained
index may be used with that digest. The manifest's `toolkit_versions` list records tested
software versions; the running distribution need not be listed. Resource access still requires the
supported payload schema, format and method decoder. Choose current software/data releases
independently, then retain exact input identities for replay. The owner-controlled root must not be writable by untrusted
processes. Hashes and regular-file checks are not a defence against an adversary able to race file
opens in an actively modified root; immutable snapshots are the supported storage model.

```python
from pathlib import Path
from pmp_toolkit.data.config import data_root
from pmp_toolkit.data.contract import TrustedIndex
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet

root = data_root(Path("/explicit/project/datapacks"))
trusted = TrustedIndex(Path("hydrology-datapack-1.0.0-core.index.json"), trusted_index_sha256)
install_pack(trusted, Path("hydrology-datapack-1.0.0-core.zip"), root)
registry = Registry(root, trusted)
selection = RegistrySet.open_selected(root, (trusted,), requested=(registry.pack,))
```

Use the actual reviewed digest and pack name; the example contains a placeholder variable and does
not represent an available scientific release. Root precedence: explicit path > configured project
root > absolute `PMP_TOOLKIT_DATA_DIR` > Windows LocalAppData / macOS Application Support / Linux
XDG_DATA_HOME or ~/.local/share, subdirectory pmp-toolkit/datapacks. Relative project paths should
be resolved by the configuration owner. Roots are never merged. Requests override configured pins,
and no selection is unavailable. Single-version composition of explicitly selected profiles only.
Any duplicate resource across selected profiles requires an explicit pack choice, even if content
is identical. No implicit dependency resolution or download.

`Registry.reference` projects the validated WP02 pack/resource identities. `metadata`, `source`,
`notice`, `distribution` and `verify` support status, evidence and reporting. Synthetic packs must be
explicitly enabled and are for infrastructure tests only. Rights records and source verification
evidence in trusted manifests do not themselves prove the underlying legal/scientific decisions.
Authorised-local data must stay in the authorised local environment. Neither an assessment request
nor a manifest checksum alone admits an unqualified dataset.

## Resource providers

- `Registry.json_lookup(resource_id, schema, validate)`: requires the exact payload schema ID
  and a caller-supplied schema-specific validator/decoder. No guessed columns, extrapolation or
  implicit interpolation. JSON floating tokens parse to finite binary64, integers to Python
  integers; payload-specific constraints remain with the reviewed decoder.
- `read_vector(registry, id, schema, fields=(...))`: reads the declared GeoPackage layer and CRS,
  returns GDAL WKB, stable feature IDs and requested attribute tuples in requested field order.
  Validates supported geometry and field types, refuses missing/implicitly promoted attributes.
  This is a prepared-resource reader, not the user catchment reader in WP03.
- `native_point_mean(registry, id, schema, wkt=..., crs=...)`: requires valid 2D polygon/multipolygon
  in the raster CRS. Reads bounded windows of the native single-band north-up GeoTIFF and selects
  centres with polygon-point intersection, including exact boundary centres (including hole
  boundaries); excludes hole interiors. This boundary convention is provisional pending source review.
  Rejects partial extent, zero centres, selected NoData or nonfinite values, scaled/offset bands,
  unsupported numeric types and CRS mismatch. No reprojection, interpolation, resampling, physical
  area weighting, fractional cells or centroid substitution. Uses float64 conversion and fsum;
  float32 storage is not asserted lossless at source precision. Returns resource reference, grid
  shape/affine/dtype, CRS, selected and valid counts, mask/NoData metadata, geometry WKB digest
  and bounds, coverage and named aggregation. A coverage refusal carries counts when selection
  was possible. Engine #8 applies the divisor; provider is method-independent.

Install `pmp-toolkit[gis]` for optional spatial dependencies, aligned with WP03's extra.
Installed pack verification hashes all listed files. Each grouped read verifies the profile
before and after I/O. GTSMR and GSAM group their native factor grids by profile and retain
an independent centre selection and coverage check for every grid. Only GTSMR requires
identical grid alignment across the factors. The TAF distribution opens one raster for
the parent and all subareas, sampling each footprint independently. Shared boundary
centres retain their original accounting.

`Registry.source_records` retrieves each distinct source and notice once for a selection.
The CLI still includes the complete applicable provenance in each resource record. It checks
individual notice digests and verifies the whole profile again before returning the records.
No cached verification is reused across calls. No authoritative BoM payload or data pack is included.

## Verification

`python -m pip install --group dev -e .`, `python -m ruff check .`,
`python -m ruff format --check .`, `python -m pyright`, `python -m pytest`.
Build wheel/sdist and prefetch dependencies explicitly for the clean offline installation:

```sh
python -m build
python -m pip download --only-binary=:all: --dest wheelhouse "jsonschema[format-nongpl]>=4.23,<5" "packaging>=24.2,<27" "ryan-core>=26.12.29.27" pyrorb "python-docx>=1.2,<2"
python scripts/smoke_wheel.py dist --wheelhouse wheelhouse
```

The smoke script installs the wheel and its dependencies without an index, runs from an isolated
temporary directory, and exercises the fictional pack installer, JSON access, source notice and
WP02 codecs. It does not require the original source files or Datapack checkout. Run spatial
fixture tests under the GIS extra separately. #16 owns the user-facing CLI commands and project
configuration parsing; use the above API without introducing another installer or selection policy.
Native BoM centre and value precision acceptance remains contingent on independently reviewed
#27 data and #20 verification; no scientific acceptance or source admission is claimed.

## Historical authorised-local compatibility candidate and replay

Toolkit `0.1.0.dev1` is the initial **software compatibility candidate** for
the separately reviewed Datapack `spatial` and `vectors` profiles. It is not
a scientific release or a blanket admission of prepared resources.
The foundation version `0.0.0.dev0` remains synthetic-only. Synthetic fixtures
record a tested distribution version and require explicit opt-in as before.

For authorised-local replay, use an exact reviewed Toolkit commit, not a mutable
branch or a version string alone. In the authorised environment, build the wheel
from that commit, retain the exact wheel and record the full commit SHA, wheel
filename and SHA-256, installed Toolkit version, dependency/environment receipt,
Datapack preparation commit, trusted index SHA-256 and pack/profile/manifest
identities. Verify the wheel in a clean environment; `toolkit_versions` records historical tested
versions and must not require a manifest rewrite for a software upgrade. For example, after checking out the
reviewed commit:

```sh
git rev-parse HEAD
python -m build
python -c "import hashlib; from pathlib import Path; p, = Path('dist').glob('*.whl'); print(p.name, hashlib.sha256(p.read_bytes()).hexdigest())"
```

Use a clean output directory and keep the wheel and receipt together; rebuilding
a different commit under the same development version does not establish
compatibility. Numerical profiles require the corresponding reviewed method
decoder and a separately recorded compatible build; this initial candidate
does not qualify GSDM or GTSMR numerical results. Keep prepared data and private
verification evidence local. Source-specific rights, centre-boundary
conventions, actual BoM replay and independent scientific acceptance remain
separate gates. No tag, public release or publishing is authorised here.

### Updating the bundled validator

The canonical validator is `tools/contract.py` in Hydrology Datapack. It is
also packaged as `hydrology_datapack_core.contract`. Toolkit bundles the same
source and the two envelope schemas so that existing offline installations
need no additional package or data download. Make changes upstream first.
From the reviewed Datapack checkout, copy `tools/contract.py` to
`src/pmp_toolkit/data/contract.py` and the two `schemas/*-v2.json` envelope
files to `src/pmp_toolkit/data/schemas/`. Update the reference commit in
the CI comparison in the same PR. CI permits only platform line-ending
differences. The optional development submodule is independent of this check.
