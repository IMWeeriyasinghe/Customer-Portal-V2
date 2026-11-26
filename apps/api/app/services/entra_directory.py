"""
Entra directory match (2.13.0) - the single shared implementation for both
the "Entra match" column the Portal Invitations admin screen shows, and the
real Microsoft Graph directory sync that keeps ``entra_directory``
populated.

Deterministic matching order (see ``resolve_entra_match``):
  1. a trusted Entra object ID already captured from this person's own
     successful Portal login (``User.entra_object_id``) - "oid". Never
     requires that OID to also already be present in the directory cache;
     the login token itself is the stronger signal. If the cache DOES have
     a row for it, the result is enriched with that row's details.
  2. otherwise, an exact, case-insensitive, normalized email/UPN match
     against the synced directory cache - "email".
  3. otherwise, "not_synced" if the directory has never completed a
     successful sync (``EntraDirectorySyncState.last_success_at is None``)
     - never collapsed into "none", so the UI can never claim "this person
     has no Entra account" when the truth is "we never actually checked".
  4. otherwise, a genuine "none" - the directory has synced successfully
     at least once and this identity genuinely was not found in it.

This replaces two previously-divergent implementations:
``app/services/invitations.py::list_candidates`` (used to require the
login OID to also be cache-matched before calling it "oid") and
``app/api/v1/invitations.py::_match_confidence_for`` (already trusted the
login OID alone, but never checked ``other_mails`` and had no "not_synced"
concept). Both call sites now use this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.graph.directory_client import (
    GraphDirectoryClient,
    GraphDirectoryError,
    GraphPermissionError,
)
from app.models.invitation import ENTRA_DIRECTORY_SYNC_STATE_ID, EntraDirectoryEntry, EntraDirectorySyncState
from app.models.user import User


@dataclass
class EntraMatchResult:
    status: str  # "oid" | "email" | "not_synced" | "none"
    entra_object_id: str
    external_state: str


@dataclass
class EntraDirectorySyncResult:
    synced: bool
    users_retrieved: int
    created: int
    updated: int
    removed: int
    unchanged: int
    error: str | None
    permission_denied: bool = False


def build_directory_lookup(db: Session) -> tuple[dict[str, EntraDirectoryEntry], dict[str, EntraDirectoryEntry]]:
    """
    Bulk prefetch for a caller resolving many candidates at once
    (``list_candidates``) - avoids one DB round-trip per candidate. Pass
    the two dicts this returns into ``resolve_entra_match`` as
    ``directory_by_oid``/``directory_by_mail``.
    """
    dir_by_oid = {
        d.entra_object_id: d
        for d in db.query(EntraDirectoryEntry).filter(EntraDirectoryEntry.entra_object_id != "").all()
    }
    dir_by_mail: dict[str, EntraDirectoryEntry] = {}
    for d in db.query(EntraDirectoryEntry).all():
        for m in filter(None, [d.mail.lower(), *(x.strip().lower() for x in d.other_mails.split(","))]):
            dir_by_mail.setdefault(m, d)
    return dir_by_oid, dir_by_mail


def _directory_has_synced_successfully(db: Session) -> bool:
    state = db.get(EntraDirectorySyncState, ENTRA_DIRECTORY_SYNC_STATE_ID)
    return state is not None and state.last_success_at is not None


def resolve_entra_match(
    db: Session,
    *,
    user: User | None,
    email_normalized: str,
    directory_by_oid: dict[str, EntraDirectoryEntry] | None = None,
    directory_by_mail: dict[str, EntraDirectoryEntry] | None = None,
) -> EntraMatchResult:
    """
    `directory_by_oid`/`directory_by_mail` are an optional bulk-prefetch
    seam (see ``build_directory_lookup``) - when omitted, this queries the
    DB directly for this one email/oid, which is fine for a single
    invitation call site (``_match_confidence_for``) but would be an N+1
    pattern if used in a loop over many candidates.
    """
    if user is not None and user.entra_object_id:
        row: EntraDirectoryEntry | None
        if directory_by_oid is not None:
            row = directory_by_oid.get(user.entra_object_id)
        else:
            row = (
                db.query(EntraDirectoryEntry)
                .filter(EntraDirectoryEntry.entra_object_id == user.entra_object_id)
                .first()
            )
        if row is not None:
            return EntraMatchResult("oid", row.entra_object_id, row.external_state)
        return EntraMatchResult("oid", user.entra_object_id, "")

    email_lower = (email_normalized or "").strip().lower()
    row = None
    if directory_by_mail is not None:
        row = directory_by_mail.get(email_lower)
    elif email_lower:
        row = db.query(EntraDirectoryEntry).filter(EntraDirectoryEntry.mail == email_lower).first()
        if row is None:
            for candidate in db.query(EntraDirectoryEntry).filter(EntraDirectoryEntry.other_mails != "").all():
                others = [x.strip().lower() for x in candidate.other_mails.split(",")]
                if email_lower in others:
                    row = candidate
                    break
    if row is not None:
        return EntraMatchResult("email", row.entra_object_id, row.external_state)

    if not _directory_has_synced_successfully(db):
        return EntraMatchResult("not_synced", "", "")
    return EntraMatchResult("none", "", "")


def sync_entra_directory(
    db: Session,
    *,
    client: GraphDirectoryClient | None = None,
) -> EntraDirectorySyncResult:
    """
    Fetches the full Graph ``/users`` list BEFORE touching the local
    cache (``client.list_users()`` raises on any failure, partial or
    otherwise - nothing partial is ever used). Only on full success does
    this diff against the existing ``entra_directory`` rows: upsert by
    ``entra_object_id``, delete any cached row no longer present in the
    Graph response. A failure leaves ``entra_directory`` completely
    untouched and only updates ``last_attempted_at``/``last_error`` on the
    sync-state row - ``last_success_at`` and the cache itself are
    unconditionally preserved from the last successful run.
    """
    client = client or GraphDirectoryClient()
    settings = get_settings()
    now = datetime.now(UTC)
    state = db.get(EntraDirectorySyncState, ENTRA_DIRECTORY_SYNC_STATE_ID)
    if state is None:
        state = EntraDirectorySyncState(id=ENTRA_DIRECTORY_SYNC_STATE_ID)
        db.add(state)

    try:
        users = client.list_users()
    except GraphDirectoryError as exc:
        state.last_attempted_at = now
        state.last_error = str(exc)[:1024]
        db.commit()
        return EntraDirectorySyncResult(
            synced=False,
            users_retrieved=0,
            created=0,
            updated=0,
            removed=0,
            unchanged=0,
            error=state.last_error,
            permission_denied=isinstance(exc, GraphPermissionError),
        )

    existing_by_oid = {
        d.entra_object_id: d
        for d in db.query(EntraDirectoryEntry).filter(EntraDirectoryEntry.entra_object_id != "").all()
    }
    seen_oids: set[str] = set()
    created = updated = unchanged = 0

    for raw in users:
        oid = (raw.get("id") or "").strip()
        if not oid:
            continue
        seen_oids.add(oid)
        upn = (raw.get("userPrincipalName") or "").strip()
        display_name = (raw.get("displayName") or "").strip()
        mail = (raw.get("mail") or "").strip().lower()
        other_mails = ",".join(
            sorted({m.strip().lower() for m in (raw.get("otherMails") or []) if m and m.strip()})
        )
        user_type = (raw.get("userType") or "").strip()
        external_state = (raw.get("externalUserState") or "").strip()

        row = existing_by_oid.get(oid)
        if row is None:
            # Not in existing_by_oid yet - either genuinely new, or (rare,
            # but Graph pagination can in principle repeat a row across a
            # page boundary) a duplicate of one already created earlier in
            # THIS SAME run. Track every created-this-run row in
            # existing_by_oid too, so a same-run repeat updates it instead
            # of attempting a second INSERT against the unique constraint.
            row = EntraDirectoryEntry(
                entra_object_id=oid,
                tenant_id=settings.entra_tenant_id,
                upn=upn,
                display_name=display_name,
                mail=mail,
                other_mails=other_mails,
                user_type=user_type,
                external_state=external_state,
                creation_type="",
                synced_at=now,
            )
            db.add(row)
            existing_by_oid[oid] = row
            created += 1
        else:
            changed = (
                row.upn != upn
                or row.display_name != display_name
                or row.mail != mail
                or row.other_mails != other_mails
                or row.user_type != user_type
                or row.external_state != external_state
            )
            row.upn = upn
            row.display_name = display_name
            row.mail = mail
            row.other_mails = other_mails
            row.user_type = user_type
            row.external_state = external_state
            row.tenant_id = settings.entra_tenant_id
            row.synced_at = now
            if changed:
                updated += 1
            else:
                unchanged += 1

    removed = 0
    for oid, row in existing_by_oid.items():
        if oid not in seen_oids:
            db.delete(row)
            removed += 1

    state.last_attempted_at = now
    state.last_success_at = now
    state.last_error = ""
    state.users_retrieved = len(users)
    state.created_count = created
    state.updated_count = updated
    state.removed_count = removed

    db.commit()
    return EntraDirectorySyncResult(
        synced=True,
        users_retrieved=len(users),
        created=created,
        updated=updated,
        removed=removed,
        unchanged=unchanged,
        error=None,
    )


__all__ = [
    "EntraDirectorySyncResult",
    "EntraMatchResult",
    "build_directory_lookup",
    "resolve_entra_match",
    "sync_entra_directory",
]
