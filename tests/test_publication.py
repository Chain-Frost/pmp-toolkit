"""Output transactions must preserve unrelated files on every failure path."""

from pathlib import Path
from unittest.mock import patch

import pytest

from pmp_toolkit._publication import staged_output, staged_outputs


def test_preflight(tmp_path: Path) -> None:
    first = tmp_path / "a.json"
    second = tmp_path / "b.json"
    second.write_bytes(b"existing")
    with pytest.raises(ValueError, match="separate files"), staged_outputs(first, first):
        pytest.fail("Duplicate destinations reached rendering")
    with pytest.raises(FileExistsError), staged_outputs(first, second):
        pytest.fail("Existing destination reached rendering")
    assert list(tmp_path.iterdir()) == [second]
    assert second.read_bytes() == b"existing"


def test_render_failure(tmp_path: Path) -> None:
    first, second = tmp_path / "a.docx", tmp_path / "b.json"
    with pytest.raises(ValueError, match="render"), staged_outputs(first, second) as staged:
        staged[first].write_bytes(b"report")
        assert not first.exists()
        raise ValueError("render")
    assert not list(tmp_path.iterdir())


def test_competing_destination_rolls_back_only_new_files(tmp_path: Path) -> None:
    first, second = tmp_path / "a.docx", tmp_path / "b.json"
    with pytest.raises(FileExistsError), staged_outputs(first, second) as staged:
        staged[first].write_bytes(b"report")
        staged[second].write_bytes(b"new")
        second.write_bytes(b"competing writer")
    assert list(tmp_path.iterdir()) == [second]
    assert second.read_bytes() == b"competing writer"


def test_copy_only_filesystem(tmp_path: Path) -> None:
    destination = tmp_path / "data.csv"
    with patch.object(Path, "hardlink_to", side_effect=OSError("links unavailable")):
        with (
            patch("shutil.copyfileobj", side_effect=OSError("disk full")),
            pytest.raises(OSError, match="disk full"),
            staged_output(destination) as staged,
        ):
            staged.write_bytes(b"payload")
        assert not list(tmp_path.iterdir())
        with staged_output(destination) as staged:
            staged.write_bytes(b"payload")
    assert destination.read_bytes() == b"payload"
