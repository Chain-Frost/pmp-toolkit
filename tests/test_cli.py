"""Public CLI behaviour for the installed package."""

from importlib.metadata import version

import pytest

from pmp_toolkit.cli import main


def test_no_arguments_prints_help(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COLUMNS", "72")
    assert main([]) == 0
    help_text = " ".join(capsys.readouterr().out.split())
    assert "Preliminary rainfall estimates require engineering review." in help_text
    assert "pre-alpha" not in help_text.lower()


def test_version_matches_distribution_metadata(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])

    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"pmp-toolkit {version('pmp-toolkit')}"


def test_unknown_command_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["unknown-command"])

    assert exit_info.value.code == 2
    assert "invalid choice: 'unknown-command'" in capsys.readouterr().err
