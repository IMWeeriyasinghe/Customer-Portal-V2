"""
Local API for e2e/help_scenarios.spec.ts. Never deployed: it is outside apps/api.

    apps/api/.venv/bin/python -I scripts/help_safe.py --db scenarios-1 -- apps/web/e2e/support/scenario_api.py

It is the real app plus two switches that change the server's own state, so
the browser test sees real responses:
  POST /__scenario/guide/{on|off}        change one guide's title and answer
  POST /__scenario/environment/{dev|prod} apply that environment's content rules
The second changes only which Help, tour and What's New content is shown. It
does not turn on any Production setting, integration or sign-in.
"""
from dataclasses import replace

import uvicorn
from app.core.config import get_settings
from app.help_centre import catalogue, service
from app.main import app
from app.services import content_applicability

if get_settings().environment != "dev" or "/tmp/help-safe/" not in get_settings().database_url:
    raise SystemExit("Run this with scripts/help_safe.py and --db.")

MARKER = "Wombatberry"
_ORIGINAL = catalogue.ARTICLES
_CHANGED = tuple(
    replace(a, title=f"{MARKER} calendar", answer=f"{MARKER} calendar answer.") if a.id == "calendar" else a
    for a in _ORIGINAL
)


@app.post("/__scenario/guide/{state}")
def set_guide(state: str) -> dict:
    catalogue.ARTICLES = _CHANGED if state == "on" else _ORIGINAL
    return {"changed": catalogue.ARTICLES is _CHANGED}


@app.post("/__scenario/environment/{name}")
def set_environment(name: str) -> dict:
    key = "prod" if name == "prod" else "dev"
    content_applicability.env_key = service.env_key = lambda _settings: key
    return {"content_environment": key}


uvicorn.run(app, host="127.0.0.1", port=8010, log_level="warning")
