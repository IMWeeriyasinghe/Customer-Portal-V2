"""scripts/help_safe.py must stop a run that could reach live credentials or systems."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_LAUNCHER = _ROOT / "scripts/help_safe.py"
_MARKER = "not-a-real-secret-marker"


def _run(tmp_path, code: str, *options: str):
    script = tmp_path / "script.py"
    script.write_text(code, encoding="utf-8")
    # A made-up unsafe environment: the launcher must replace all of it.
    env = {
        **os.environ, "BAMBOO_API_KEY": _MARKER, "HUBSPOT_TRANSPORT": "hubspot", "MAIL_TRANSPORT": "graph",
        "DATABASE_URL": "mssql+pyodbc://example.invalid/db", "ENVIRONMENT": "prod",
    }
    return subprocess.run(
        [sys.executable, "-I", str(_LAUNCHER), *options, "--", str(script)],
        capture_output=True, text=True, timeout=60, env=env,
    )


def test_inherited_live_settings_are_replaced(tmp_path):
    result = _run(tmp_path, (
        "import os\nfrom app.core.config import Settings\ns = Settings()\n"
        "print(s.environment, s.database_url, s.hubspot_transport, s.mail_transport, repr(s.bamboo_api_key))\n"
        f"print('marker' if {_MARKER!r} in str(dict(os.environ)) else 'clean')\n"
    ))
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["test", "sqlite:///:memory:", "null", "null", "''", "clean"]


@pytest.mark.parametrize("code", [
    "open('.env')",
    "from pathlib import Path\nPath('.env').read_text()",
    "open('/example/.env.local')",
    "try:\n    open('.env')\nexcept Exception:\n    print('hidden')",
    "import socket\nsocket.create_connection(('192.0.2.1', 443), timeout=1)",
    "import socket\nsocket.getaddrinfo('example.invalid', 443)",
    "import subprocess\nsubprocess.run(['true'])",
    "import os\nos.system('true')",
])
def test_unsafe_actions_stop_the_run(tmp_path, code):
    result = _run(tmp_path, code + "\nprint('carried on')")
    assert result.returncode == 3
    assert result.stderr.strip().startswith("Refused:")
    assert "carried on" not in result.stdout and "hidden" not in result.stdout
    assert _MARKER not in result.stdout + result.stderr


def test_this_computer_can_still_be_reached(tmp_path):
    result = _run(tmp_path, (
        "import socket\nserver = socket.create_server(('127.0.0.1', 0))\n"
        "socket.create_connection(server.getsockname()[:2], timeout=2).close()\nprint('ok')"
    ))
    assert (result.returncode, result.stdout.strip()) == (0, "ok"), result.stderr


@pytest.mark.parametrize("name", ["../live", "Dev.db", "a/b"])
def test_a_database_name_cannot_leave_the_safe_folder(tmp_path, name):
    assert _run(tmp_path, "print('carried on')", "--db", name).returncode == 3


def test_the_coverage_script_isolates_itself_before_importing_the_app():
    source = (_ROOT / "scripts/help_coverage.py").read_text(encoding="utf-8")
    assert source.index("\nisolate()") < source.index("\nfrom app.")
