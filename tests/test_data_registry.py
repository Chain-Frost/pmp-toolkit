"""Synthetic offline registry, selection and installation tests."""

import stat
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from pmp_toolkit.core.models import PackReference
from pmp_toolkit.data import contract
from pmp_toolkit.data.config import data_root
from pmp_toolkit.data.contract import (
    BOOTSTRAP_TOOLKIT_VERSION,
    AmbiguousResource,
    IncompatibleResource,
    MissingResource,
    PackError,
    TrustedIndex,
    file_digest,
    json_bytes,
    parse_manifest,
    read_json,
)
from pmp_toolkit.data.installer import install_pack, verify_installed
from pmp_toolkit.data.registry import Registry, RegistrySet
from scripts.synthetic_pack import DATASET, make_pack, stage_synthetic


@pytest.fixture
def pack(tmp_path: Path) -> tuple[TrustedIndex, Path]:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    index, bundle = make_pack(staged, tmp_path)
    return TrustedIndex(index, file_digest(index)["sha256"]), bundle


def test_synthetic_fixture_pins_installed_version(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    manifest = parse_manifest((staged / "manifest.json").read_bytes())
    assert manifest["toolkit_versions"] == [version("pmp-toolkit")]


def test_bootstrap_version_remains_synthetic_only(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    manifest = parse_manifest((staged / "manifest.json").read_bytes())
    manifest["pack_version"] = "0.1.0"
    manifest["distribution"] = "authorised-local"
    manifest["toolkit_versions"] = [BOOTSTRAP_TOOLKIT_VERSION]
    with pytest.raises(PackError, match="reserved for synthetic packs"):
        parse_manifest(json_bytes(manifest))


def test_install_registry(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    index, bundle = pack
    root = tmp_path / "installed"
    directory = install_pack(index, bundle, root)
    assert install_pack(index, bundle, root) == directory
    with pytest.raises(PackError, match="opt-in"):
        Registry(root, index)
    registry = Registry(root, index, allow_synthetic=True)
    assert registry.resource_ids() == (DATASET,)
    assert registry.json_lookup(DATASET, "synthetic.signal-v1", lambda value: value) == {
        "samples": [1, 2, 3, 4],
        "signal": [2, 4, 6, 8],
    }
    with registry.file_resource(DATASET, "synthetic.signal-v1", "json") as (path, item):
        assert path == directory / "resources/signal.json"
        assert item["format"] == "json"
        assert read_json(path.read_bytes()) == {"samples": [1, 2, 3, 4], "signal": [2, 4, 6, 8]}
    reference = registry.reference(DATASET)
    metadata = registry.metadata(DATASET)
    metadata["source_ids"].clear()
    assert registry.reference(DATASET) == reference
    assert registry.metadata(DATASET)["source_ids"] == ["synthetic.samples"]
    assert reference.pack == registry.pack
    assert reference.source_ids == ("synthetic.samples",)
    assert reference.notice_paths == ("notices/synthetic.md",)
    assert "Fictional" in registry.notice("notices/synthetic.md")
    assert registry.source("synthetic.samples")["title"] == "Synthetic signal samples"
    with pytest.raises(PackError, match="Incompatible"):
        registry.json_lookup(DATASET, "unknown-v1", lambda value: value)
    with pytest.raises(PackError, match="Missing"):
        registry.reference("unknown")
    (directory / "resources/signal.json").write_text("{}", encoding="utf-8")
    with pytest.raises(PackError):
        registry.json_lookup(DATASET, "synthetic.signal-v1", lambda value: value)


def test_installed_parquet_resource(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1", profile="temporal-patterns")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    previous = item["path"]
    del manifest["files"][previous]
    (staged / previous).unlink()
    item.update(path="resources/patterns.parquet", format="parquet", schema="synthetic.patterns-v1")
    path = staged / item["path"]
    schema = pa.schema(
        [
            ("duration_minutes", pa.int64()),
            ("increments_percent", pa.list_(pa.field("element", pa.float64()))),
        ]
    )
    table = pa.Table.from_pylist([{"duration_minutes": 10, "increments_percent": [40.0, 60.0]}], schema=schema)
    pq.write_table(table, path, compression="zstd")  # pyright: ignore[reportUnknownMemberType]
    manifest["files"][item["path"]] = file_digest(path)
    manifest_path.write_bytes(json_bytes(manifest))
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    directory = install_pack(trusted, bundle, root)
    registry = Registry(root, trusted, allow_synthetic=True)

    with registry.file_resource(DATASET, "synthetic.patterns-v1", "parquet") as (resource_path, metadata):
        assert resource_path == directory / item["path"]
        assert metadata["format"] == "parquet"
        assert "crs" not in metadata
        assert "layer" not in metadata
        metadata["source_ids"].clear()
        restored = pq.read_table(resource_path)  # pyright: ignore[reportUnknownMemberType]
        assert restored.equals(table, check_metadata=True)
    assert registry.metadata(DATASET)["source_ids"] == ["synthetic.samples"]
    with pytest.raises(MissingResource, match="Missing resource"):
        with registry.file_resource("unknown", "synthetic.patterns-v1", "parquet"):
            pytest.fail("A missing resource must not be yielded")
    with pytest.raises(IncompatibleResource):
        with registry.file_resource(DATASET, "unknown-v1", "parquet"):
            pytest.fail("An incompatible schema must not yield a resource")
    with pytest.raises(IncompatibleResource):
        with registry.file_resource(DATASET, "synthetic.patterns-v1", "json"):
            pytest.fail("An incompatible format must not yield a resource")
    with pytest.raises(PackError):
        with registry.file_resource(DATASET, "synthetic.patterns-v1", "parquet") as (resource_path, _):
            resource_path.write_bytes(b"tampered")
    assert (directory / item["path"]).read_bytes() == b"tampered"
    with pytest.raises(PackError):
        with registry.file_resource(DATASET, "synthetic.patterns-v1", "parquet"):
            pytest.fail("A previously tampered resource must not be yielded")

    item["path"] = "resources/patterns.json"
    with pytest.raises(PackError, match="does not match the resource format"):
        parse_manifest(json_bytes(manifest))
    item["path"] = "resources/patterns.parquet"
    item["layer"] = "invented"
    with pytest.raises(PackError, match="Only a GeoPackage"):
        parse_manifest(json_bytes(manifest))
    del item["layer"]
    item["format"] = "csv"
    with pytest.raises(PackError, match="manifest v2"):
        parse_manifest(json_bytes(manifest))
    item.update(path="resources/patterns.tif", format="geotiff")
    with pytest.raises(PackError, match="Missing CRS"):
        parse_manifest(json_bytes(manifest))


def test_verified_netcdf_transport(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1", profile="synthetic-ifd")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    old_path = item["path"]
    del manifest["files"][old_path]
    (staged / old_path).unlink()
    item.update(path="resources/depths.nc", format="netcdf", schema="synthetic.depths-v1")
    # Empty classic NetCDF file. This test exercises transport, while users supply a decoder.
    data = b"CDF\x01" + bytes(28)
    (staged / item["path"]).write_bytes(data)
    manifest["files"][item["path"]] = file_digest(staged / item["path"])
    with pytest.raises(PackError, match="Missing CRS"):
        parse_manifest(json_bytes(manifest))
    item["crs"] = "EPSG:4283"
    item["path"] = "resources/depths.tif"
    with pytest.raises(PackError, match="does not match the resource format"):
        parse_manifest(json_bytes(manifest))
    item["path"] = "resources/depths.nc"
    manifest_path.write_bytes(json_bytes(manifest))
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    install_pack(trusted, bundle, root)
    registry = Registry(root, trusted, allow_synthetic=True)
    with registry.file_resource(DATASET, "synthetic.depths-v1", "netcdf") as (path, metadata):
        assert path.read_bytes() == data
        assert metadata.get("crs") == "EPSG:4283"


def test_v2_pack_asset_names(pack: tuple[TrustedIndex, Path]) -> None:
    trusted, bundle = pack
    _, index = trusted.read()
    assert index["schema_version"] == 2
    assert bundle.name == "hydrology-datapack-0.1.0-synthetic.1-core.zip"
    assert trusted.path.name == "hydrology-datapack-0.1.0-synthetic.1-core.index.json"

    index["asset"]["name"] = bundle.name.replace("hydrology-datapack-", "pmp-datapack-")
    with pytest.raises(PackError, match="name"):
        contract.parse_index(json_bytes(index))
    index["asset"]["name"] = bundle.name.replace("-core.zip", "-wrong.zip")
    with pytest.raises(PackError, match="pinned version and profile"):
        contract.parse_index(json_bytes(index))


@pytest.mark.parametrize("generation", [0, 1, 3, 1.0, 2.0, True, "2", None])
def test_v2_rejects_unsupported_schema_version(
    tmp_path: Path, pack: tuple[TrustedIndex, Path], generation: object
) -> None:
    trusted, _ = pack
    _, envelope = trusted.read()
    with pytest.raises(PackError, match="schema.version"):
        contract.parse_index(json_bytes({**envelope, "schema_version": generation}))
    manifest = parse_manifest((tmp_path / "staged/manifest.json").read_bytes())
    with pytest.raises(PackError, match="schema.version"):
        parse_manifest(json_bytes({**manifest, "schema_version": generation}))


def test_schema_reuse_preserves_validation(
    tmp_path: Path, pack: tuple[TrustedIndex, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    trusted, _ = pack
    document, index = trusted.read()
    schema = (contract.SCHEMAS / "index-v2.json").read_bytes()
    schema_path = tmp_path / "index-v2.json"
    schema_path.write_bytes(schema)
    monkeypatch.setattr(contract, "SCHEMAS", tmp_path)

    assert contract.parse_index(document) == index
    assert contract.parse_index(document) == index
    invalid = {**index, "schema_version": 1}
    with pytest.raises(PackError, match="index v2"):
        contract.parse_index(json_bytes(invalid))

    # Cache keys are exact schema bytes, not the schema kind or path.
    changed = schema.replace(b'"const": 2', b'"const": 1')
    assert changed != schema
    schema_path.write_bytes(changed)
    with pytest.raises(PackError, match="index v2"):
        contract.parse_index(document)

    schema_path.write_bytes(schema)
    assert contract.parse_index(document) == index


def test_reject_corrupt_archive(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    index, bundle = pack
    with bundle.open("ab") as stream:
        stream.write(b"tampered")
    root = tmp_path / "installed"
    with pytest.raises(PackError):
        install_pack(index, bundle, root)
    assert not root.exists()


@pytest.mark.parametrize("defect", ["bad-crc", "truncated-directory-comment"])
def test_reject_malformed_pinned_zip(tmp_path: Path, pack: tuple[TrustedIndex, Path], defect: str) -> None:
    trusted, bundle = pack
    _, index = trusted.read()
    data = bytearray(bundle.read_bytes())
    if defect == "bad-crc":
        with ZipFile(bundle) as archive:
            first = archive.infolist()[0]
        data[first.header_offset + 30 + len(first.filename)] ^= 1
        message = "Invalid or unsupported ZIP archive"
    else:
        last = data.rindex(b"PK\x01\x02")
        # The last central record claims a comment extending past the table.
        assert data[last + 32 : last + 34] == b"\0\0"
        data[last + 32] = 1
        message = "Invalid ZIP directory entry"
    bundle.write_bytes(data)
    index["asset"] = {"name": bundle.name, **file_digest(bundle)}
    trusted.path.write_bytes(json_bytes(index))
    repinned = TrustedIndex(trusted.path, file_digest(trusted.path)["sha256"])
    root = tmp_path / "installed"
    with pytest.raises(PackError, match=message):
        install_pack(repinned, bundle, root)
    assert list((root / index["pack_version"]).iterdir()) == []


def test_concurrent_identical_install(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    trusted, bundle = pack
    root = tmp_path / "installed"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(install_pack, trusted, bundle, root)
        second = pool.submit(install_pack, trusted, bundle, root)
        assert first.result() == second.result()
    assert list(first.result().parent.iterdir()) == [first.result()]
    Registry(root, trusted, allow_synthetic=True).verify()


def test_reuse_pack_with_historical_toolkit_version(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    manifest["toolkit_versions"] = ["0.1.0.dev1"]
    assert version("pmp-toolkit") not in manifest["toolkit_versions"]
    manifest_bytes = json_bytes(manifest)
    manifest_path.write_bytes(manifest_bytes)
    index, bundle = make_pack(staged, tmp_path)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    root = tmp_path / "installed"
    directory = install_pack(trusted, bundle, root)
    assert install_pack(trusted, bundle, root) == directory
    assert (directory / "manifest.json").read_bytes() == manifest_bytes
    assert verify_installed(directory, trusted, version("pmp-toolkit")) == manifest
    registry = Registry(root, trusted, allow_synthetic=True)
    registry.verify()
    assert registry.json_lookup(DATASET, "synthetic.signal-v1", lambda value: value) == {
        "samples": [1, 2, 3, 4],
        "signal": [2, 4, 6, 8],
    }
    with pytest.raises(IncompatibleResource, match="Incompatible JSON resource"):
        registry.json_lookup(DATASET, "synthetic.signal-v2", lambda value: value)


def test_index_and_receipt_byte_pins(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    trusted, bundle = pack
    root = tmp_path / "installed"
    with pytest.raises(PackError, match="index SHA-256"):
        install_pack(TrustedIndex(trusted.path, "0" * 64), bundle, root)
    directory = install_pack(trusted, bundle, root)
    receipt = directory / "installed-index.json"
    assert receipt.read_bytes() == trusted.path.read_bytes()
    receipt.write_bytes(receipt.read_bytes() + b" ")
    with pytest.raises(PackError, match="different asset"):
        Registry(root, trusted, allow_synthetic=True)


def test_explicit_root_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / "env"
    project = tmp_path / "project"
    explicit = tmp_path / "explicit"
    monkeypatch.setenv("PMP_TOOLKIT_DATA_DIR", str(env))
    assert data_root() == env
    assert data_root(configured=project) == project
    assert data_root(explicit, configured=project) == explicit
    monkeypatch.setenv("PMP_TOOLKIT_DATA_DIR", "relative")
    with pytest.raises(PackError):
        data_root()
    assert not env.exists()


def test_selection(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    index, bundle = pack
    root = tmp_path / "installed"
    install_pack(index, bundle, root)
    first = Registry(root, index, allow_synthetic=True)
    other = tmp_path / "other"
    other.mkdir()
    staged = other / "staged"
    stage_synthetic(staged, first.pack.pack_version, profile="spatial")
    second_index, second_bundle = make_pack(staged, other)
    second_pin = TrustedIndex(second_index, file_digest(second_index)["sha256"])
    install_pack(second_pin, second_bundle, root)
    second = Registry(root, second_pin, allow_synthetic=True)
    alternate_root = tmp_path / "alternate"
    install_pack(second_pin, second_bundle, alternate_root)
    with pytest.raises(IncompatibleResource, match="Mixed data roots"):
        RegistrySet((first, Registry(alternate_root, second_pin, allow_synthetic=True)))
    trusted = (index, second_pin)
    with pytest.raises(MissingResource, match="No explicitly selected"):
        RegistrySet.open_selected(root, trusted)
    with pytest.raises(IncompatibleResource, match="Mixed"):
        RegistrySet.open_selected(root, trusted, requested=(first.pack, PackReference("2.0.0", "other", "0" * 64)))
    with pytest.raises(AmbiguousResource, match="Duplicate or conflicting"):
        RegistrySet.open_selected(root, trusted, requested=(first.pack, first.pack))
    with pytest.raises(MissingResource, match="exact"):
        RegistrySet.open_selected(root, trusted, requested=(PackReference("9.0.0", "core", "0" * 64),))
    selected = RegistrySet.open_selected(root, trusted, configured=(first.pack, second.pack), allow_synthetic=True)
    assert selected.packs == (first.pack, second.pack)
    with pytest.raises(AmbiguousResource, match="explicit profile"):
        selected.resolve(DATASET)
    with pytest.raises(MissingResource, match="No selected profile"):
        selected.resolve("unknown")
    assert selected.resolve(DATASET, pack=first.pack).pack == first.pack
    with selected.resolve(DATASET, pack=first.pack).file_resource(DATASET, "synthetic.signal-v1", "json") as (path, _):
        assert path == root / first.pack.pack_version / first.pack.profile / "resources/signal.json"
    explicit = RegistrySet.open_selected(
        root, trusted, requested=(second.pack,), configured=(first.pack,), allow_synthetic=True
    )
    assert explicit.resolve(DATASET).pack == second.pack


@pytest.mark.parametrize("value", [b'{"a": 1, "a": 2}', b"NaN", b"1e400", b"Infinity"])
def test_invalid_json(value: bytes) -> None:
    with pytest.raises(PackError):
        read_json(value)


def test_install_rejects_unexpected_member(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    trusted, bundle = pack
    _, index = trusted.read()
    extra = ZipInfo("resources/unlisted.json")
    extra.create_system = 3
    extra.external_attr = (stat.S_IFREG | 0o644) << 16
    with ZipFile(bundle, "a") as archive:
        archive.writestr(extra, b"{}")
    index["asset"] = {"name": bundle.name, **file_digest(bundle)}
    trusted.path.write_bytes(json_bytes(index))
    modified = TrustedIndex(trusted.path, file_digest(trusted.path)["sha256"])
    root = tmp_path / "installed"
    with pytest.raises(PackError, match="unexpected members"):
        install_pack(modified, bundle, root)
    assert not (root / "0.1.0-synthetic.1" / "core").exists()


def test_immutable_version_conflict(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    trusted, bundle = pack
    root = tmp_path / "installed"
    directory = install_pack(trusted, bundle, root)
    other = tmp_path / "other"
    other.mkdir()
    staged = other / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    payload = staged / "resources/signal.json"
    payload.write_bytes(json_bytes({"samples": [1], "signal": [999]}))
    manifest["files"]["resources/signal.json"] = file_digest(payload)
    manifest_path.write_bytes(json_bytes(manifest))
    other_index, other_bundle = make_pack(staged, other)
    other_trusted = TrustedIndex(other_index, file_digest(other_index)["sha256"])
    with pytest.raises(PackError, match="different asset"):
        install_pack(other_trusted, other_bundle, root)
    assert (directory / "installed-index.json").read_bytes() == trusted.path.read_bytes()
    Registry(root, trusted, allow_synthetic=True).verify()


def test_manifest_and_installed_tree_refusals(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    manifest = parse_manifest((tmp_path / "staged/manifest.json").read_bytes())
    manifest["schema_version"] = 1
    with pytest.raises(PackError, match="manifest v2"):
        parse_manifest(json_bytes(manifest))
    manifest["schema_version"] = 2
    manifest["files"]["../escape"] = {"bytes": 0, "sha256": "0" * 64}
    with pytest.raises(PackError, match="Unsafe"):
        parse_manifest(json_bytes(manifest))
    trusted, bundle = pack
    root = tmp_path / "installed"
    installed = install_pack(trusted, bundle, root)
    (installed / "resources/extra").mkdir()
    with pytest.raises(PackError, match="unexpected directory"):
        Registry(root, trusted, allow_synthetic=True)


def test_prepared_units_are_not_caller_aliases(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    manifest = parse_manifest((staged / "manifest.json").read_bytes())
    item = manifest["resources"][0]
    item.update(schema="gsdm.dda-v1", units="mm")
    parse_manifest(json_bytes(manifest))
    item["units"] = "millimetre"
    with pytest.raises(PackError, match="expected units mm"):
        parse_manifest(json_bytes(manifest))
    item.update(id="bom.gsam.taf", schema="bom.native-grid-v1", units="mm")
    with pytest.raises(PackError, match="expected units dimensionless"):
        parse_manifest(json_bytes(manifest))


def test_install_preserves_competing_empty_directory(
    tmp_path: Path, pack: tuple[TrustedIndex, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from pmp_toolkit.data import installer

    publish = installer.publish_new_path
    competing: list[Path] = []

    def race(stage: Path, destination: Path) -> None:
        destination.mkdir()
        competing.append(destination)
        publish(stage, destination)

    monkeypatch.setattr(installer, "publish_new_path", race)
    with pytest.raises(PackError):
        install_pack(*pack, tmp_path / "installed")
    assert len(competing) == 1
    assert list(competing[0].iterdir()) == []
