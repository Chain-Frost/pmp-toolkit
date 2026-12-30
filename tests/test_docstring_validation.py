"""Exercise the live numpydoc configuration with valid and malformed API docs."""

import re
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

ROOT = Path(__file__).resolve().parents[1]


def run_docstring_lint(source: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    module = tmp_path / "scientific_contract.py"
    module.write_text(dedent(source), encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "numpydoc", "lint", "--config", str(ROOT), str(module)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_pilot_reports_real_contract_errors(tmp_path: Path) -> None:
    valid = '''
    """Synthetic scientific API used only for validation."""

    def preview_depth(raw_mm, *, factor):
        """Calculate the adjusted depth.

        Parameters
        ----------
        raw_mm : float
            Raw depth in millimetres.
        factor : float
            Dimensionless adjustment factor.

        Returns
        -------
        float
            Adjusted depth in millimetres.
        """
        return raw_mm * factor

    def validate_limit():
        """Accept a reviewed duration limit."""
        return None

    def _private_depth(unknown):  # Excluded by the project's private scope.
        return unknown
    '''
    malformed = '''
    """Synthetic scientific API used only for validation."""

    def preview_depth(raw_mm, *, factor):
        """Calculate the adjusted depth.

        Parameters
        ----------
        raw_mm : float
            raw depth in millimetres
        modifier : float
            Dimensionless adjustment factor.
        """
        return raw_mm * factor

    def iter_depths():
        """Yield adjusted depths."""
        yield 10.0
    '''
    # Remove the docstring from a valid procedure while leaving its return unchanged.
    procedure = 'def validate_limit():\n    """Accept a reviewed duration limit."""\n    return None\n'
    malformed = dedent(malformed) + "\n" + procedure.replace('    """Accept a reviewed duration limit."""\n', "")
    """Synthetic scientific API used only for validation."""

    expected = {"GL08", "PR01", "PR02", "PR08", "PR09", "RT01", "YD01"}

    proc = run_docstring_lint(valid, tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr

    proc = run_docstring_lint(malformed, tmp_path)
    assert proc.returncode != 0
    codes = set(re.findall(r": ([A-Z]{2}\d{2}) ", proc.stderr))
    assert expected <= codes, proc.stdout + proc.stderr
