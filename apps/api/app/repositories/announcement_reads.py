import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.announcement_read import UserAnnouncementRead


def read_announcement_ids(db: Session, *, user_id: uuid.UUID) -> set[str]:
    rows = db.query(UserAnnouncementRead.announcement_id).filter(UserAnnouncementRead.user_id == user_id).all()
    return {r[0] for r in rows}


def mark_announcements_read(db: Session, *, user_id: uuid.UUID, announcement_ids: Iterable[str]) -> set[str]:
    """
    Idempotent: inserts a row only for ids not already acknowledged. A
    concurrent acknowledgement of the same id (two tabs) hits the unique
    constraint inside a savepoint and is treated as already read, never
    as an error or a duplicate.
    """
    wanted = set(announcement_ids)
    if not wanted:
        return set()
    already = read_announcement_ids(db, user_id=user_id)
    now = datetime.now(UTC)
    for announcement_id in sorted(wanted - already):
        try:
            with db.begin_nested():
                db.add(UserAnnouncementRead(user_id=user_id, announcement_id=announcement_id, read_at=now))
        except IntegrityError:
            pass
    db.commit()
    return wanted
