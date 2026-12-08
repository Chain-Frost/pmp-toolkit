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
    for index in baseline.indices:
        assert index.path.parent == examples / "downloads"
        assert index.path.name.startswith("pmp-datapack-0.1.0-public.3-")
    gsam, vectors = supplement.indices
    assert gsam.path == examples / "downloads/pmp-datapack-0.1.0-public.4-gsam.index.json"
    assert gsam.sha256 == "c83985074ba2a3c78b90d83936d5c984e59de6e3bb90d1601723fa7ce145ccaa"
    assert vectors.path == examples / "downloads/pmp-datapack-0.1.0-public.4-vectors.index.json"
    assert vectors.sha256 == "de39490b1c9cd21f7a7ec3e8e608784934b5c21931c9dc48c74d6f76d42e847b"


def test_v2_example_configurations() -> None:
    examples = Path(__file__).resolve().parents[1] / "examples"
    selections = {
        "hydrology-baseline-project.json": (
            "0.1.0-cutover.1",
            {"climate-projection", "climate-rate", "gsdm-seasonal", "gsdm", "gtsmr", "spatial", "vectors"},
        ),
        "hydrology-gsam-project.json": ("0.1.0-cutover.gsam.1", {"gsam", "vectors"}),
    }
    for example, (pack, profiles) in selections.items():
        config = read_project_config(examples / example)
        assert config.root == examples / f"datapacks-{pack.removeprefix('0.1.0-')}"
        assert {pin.path for pin in config.indices} == {
            examples / "downloads" / f"hydrology-datapack-{pack}-{profile}.index.json" for profile in profiles
        }


def test_complete_datapack_example_configuration() -> None:
    examples = Path(__file__).resolve().parents[1] / "examples"
    config = read_project_config(examples / "hydrology-project.json")
    assert config.root == examples / "datapacks-1.2.0"
    (pin,) = config.indices
    assert pin.path == examples / "downloads/hydrology-datapack-1.2.0-complete.index.json"
    assert pin.sha256 == "4a65214dd7181972a2d942f27505428d63e5b3a8e91f9fba21305aeff1bed94a"
