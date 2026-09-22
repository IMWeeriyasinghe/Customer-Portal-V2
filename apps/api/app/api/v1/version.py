"""
Unauthenticated build/version metadata (docs: deployment versioning).

Safe by construction: exposes only the semantic app version, the deployed
Git SHA, the build id/time, the environment label, and the DB's current
Alembic migration head - never a connection string, token, or any other
configuration value. Used by the UI footer and by environment-parity
checks (parity = app_version + git_sha + migration all matching across
Dev/UAT/Prod).
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db

router = APIRouter(tags=["version"])


class VersionOut(BaseModel):
    application: str
    version: str
    git_sha: str
    build_id: str
    build_time: str
    release_date: str
    environment: str
    # The Alembic revision the connected database is actually at. None if
    # the database is unreachable or has no alembic_version row - the rest
    # of the payload is still returned so the endpoint never 500s on a
    # transient DB blip.
    migration: str | None


def _current_migration_head(db: Session) -> str | None:
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001 - a version probe must never 500
        return None


@router.get("/version", response_model=VersionOut)
def read_version(
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> VersionOut:
    return VersionOut(
        application="Customer Portal V2",
        version=settings.app_version,
        git_sha=settings.git_sha,
        build_id=settings.build_id,
        build_time=settings.build_time,
        release_date=settings.release_date,
        environment=settings.environment,
        migration=_current_migration_head(db),
    )
