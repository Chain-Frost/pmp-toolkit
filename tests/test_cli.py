"""Public CLI behaviour for the pre-alpha package."""

from importlib.metadata import version

import pytest

from pmp_toolkit.cli import main


def test_no_arguments_prints_help(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COLUMNS", "72")
    assert main([]) == 0
    assert "Calculation commands are unavailable." in " ".join(capsys.readouterr().out.split())


def test_version_matches_distribution_metadata(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])

    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"pmp-toolkit {version('pmp-toolkit')}"


def test_unknown_command_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["calculate"])

    assert exit_info.value.code == 2
    assert "unrecognized arguments: calculate" in capsys.readouterr().err
