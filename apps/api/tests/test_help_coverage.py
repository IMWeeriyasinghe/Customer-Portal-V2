"""The committed coverage files are current, and every meaningful control is named in its guide."""
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]


def test_coverage_matrix_is_complete_and_current():
    result = subprocess.run(
        [sys.executable, "-I", str(_ROOT / "scripts/help_coverage.py"), "--check"],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
