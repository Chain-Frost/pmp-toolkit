"""Synthetic offline registry and installation tests.

Fixture adapted from PMP Datapack (modified), Sustainable Use License 1.0.
"""

import hashlib
import stat
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

from pmp_toolkit.data.contract import (
    BOOTSTRAP_TOOLKIT_VERSION,
    NOTICE_INDEX,
    PackError,
    TrustedIndex,
    asset_name,
    file_digest,
    json_bytes,
    parse_manifest,
)
from pmp_toolkit.data.installer import _install, install_pack
from pmp_toolkit.data.registry import Registry

TOOLKIT_VERSION = BOOTSTRAP_TOOLKIT_VERSION
DATASET = "synthetic.signal"


def stage_synthetic(staged: Path, pack_version: str) -> None:
    source_path = staged.parent / "synthetic-source.csv"
    source_path.write_text("sample,signal\n1,2\n2,4\n3,6\n4,8\n", encoding="utf-8")
    samples = [(1, 2), (2, 4), (3, 6), (4, 8)]
    resource_path = "resources/signal.json"
    notice_path = "notices/synthetic.md"
    evidence_path = "verification/signal.md"
    files = {
        resource_path: json_bytes({"samples": [x for x, _ in samples], "signal": [y for _, y in samples]}),
        notice_path: b"# Fictional test data\n",
        NOTICE_INDEX: b"# Data notices\n\n[Synthetic signal samples](notices/synthetic.md)\n",
        evidence_path: b"# Synthetic validation\n\nThe fixture test compares every value and its axis against the "
        b"four declared fictional sample pairs. The tests also check version pins and byte hashes.\n",
    }
    for name, content in files.items():
        path = staged / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    manifest = {
        "schema_version": 1,
        "pack_version": pack_version,
        "profile": "core",
        "distribution": "synthetic",
        "toolkit_versions": [TOOLKIT_VERSION],
        "files": {name: file_digest(staged / name) for name in files},
        "sources": {
            "synthetic.samples": {
                "publisher": "PMP Datapack contributors",
                "rightsholder": "PMP Datapack contributors",
                "title": "Synthetic signal samples",
                "edition": "fixture 1",
                "official_url": "https://github.com/Chain-Frost/pmp-datapack",
                "acquisition_id": "synthetic fixture in Git",
                "original_name": source_path.name,
                "sha256": file_digest(source_path)["sha256"],
                "notice": notice_path,
            }
        },
        "resources": [
            {
                "id": DATASET,
                "version": "1.0.0",
                "schema": "synthetic.signal-v1",
                "path": resource_path,
                "format": "json",
                "source_ids": ["synthetic.samples"],
                "locator": "CSV rows 2–5, sample and signal columns",
                "conversion": {
                    "method": "synthetic",
                    "tool": "tools.verification.demo_pack",
                    "version": "1",
                    "operator": "PMP Datapack fixture author",
                },
                "units": "dimensionless",
                "precision": "exact integers",
                "uncertainty": "none for the invented values",
                "coverage": "four invented sample positions",
                "interpolation": "none",
                "rights": {
                    "status": "synthetic",
                    "basis": "Original test values with an explicit permission notice",
                    "reviewer": "PMP Datapack fixture author",
                    "date": "2026-11-28",
                },
                "verification": {
                    "status": "synthetic-test",
                    "reviewer": "Automated contract tests",
                    "evidence": evidence_path,
                    "date": "2026-11-28",
                    "tolerance": "exact fixture values and hashes",
                    "known_limitations": "Fictional data for infrastructure tests only",
                },
            }
        ],
    }
    (staged / "manifest.json").write_bytes(json_bytes(manifest))


def make_pack(staged: Path, output: Path) -> tuple[Path, Path]:
    manifest_data = (staged / "manifest.json").read_bytes()
    manifest = parse_manifest(manifest_data)
    bundle = output / asset_name(manifest["pack_version"], manifest["profile"])
    with ZipFile(bundle, "x") as archive:
        for name in sorted(["manifest.json", *manifest["files"]]):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, (staged / name).read_bytes())
    index = output / "pack.index.json"
    index.write_bytes(
        json_bytes(
            {
                "schema_version": 1,
                "pack_version": manifest["pack_version"],
                "profile": manifest["profile"],
                "asset": {"name": bundle.name, **file_digest(bundle)},
                "manifest_sha256": hashlib.sha256(manifest_data).hexdigest(),
            }
        )
    )
    return index, bundle


@pytest.fixture
def pack(tmp_path: Path) -> tuple[TrustedIndex, Path]:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    index, bundle = make_pack(staged, tmp_path)
    return TrustedIndex(index, file_digest(index)["sha256"]), bundle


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
    reference = registry.reference(DATASET)
    assert reference.pack == registry.pack
    assert reference.source_ids == ("synthetic.samples",)
    assert "Fictional" in registry.notice("notices/synthetic.md")
    assert registry.source("synthetic.samples")["title"] == "Synthetic signal samples"
    with pytest.raises(PackError, match="Incompatible"):
        registry.json_lookup(DATASET, "unknown-v1", lambda value: value)
    with pytest.raises(PackError, match="Missing"):
        registry.reference("unknown")
    (directory / "resources/signal.json").write_text("{}", encoding="utf-8")
    with pytest.raises(PackError):
        registry.json_lookup(DATASET, "synthetic.signal-v1", lambda value: value)


def test_reject_corrupt_archive(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    index, bundle = pack
    with bundle.open("ab") as stream:
        stream.write(b"tampered")
    root = tmp_path / "installed"
    with pytest.raises(PackError):
        install_pack(index, bundle, root)
    assert not root.exists()


def test_reject_incompatible_version(tmp_path: Path, pack: tuple[TrustedIndex, Path]) -> None:
    index, bundle = pack
    root = tmp_path / "installed"
    with pytest.raises(PackError, match="Incompatible Toolkit"):
        _install(index, bundle, root, "999.0")
    assert not (root / "0.1.0-synthetic.1" / "core").exists()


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
