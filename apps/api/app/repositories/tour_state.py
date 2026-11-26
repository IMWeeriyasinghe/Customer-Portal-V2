import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.tour_state import TERMINAL_STATUSES, UserTourState


def list_tour_states_for_user(db: Session, *, user_id: uuid.UUID) -> list[UserTourState]:
    return db.query(UserTourState).filter(UserTourState.user_id == user_id).all()


def upsert_tour_state(
    db: Session,
    *,
    user_id: uuid.UUID,
    tour_id: str,
    status: str,
    last_step_index: int,
) -> UserTourState:
    """
    Upsert the caller's own (user_id, tour_id) row. A replay write that
    targets an already-terminal row (completed/skipped) never regresses
    it - only updated_at (and, for a genuine re-completion, completed_at)
    refreshes; the stored status itself is left alone. This is what keeps
    "replay a finished tour" a non-destructive re-confirmation rather than
    a rewind back to "started".
    """
    row = (
        db.query(UserTourState)
        .filter(UserTourState.user_id == user_id, UserTourState.tour_id == tour_id)
        .first()
    )
    if row is None:
        row = UserTourState(user_id=user_id, tour_id=tour_id, status=status, last_step_index=last_step_index)
        if status == "completed":
            row.completed_at = datetime.now(UTC)
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    if row.status in TERMINAL_STATUSES:
        # Idempotent replay: touch updated_at only, never move status
        # away from its terminal value.
        if status == "completed":
            row.completed_at = datetime.now(UTC)
        db.commit()
        db.refresh(row)
        return row

    row.status = status
    row.last_step_index = last_step_index
    if status == "completed":
        row.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(row)
    return row
