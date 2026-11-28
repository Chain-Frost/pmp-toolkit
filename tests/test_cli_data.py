"""Offline data command and project replay acceptance using fictional data."""

import json
from pathlib import Path

import pytest

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import request_to_json
from pmp_toolkit.core.models import AssessmentRequest, ManualCatchment, PackReference, PointAreaCatchment
from pmp_toolkit.data.contract import file_digest
from scripts.synthetic_pack import DATASET, make_pack, stage_synthetic


@pytest.fixture
def prepared(tmp_path: Path) -> tuple[Path, Path, str]:
    staged = tmp_path / "staged"
    stage_synthetic(staged, "0.1.0-synthetic.1")
    index, archive = make_pack(staged, tmp_path)
    return index, archive, file_digest(index)["sha256"]


def test_data_commands(
    tmp_path: Path,
    prepared: tuple[Path, Path, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    index, archive, digest = prepared
    root = tmp_path / "installed"
    options = ["--data-root", str(root), "--index", str(index), digest]
    assert main(["data", "status", *options]) == 3
    assert json.loads(capsys.readouterr().err)["status"] == "missing"
    assert main(["data", "install", str(archive), *options]) == 0
    installed = json.loads(capsys.readouterr().out)
    assert installed["status"] == "installed"
    assert installed["trusted_index_sha256"] == digest
    assert main(["data", "status", *options]) == 6
    assert json.loads(capsys.readouterr().err)["status"] == "not_admitted"
    assert main(["data", "status", *options, "--allow-synthetic"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["status"] == "verified"
    assert status["profiles"][0]["resources"][0]["reference"]["resource_id"] == DATASET
    assert main(["data", "verify", *options, "--allow-synthetic"]) == 0
    assert json.loads(capsys.readouterr().out) == status
    assert main(["data", "sources", *options, "--allow-synthetic", "--resource", DATASET]) == 0
    source = json.loads(capsys.readouterr().out)["profiles"][0]["resources"][0]
    assert "Fictional" in source["notices"]["notices/synthetic.md"]
    assert source["metadata"]["verification"]["status"] == "synthetic-test"
    assert main(["data", "sources", *options, "--allow-synthetic", "--resource", "absent"]) == 3
    assert json.loads(capsys.readouterr().err)["status"] == "missing"
    assert main(["data", "update", str(archive), *options]) == 0
    assert json.loads(capsys.readouterr().out) == installed
    payload = Path(installed["directory"]) / "resources/signal.json"
    payload.write_text("{}", encoding="utf-8")
    assert main(["data", "verify", *options, "--allow-synthetic"]) == 7
    assert json.loads(capsys.readouterr().err)["status"] == "data_error"


def test_config_replay_and_root_override(
    tmp_path: Path,
    prepared: tuple[Path, Path, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    index, archive, digest = prepared
    config = tmp_path / "project.json"
    config.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "data_root": "installed",
                "indices": [{"path": index.name, "sha256": digest}],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("PMP_TOOLKIT_DATA_DIR", str(tmp_path / "environment"))
    options = ["--config", str(config)]
    assert main(["data", "install", str(archive), *options]) == 0
    installed = json.loads(capsys.readouterr().out)
    pack = PackReference(**installed["pack"])
    monkeypatch.chdir(tmp_path.parent)
    request = tmp_path / "request.json"
    request.write_text(request_to_json(AssessmentRequest(ManualCatchment(10), packs=(pack,))), encoding="utf-8")
    assert main(["inspect", str(request), *options, "--allow-synthetic"]) == 0
    output = capsys.readouterr().out
    parsed = json.loads(output)
    assert parsed["calculation"] == "not_run"
    assert parsed["data_status"] == "verified"
    assert parsed["mode"] == "manual_input"
    assert parsed["packs"] == [installed["pack"]]
    assert main(["inspect", str(request), *options, "--allow-synthetic"]) == 0
    assert capsys.readouterr().out == output
    assert main(["inspect", str(request), *options, "--data-root", str(tmp_path / "absent")]) == 3
    assert json.loads(capsys.readouterr().err)["status"] == "missing"
    assert main(["data", "status", *options, "--index", str(index), "0" * 64]) == 7
    assert json.loads(capsys.readouterr().err)["status"] == "data_error"


def test_inspect_unselected_screening_and_invalid_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    request = tmp_path / "request.json"
    request.write_text(
        request_to_json(AssessmentRequest(PointAreaCatchment(120, -30, "EPSG:4283", 10))),
        encoding="utf-8",
    )
    assert main(["inspect", str(request), "--data-root", str(tmp_path / "unused")]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["mode"] == "screening"
    assert output["data_status"] == "not_selected"
    assert output["calculation"] == "not_run"
    request.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
    assert main(["inspect", str(request)]) == 2
    assert json.loads(capsys.readouterr().err)["status"] == "invalid_input"
    assert main(["data", "status"]) == 3
    assert json.loads(capsys.readouterr().err)["status"] == "missing"


def test_duplicate_profile_selection(
    tmp_path: Path, prepared: tuple[Path, Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    index, archive, digest = prepared
    root = ["--data-root", str(tmp_path / "installed")]
    pin = ["--index", str(index), digest]
    assert main(["data", "install", str(archive), *root, *pin]) == 0
    capsys.readouterr()
    assert main(["data", "status", *root, *pin, *pin, "--allow-synthetic"]) == 5
    assert json.loads(capsys.readouterr().err)["status"] == "ambiguous"


def test_invalid_project_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = tmp_path / "project.json"
    config.write_text('{"schema_version":true,"data_root":null,"indices":[]}', encoding="utf-8")
    assert main(["data", "status", "--config", str(config)]) == 2
    assert json.loads(capsys.readouterr().err)["status"] == "invalid_input"
