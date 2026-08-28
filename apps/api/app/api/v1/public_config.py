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
    # Non-sensitive derived-access kill switches (all default off). The
    # frontend uses derived_access_read_enabled to decide whether to
    # present derived Business Partner / Client Manager access as
    # effective vs stored-but-inactive.
    derived_access_read_enabled: bool
    derived_access_login_reconcile_enabled: bool
    derived_access_sync_reconcile_enabled: bool


@router.get("/config", response_model=PublicConfigOut)
def read_public_config(settings: Settings = Depends(get_settings)) -> PublicConfigOut:
    return PublicConfigOut(
        environment=settings.environment,
        dev_auth_enabled=is_dev_auth_available(settings),
        derived_access_read_enabled=settings.derived_access_read_enabled,
        derived_access_login_reconcile_enabled=settings.derived_access_login_reconcile_enabled,
        derived_access_sync_reconcile_enabled=settings.derived_access_sync_reconcile_enabled,
    )
