"""
In-app Team Member Leave Approval notifications (v2.31.0) - /api/v1/leave/notifications.

* GET answers ``{enabled: false}`` while LEAVE_APPROVAL_UI_ENABLED is off, so
  the header can poll it safely; POST then 404s.
* Every item is revalidated against the caller's CURRENT approval authority
  on every read (app/services/notifications/leave_approval_inbox.py).
* View-As shows the TARGET's notifications read-only (``preview: true``);
  marking read is refused with 403 ``view_as_read_only``. A prospective
  (pre-login) preview has no notifications.
* Reading never changes a leave request.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_active_view_as_session, get_current_user, get_effective_user
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.user import User
from app.models.view_as import TARGET_KIND_PROSPECTIVE, ViewAsSession
from app.schemas.leave_approvals import (
    LeaveNotificationListOut,
    LeaveNotificationOut,
    LeaveNotificationReadIn,
    LeaveNotificationReadOut,
)
from app.services.notifications.leave_approval_inbox import LIST_LIMIT, list_inbox, mark_read

router = APIRouter(prefix="/leave/notifications", tags=["leave-notifications"])


@router.get("", response_model=LeaveNotificationListOut)
def list_leave_notifications(
    limit: int = Query(LIST_LIMIT, ge=1, le=50),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    effective_user: User = Depends(get_effective_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> LeaveNotificationListOut:
    if not settings.leave_approval_ui_enabled:
        return LeaveNotificationListOut(enabled=False)
    preview = session is not None
    if preview and (session.target_kind == TARGET_KIND_PROSPECTIVE or effective_user.id == real_user.id):
        # No users row to read for (get_effective_user fell back to the operator).
        return LeaveNotificationListOut(enabled=True, read_only=True, preview=True)
    user = effective_user if preview else real_user
    entries, unread = list_inbox(db, settings, user, limit=limit)
    return LeaveNotificationListOut(
        enabled=True,
        read_only=preview,
        preview=preview,
        unread=unread,
        items=[LeaveNotificationOut(**e.__dict__) for e in entries],
    )


@router.post("/read", response_model=LeaveNotificationReadOut)
def mark_leave_notifications_read(
    body: LeaveNotificationReadIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> LeaveNotificationReadOut:
    """Marks the caller's own items read (by id, by request, or all)."""
    if not settings.leave_approval_ui_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    if session is not None:
        raise HTTPException(
            status_code=403,
            detail={
                "error_code": "view_as_read_only",
                "message": "Notifications cannot be changed while viewing as another user.",
            },
        )
    changed = mark_read(db, real_user, item_ids=body.ids or None, request_id=body.request_id, all_items=body.all)
    _entries, unread = list_inbox(db, settings, real_user, limit=1)
    return LeaveNotificationReadOut(changed=changed, unread=unread)
