import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import require_portal_admin
from app.core.db import get_db
from app.models.user import User
from app.models.view_as import ViewAsSession
from app.services.audit import record_audit_event

router = APIRouter(prefix="/admin", tags=["admin"])


class StartViewAsRequest(BaseModel):
    target_user_id: uuid.UUID
    reason: str


class ViewAsSessionOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    target_user_id: uuid.UUID
    reason: str
    started_at: datetime
    ended_at: datetime | None


@router.post("/view-as", response_model=ViewAsSessionOut, status_code=status.HTTP_201_CREATED)
def start_view_as(
    payload: StartViewAsRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> ViewAsSessionOut:
    """
    Starts an audited view-as session. The authenticated actor always
    remains the Portal Admin (FLOW.md §5) — this never mutates the caller's
    own identity, only records a server-side session an authorization
    dependency can later consult to compute an *effective* scope on top of
    the admin's own.
    """
    if not payload.reason.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="A reason is required to start view-as"
        )

    target = db.query(User).filter(User.id == payload.target_user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found")

    session = ViewAsSession(
        actor_user_id=admin.id,
        target_user_id=target.id,
        reason=payload.reason.strip(),
        started_at=datetime.now(UTC),
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="view_as.start",
        correlation_id=str(session.id),
        target_type="user",
        target_id=str(target.id),
        details={"reason": session.reason},
    )

    return ViewAsSessionOut(
        id=session.id,
        actor_user_id=session.actor_user_id,
        target_user_id=session.target_user_id,
        reason=session.reason,
        started_at=session.started_at,
        ended_at=session.ended_at,
    )


@router.delete("/view-as/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def end_view_as(
    session_id: uuid.UUID,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> None:
    session = (
        db.query(ViewAsSession)
        .filter(ViewAsSession.id == session_id, ViewAsSession.actor_user_id == admin.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="View-as session not found")

    if session.ended_at is None:
        session.ended_at = datetime.now(UTC)
        db.commit()

        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="view_as.end",
            correlation_id=str(session.id),
            target_type="user",
            target_id=str(session.target_user_id),
        )
