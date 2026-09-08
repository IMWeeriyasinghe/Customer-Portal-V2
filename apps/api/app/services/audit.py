import uuid

from sqlalchemy.orm import Session

from app.models.audit import AuditEvent

# Detail keys that must never land in audit_events.details - a defensive
# minimisation guard (Phase 7). Matched case-insensitively as a substring so
# "access_token", "id_token", "refreshToken", "client_secret", "authorization"
# etc. are all caught. The value is replaced with "[redacted]" rather than the
# key dropped, so a reviewer still sees that something was scrubbed.
_SENSITIVE_DETAIL_KEY_MARKERS: tuple[str, ...] = (
    "token",
    "secret",
    "password",
    "passwd",
    "authorization",
    "api_key",
    "apikey",
    "private_key",
    "session_key",
    "bearer",
    "date_of_birth",
    "dob",
    "ssn",
)
_REDACTED = "[redacted]"


def scrub_details(details: dict | None) -> dict:
    """
    Returns a shallow-then-recursive copy of ``details`` with any value whose
    key looks sensitive replaced by ``"[redacted]"``. Never raises - a
    non-dict nested value is passed through untouched.
    """
    if not details:
        return {}

    def _scrub(value):
        if isinstance(value, dict):
            out = {}
            for k, v in value.items():
                key_l = str(k).lower()
                if any(marker in key_l for marker in _SENSITIVE_DETAIL_KEY_MARKERS):
                    out[k] = _REDACTED
                else:
                    out[k] = _scrub(v)
            return out
        if isinstance(value, list):
            return [_scrub(v) for v in value]
        return value

    return _scrub(details)


def record_audit_event(
    db: Session,
    *,
    actor_user_id: uuid.UUID,
    action: str,
    correlation_id: str,
    target_type: str = "",
    target_id: str = "",
    details: dict | None = None,
    app_session_id: str = "",
    commit: bool = True,
) -> AuditEvent:
    """
    Append-only audit record (FLOW.md §6/§14). Never updated or deleted
    after creation.

    commit=True (default): the audit row is its own committed unit, the
    long-standing behaviour for callers that have already committed the
    change they are recording.

    commit=False: the row is added + flushed only, so it commits atomically
    with the caller's own pending change in a single transaction. Use this
    whenever the state change and its audit row must both land or both roll
    back (e.g. a Portal Admin role change) - the caller owns the commit.
    A flush failure here still surfaces before the caller commits, so the
    pending state change never lands without its audit row.

    ``details`` is passed through ``scrub_details`` (Phase 7) so a token /
    secret / raw DOB accidentally handed in by a caller never persists.
    ``app_session_id`` correlates the row to the caller's application session
    when known (Phase 6).
    """
    event = AuditEvent(
        actor_user_id=actor_user_id,
        action=action,
        correlation_id=correlation_id,
        target_type=target_type,
        target_id=target_id,
        details=scrub_details(details),
        app_session_id=app_session_id or "",
    )
    db.add(event)
    if commit:
        db.commit()
        db.refresh(event)
    else:
        db.flush()
    return event
