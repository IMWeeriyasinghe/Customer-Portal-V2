"""
Unauthenticated, non-sensitive runtime flags the frontend needs before a
user signs in — specifically, whether the dev identity selector should be
offered at all. This is the authoritative source (not a frontend env var)
because the frontend must never assume dev-auth is available; it must ask
the server, which only ever answers truthfully based on its own
ENVIRONMENT setting (see app/core/dev_auth.py).
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.dev_auth import is_dev_auth_available

router = APIRouter(tags=["config"])


class PublicConfigOut(BaseModel):
    environment: str
    dev_auth_enabled: bool
    # Non-sensitive derived-access DEPLOYMENT-DEFAULT flags (all default
    # off). These report the static env-var posture only - the live,
    # operator-controlled state (database-backed operational config, see
    # app/services/derived_access_config.py) is exposed to a signed-in
    # Portal Admin through the authenticated Derived Access admin endpoint,
    # never from this unauthenticated pre-sign-in endpoint (which is kept
    # database-free on purpose).
    derived_access_read_enabled: bool
    derived_access_login_reconcile_enabled: bool
    derived_access_sync_reconcile_enabled: bool
    # Team Member Leave Approval (CP-03) UI flag - not sensitive.
    leave_approval_ui_enabled: bool = False


@router.get("/config", response_model=PublicConfigOut)
def read_public_config(settings: Settings = Depends(get_settings)) -> PublicConfigOut:
    return PublicConfigOut(
        environment=settings.environment,
        dev_auth_enabled=is_dev_auth_available(settings),
        derived_access_read_enabled=settings.derived_access_read_enabled,
        derived_access_login_reconcile_enabled=settings.derived_access_login_reconcile_enabled,
        derived_access_sync_reconcile_enabled=settings.derived_access_sync_reconcile_enabled,
        leave_approval_ui_enabled=settings.leave_approval_ui_enabled,
    )
