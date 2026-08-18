"""
Dev-only router: lists seeded identities so a local frontend can offer a
role selector without hardcoding emails. Every route 404s unless the
server's own ENVIRONMENT is literally "dev" — see app/core/dev_auth.py's
module docstring for why this can't be enabled from outside.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.dev_auth import is_dev_auth_available
from app.models.assignment import STATUS_ACTIVE, UserClientAssignment
from app.models.user import User

router = APIRouter(prefix="/dev", tags=["dev"])


class DevIdentityOut(BaseModel):
    email: str
    display_name: str
    is_portal_admin: bool
    relationship_summary: str


def _require_dev(settings: Settings) -> None:
    if not is_dev_auth_available(settings):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


@router.get("/identities", response_model=list[DevIdentityOut])
def list_dev_identities(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[DevIdentityOut]:
    _require_dev(settings)

    users = db.query(User).order_by(User.email).all()
    out = []
    for user in users:
        if user.is_portal_admin:
            summary = "Portal Admin"
        else:
            rels = (
                db.query(UserClientAssignment)
                .filter(UserClientAssignment.user_id == user.id, UserClientAssignment.status == STATUS_ACTIVE)
                .all()
            )
            if not rels:
                summary = "No active relationship"
            else:
                parts = [f"{r.assignment_type}{f'/{r.manager_scope}' if r.manager_scope else ''}" for r in rels]
                summary = ", ".join(parts)
        out.append(
            DevIdentityOut(
                email=user.email, display_name=user.display_name, is_portal_admin=user.is_portal_admin,
                relationship_summary=summary,
            )
        )
    return out
