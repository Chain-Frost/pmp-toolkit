"""The documented public profile selections retain their exact project contract."""

from pathlib import Path

from pmp_toolkit.data.config import read_project_config


def test_public_example_configurations() -> None:
    examples = Path(__file__).resolve().parents[1] / "examples"
    baseline = read_project_config(examples / "public3-project.json")
    supplement = read_project_config(examples / "gsam-public4-project.json")
    assert baseline.root == examples / "datapacks"
    assert supplement.root == examples / "datapacks-public4"
    assert len(baseline.indices) == 7
    assert all(
        index.path.parent == examples / "downloads" and index.path.name.startswith("pmp-datapack-0.1.0-public.3-")
        for index in baseline.indices
    )
    assert [(index.path, index.sha256) for index in supplement.indices] == [
        (
            examples / "downloads/pmp-datapack-0.1.0-public.4-gsam.index.json",
            "c83985074ba2a3c78b90d83936d5c984e59de6e3bb90d1601723fa7ce145ccaa",
        ),
        (
            examples / "downloads/pmp-datapack-0.1.0-public.4-vectors.index.json",
            "de39490b1c9cd21f7a7ec3e8e608784934b5c21931c9dc48c74d6f76d42e847b",
        ),
    ]
