#!/usr/bin/env python3
"""
Safe launcher for every Help script that imports the app (seeding, scoring,
coverage and the screenshot API). Importing `app.*` builds the app's settings,
which read `.env` from the current folder. That file can hold live credentials.

    apps/api/.venv/bin/python -I scripts/help_safe.py [--db NAME] -- SCRIPT [ARG ...]
    apps/api/.venv/bin/python -I scripts/help_safe.py [--db NAME] -- -m MODULE [ARG ...]

It fails closed. The run stops if anything:
- opens a file named `.env` or `.env.*`;
- connects anywhere except this computer;
- starts another process (which would not be protected); or
- leaves the settings with a live key, transport, sync or database.

Inherited environment variables are removed. Databases and uploaded files are
kept under tmp/help-safe/, which Git ignores. This is a guard against mistakes,
not a sandbox for hostile code. It is not for the live operator scripts in
apps/api/scripts/.
"""
from __future__ import annotations

import os
import re
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps/api"
HOME = ROOT / "tmp/help-safe"
KEEP = {"PATH", "HOME", "TMPDIR", "LANG", "SYSTEMROOT"}
LOOPBACK = {"127.0.0.1", "::1", "localhost"}
BLOCKED_PROCESSES = ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty")


class UnsafeHelpRun(BaseException):
    """Not an Exception, so ordinary error handling cannot hide it."""


def _refuse(reason: str) -> None:
    raise UnsafeHelpRun(f"Refused: {reason}")


def _guard(event: str, args: tuple) -> None:
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        name = os.path.basename(os.fsdecode(args[0]))
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            _refuse("something tried to open a .env file")
    elif event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        address = args[1] if len(args) > 1 else None
        if isinstance(address, tuple) and address[0] not in LOOPBACK:
            _refuse("something tried to connect beyond this computer")
    elif event == "socket.getaddrinfo" and args[0] is not None:
        host = args[0].decode() if isinstance(args[0], bytes) else args[0]
        if host not in LOOPBACK:
            _refuse("something tried to look up another computer")
    elif event in BLOCKED_PROCESSES:
        _refuse("something tried to start another process")


def isolate(db: str | None = None) -> None:
    """Call this before importing anything from `app`."""
    if any(name == "app" or name.startswith("app.") for name in sys.modules):
        _refuse("the app was imported before it was isolated")
    if db is not None and not re.fullmatch(r"[a-z0-9-]{1,40}", db):
        _refuse("--db can contain only lowercase letters, numbers and hyphens")
    for name in list(os.environ):
        if name not in KEEP:
            del os.environ[name]
    files = HOME / "files" / (db or "none")
    url = "sqlite:///:memory:"
    if db:
        HOME.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{HOME / (db + '.db')}"
    os.environ.update({
        "ENVIRONMENT": "dev" if db else "test", "DATABASE_URL": url,
        "ALLOWED_ORIGINS": "http://localhost:3100",
        "APP_VERSION": (ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "CONTENT_STORAGE_BACKEND": "local",
        "ANNOUNCEMENT_MEDIA_DIR": str(files / "announcements"), "CLIENT_DOCUMENTS_DIR": str(files / "documents"),
        "MERCHANDISE_IMAGES_DIR": str(files / "products"), "MERCHANDISE_ARTWORK_DIR": str(files / "artwork"),
        "HUBSPOT_TRANSPORT": "null", "HUBSPOT_SYNC_ENABLED": "false",
        "MAIL_TRANSPORT": "null", "MAIL_INVITATION_POLICY": "", "MAIL_DELIVERY_TEST_ENABLED": "false",
        "BAMBOO_API_KEY": "", "ENABLE_BAMBOO_SYNC_WRITES": "false", "BAMBOO_SYNC_SCHEDULER_ENABLED": "false",
        "ENTRA_DIRECTORY_SYNC_ENABLED": "false", "PUBLIC_HOLIDAY_ICS_URL": "",
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    sys.dont_write_bytecode = True
    sys.addaudithook(_guard)  # cannot be removed for the rest of this process
    if str(API) not in sys.path:
        sys.path.insert(0, str(API))

    from app.core.config import Settings, get_settings

    Settings.model_config["env_file"] = None
    get_settings.cache_clear()
    s = get_settings()
    safe = {
        "database": s.database_url == url,
        "BambooHR key": not s.bamboo_api_key,
        "BambooHR sync": not (s.enable_bamboo_sync_writes or s.bamboo_sync_scheduler_enabled),
        "HubSpot": s.hubspot_transport == "null" and not s.hubspot_sync_enabled,
        "email": s.mail_transport == "null" and not s.mail_delivery_test_enabled,
        "directory sync": not s.entra_directory_sync_enabled,
        "holiday feed": not s.public_holiday_ics_url,
        "file storage": s.content_storage_backend == "local" and all(
            str(HOME) in folder for folder in (
                s.announcement_media_dir, s.client_documents_dir, s.merchandise_images_dir,
                s.merchandise_artwork_dir,
            )
        ),
    }
    unsafe = [name for name, ok in safe.items() if not ok]
    if unsafe:
        _refuse("unsafe settings: " + ", ".join(unsafe))  # names only, never values


def main() -> None:
    args = sys.argv[1:]
    db = None
    if args[:1] == ["--db"] and len(args) >= 2:
        db, args = args[1], args[2:]
    if args[:1] != ["--"] or len(args) < 2 or (args[1] == "-m" and len(args) < 3):
        raise SystemExit(__doc__)
    args = args[1:]
    target = None if args[0] == "-m" else str(Path(args[0]).resolve())
    isolate(db)
    os.chdir(API)  # alembic needs this folder. The .env file in it stays blocked.
    if target is None:
        sys.argv = args[1:]
        runpy.run_module(args[1], run_name="__main__", alter_sys=True)
    else:
        sys.argv = [target, *args[1:]]
        runpy.run_path(target, run_name="__main__")


if __name__ == "__main__":
    try:
        main()
    except UnsafeHelpRun as refused:
        print(refused, file=sys.stderr)
        raise SystemExit(3) from None
