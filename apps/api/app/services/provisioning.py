"""
User provisioning / preassignment activation policy (FLOW.md §8 P0-2,
Gate 2).

Entra proves identity; this module decides what portal identity that maps
to. Rules:

- entra_object_id is the trusted identity after first login (FLOW.md §5) —
  once a User row exists for an object id, that row is always returned;
  email is never used to re-match an already-provisioned identity.
- The verified email/display-name from the token DO keep the User row's
  own fields current: an existing user whose verified email changed has
  it updated here (Entra object id stays the anchor), and the change is
  audited (identity.email_updated). A blank incoming value never
  overwrites a good one.
- A matching approved/pending PortalPreassignment is converted exactly
  once, for BOTH a brand-new user and an existing user (a pre-assignment
  created after someone first registered must not be ignored). Conversion
  records converted_at/converted_user_id and emits preassignment.convert.
  Only mode=ADD is honoured this release.
- A client_id_hint that doesn't resolve to a real, active client never
  silently grants broader access.
- No matching preassignment => a bare authenticated User row with zero
  relationships (FLOW.md §13 case 2 - a normal, fail-closed state).

Automatic relationship-derived access (Business Partner / Client Manager)
is NOT done here - see app/services/derived_access.py, triggered from
app/api/deps.py (narrow, throttled) and the sync orchestrator (full).
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.core.protected_admin import enforce_owner_protection, ensure_protected_owner_role
from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_USER,
    CLIENT_WIDE,
    DIJI_CS,
    TEAM_SCOPED,
    ManagerEmployeeAssignment,
    UserClientAssignment,
)
from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.preassignment import (
    MANAGER_SCOPE_CLIENT_WIDE,
    MANAGER_SCOPE_TEAM_SCOPED,
    STATUS_APPROVED,
    STATUS_CONVERTED,
    STATUS_PENDING,
    SUPPORTED_MODES,
    TEAM_MEMBER_STATUS_ACTIVE,
    PortalPreassignment,
    PortalPreassignmentEmployeeAssignment,
)
from app.models.preassignment_team_exclusion import (
    EXCLUSION_STATUS_ACTIVE as PREASSIGNMENT_EXCLUSION_STATUS_ACTIVE,
)
from app.models.preassignment_team_exclusion import (
    PortalPreassignmentTeamExclusion,
)
from app.models.team_member_override import EXCLUSION_STATUS_ACTIVE, TeamMemberExclusion
from app.models.user import User
from app.services.scope import _bamboo_client_manager_employee_ids, team_member_employee_ids_valid_for_client

PORTAL_ADMIN_ROLE = "PORTAL_ADMIN"
_ACTIVATABLE_CLIENT_ROLES = (CLIENT_USER, CLIENT_MANAGER, DIJI_CS)

# Order matters: preferred_username (v2) is the primary, human-facing UPN
# claim; email is a v1/optional-claim fallback; upn is the v1-token
# equivalent of preferred_username; unique_name is the last-resort v1
# fallback. The first non-blank claim wins - never merged/concatenated.
EMAIL_CLAIM_KEYS = ("preferred_username", "email", "upn", "unique_name")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def resolve_entra_email(claims: dict) -> str:
    """
    Resolves a usable email from a validated token's claims, trying
    EMAIL_CLAIM_KEYS in order and returning the first non-blank (trimmed)
    value. Returns "" if none of them are usable - callers MUST treat that
    as a structured authentication failure, never provision a user with a
    blank email (see get_or_provision_user's own defensive guard below).
    """
    for key in EMAIL_CLAIM_KEYS:
        value = claims.get(key)
        if value is None:
            continue
        trimmed = str(value).strip()
        if trimmed:
            return trimmed
    return ""


def _audit(
    db: Session,
    *,
    actor_user_id: uuid.UUID,
    action: str,
    target_type: str,
    target_id: str,
    details: dict,
) -> None:
    """Non-committing audit write - flushed by get_or_provision_user's single commit."""
    db.add(
        AuditEvent(
            actor_user_id=actor_user_id,
            action=action,
            correlation_id=str(actor_user_id),
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    )


def _refresh_identity(db: Session, user: User, *, email: str, normalized: str, display_name: str) -> bool:
    """
    Keeps the User row's email/display_name aligned with the verified
    token claim. entra_object_id stays the identity anchor and is never
    touched here.

    - A verified email that differs from the stored one is applied (this
      fixes the historical "email_normalized never updated after
      provisioning" bug). This is an identity-sensitive event: the change
      is audited (identity.email_updated), the user is flagged for
      re-evaluation, AND the user's derived access is QUARANTINED
      (derived_access_quarantined_at) - compute_scope() will ignore every
      derived grant for this user until a clean reconciliation clears it.
      Grants are re-derived by the reconciler, never blindly re-keyed here.
    - display_name is only ever backfilled when currently blank (a token
      "name" claim is not authoritative enough to overwrite a good value).
    - A blank incoming value never overwrites anything.
    """
    changed = False

    if email and normalized and user.email_normalized != normalized:
        old_normalized = user.email_normalized
        user.email = email
        user.email_normalized = normalized
        user.needs_derived_reconcile = True
        user.derived_access_quarantined_at = user.derived_access_quarantined_at or datetime.now(UTC)
        changed = True
        _audit(
            db,
            actor_user_id=user.id,
            action="identity.email_updated",
            target_type="user",
            target_id=str(user.id),
            details={"old_email_normalized": old_normalized, "new_email_normalized": normalized},
        )

    if display_name and not user.display_name:
        user.display_name = display_name
        changed = True

    return changed


def resolve_preassignment_client_hint(db: Session, preassignment: PortalPreassignment) -> Client | None:
    """
    Resolves a preassignment's client_id_hint to a real, active Client row,
    or None if the role isn't client-based, the hint is blank/malformed, or
    it doesn't resolve. Shared, read-only logic used by both
    _activate_preassignment (the real activation path, below) and
    app/services/derived_access.py::compute_prospective_scope (the
    pre-login View-As preview, Task 5) - the two must stay in lockstep so a
    prospective preview and the eventual real first login agree exactly.
    Deliberately excludes PORTAL_ADMIN (no client is ever involved) - the
    caller decides separately whether that role applies.
    """
    if preassignment.intended_role not in _ACTIVATABLE_CLIENT_ROLES:
        # Anything else (e.g. a stray DIJI_BP, or PORTAL_ADMIN) needs
        # handling the caller does itself - never guessed here.
        return None
    if not preassignment.client_id_hint:
        return None
    # client_id_hint is a plain String(64), not an FK - a malformed value
    # is a real possibility. Parse before querying (a plain str against a
    # native Uuid column raises).
    try:
        hint_id = uuid.UUID(preassignment.client_id_hint)
    except (ValueError, AttributeError):
        return None
    return db.query(Client).filter(Client.id == hint_id, Client.is_active == true()).first()


# Mirrors admin.py's _CLIENT_MANDATORY_PREASSIGNMENT_ROLES: a CLIENT_USER/
# CLIENT_MANAGER preassignment is meaningless without a real client, so an
# unresolvable hint here must block conversion rather than silently no-op
# it - see _activate_preassignment below. DIJI_CS stays optional (its
# existing behaviour: consumed either way, relationship created only if a
# client resolves).
_CLIENT_MANDATORY_ROLES = (CLIENT_USER, CLIENT_MANAGER)


def _resolve_manager_scope(preassignment: PortalPreassignment) -> str:
    """
    A CLIENT_MANAGER pre-assignment's effective scope. A NULL manager_scope
    (every row created before this release) is interpreted as CLIENT_WIDE -
    the historical, pre-release behaviour every existing pending Client
    Manager pre-assignment was created under. This is a one-time,
    documented compatibility interpretation (see
    app/models/preassignment.py), never a path by which a NEW
    pre-assignment can reach conversion without an explicit admin choice -
    the create/update endpoints reject a missing manager_scope outright.
    """
    return preassignment.manager_scope or MANAGER_SCOPE_CLIENT_WIDE


def _team_scope_conversion_blocked_reason(
    db: Session, preassignment: PortalPreassignment, client: Client
) -> tuple[str, dict] | None:
    """
    Re-validates every selected team member at the moment of conversion
    (not just at pre-assignment create/edit time - the employee roster can
    change between then and first login). Returns (reason_code, details)
    if conversion must be blocked, else None. Never partially provisions -
    the caller checks this BEFORE creating anything.
    """
    team_rows = (
        db.query(PortalPreassignmentEmployeeAssignment)
        .filter(
            PortalPreassignmentEmployeeAssignment.portal_preassignment_id == preassignment.id,
            PortalPreassignmentEmployeeAssignment.status == TEAM_MEMBER_STATUS_ACTIVE,
        )
        .all()
    )
    if not team_rows:
        return "no_team_members_selected", {"selected_count": 0}

    employee_ids = {row.employee_id for row in team_rows}
    valid_ids = team_member_employee_ids_valid_for_client(db, employee_ids, client.id)
    invalid_ids = employee_ids - valid_ids
    if invalid_ids:
        return "invalid_team_members", {
            "selected_count": len(employee_ids),
            "invalid_count": len(invalid_ids),
        }
    return None


def _activate_preassignment(db: Session, user: User, preassignment: PortalPreassignment) -> bool:
    """
    Applies the intended role/relationship. Does NOT touch preassignment
    status/provenance - that is centralized in _maybe_convert_preassignment
    so "converted exactly once, with an actor and a timestamp" lives in one
    place. Returns False when a CLIENT_USER/CLIENT_MANAGER preassignment's
    client_id_hint does not resolve, OR when a Team-scoped manager's
    selected team can no longer be safely honoured - in both cases the
    caller must NOT mark the row CONVERTED (that would silently grant
    wrong/no access, forever, with no visible trace - see
    preassignment.convert_blocked). A Team-scoped pre-assignment NEVER
    falls back to Client-wide and NEVER partially provisions: the
    UserClientAssignment and every ManagerEmployeeAssignment are only ever
    added together, in this one still-uncommitted transaction (the caller,
    get_or_provision_user, performs the single commit).
    """
    if preassignment.intended_role == PORTAL_ADMIN_ROLE:
        # Global role, not a client relationship - explicitly admin-
        # approved in advance (an existing Portal Admin created this via
        # the admin API), so activating it does not violate "never
        # auto-promote": the decision was already made by a human admin.
        user.is_portal_admin = True
        return True

    client = resolve_preassignment_client_hint(db, preassignment)
    if not client:
        if preassignment.intended_role in _CLIENT_MANDATORY_ROLES:
            return False
        # DIJI_CS (or any future non-mandatory client-based role): the
        # intent is consumed (status will be marked CONVERTED by the
        # caller) but NO relationship is created - an admin grants it
        # manually if still wanted. New preassignments for CLIENT_USER/
        # CLIENT_MANAGER can no longer reach this branch (the create
        # endpoint requires a valid client) - it only remains reachable by
        # legacy rows predating that validation, and those are handled by
        # the branch above instead.
        return True

    if preassignment.intended_role != CLIENT_MANAGER:
        db.add(
            UserClientAssignment(
                user_id=user.id,
                client_id=client.id,
                assignment_type=preassignment.intended_role,
                manager_scope=None,
            )
        )
        return True

    effective_scope = _resolve_manager_scope(preassignment)

    if effective_scope == MANAGER_SCOPE_TEAM_SCOPED:
        blocked = _team_scope_conversion_blocked_reason(db, preassignment, client)
        if blocked:
            reason, details = blocked
            _audit(
                db,
                actor_user_id=user.id,
                action="preassignment.convert_blocked",
                target_type="portal_preassignment",
                target_id=str(preassignment.id),
                details={
                    "reason": reason,
                    "intended_role": preassignment.intended_role,
                    "manager_scope": effective_scope,
                    **details,
                },
            )
            return False

        assignment = UserClientAssignment(
            user_id=user.id,
            client_id=client.id,
            assignment_type=CLIENT_MANAGER,
            manager_scope=TEAM_SCOPED,
        )
        db.add(assignment)
        db.flush()  # need assignment.id for the ManagerEmployeeAssignment rows below

        team_rows = (
            db.query(PortalPreassignmentEmployeeAssignment)
            .filter(
                PortalPreassignmentEmployeeAssignment.portal_preassignment_id == preassignment.id,
                PortalPreassignmentEmployeeAssignment.status == TEAM_MEMBER_STATUS_ACTIVE,
            )
            .all()
        )
        for team_row in team_rows:
            db.add(
                ManagerEmployeeAssignment(
                    user_client_assignment_id=assignment.id,
                    employee_id=team_row.employee_id,
                    granted_by_user_id=None,
                )
            )
        _audit(
            db,
            actor_user_id=user.id,
            action="preassignment.team_assignments_created",
            target_type="user_client_assignment",
            target_id=str(assignment.id),
            details={"client_id": str(client.id), "team_member_count": len(team_rows)},
        )
        _carry_forward_preassignment_exclusions(
            db,
            user=user,
            preassignment=preassignment,
            assignment=assignment,
            client=client,
        )
        return True

    # CLIENT_WIDE (explicit choice, or a legacy NULL-scope row interpreted
    # as CLIENT_WIDE for compatibility - see _resolve_manager_scope). Never
    # creates any individual team-member assignment.
    db.add(
        UserClientAssignment(
            user_id=user.id,
            client_id=client.id,
            assignment_type=CLIENT_MANAGER,
            manager_scope=CLIENT_WIDE,
        )
    )
    return True


def _carry_forward_preassignment_exclusions(
    db: Session,
    *,
    user: User,
    preassignment: PortalPreassignment,
    assignment: UserClientAssignment,
    client: Client,
) -> None:
    """
    At real TEAM_SCOPED conversion (immediately after the real
    UserClientAssignment + ManagerEmployeeAssignment rows above are
    created, same uncommitted transaction), carries forward every
    surviving ACTIVE PortalPreassignmentTeamExclusion on this
    preassignment into a real TeamMemberExclusion row - but only after
    re-validating the excluded employee is STILL BambooHR-derived for
    this exact email+client at the moment of conversion (the same
    current-validity source app/services/scope.py's resolver itself
    uses). A stale exclusion (the named employee drifted off this client,
    or was never otherwise valid) is skipped, never blocks conversion,
    and is audited rather than silently dropped. Both outcomes stay
    inside the same uncommitted transaction as the rest of conversion -
    atomic, no partially-converted state ever observable.
    """
    exclusions = (
        db.query(PortalPreassignmentTeamExclusion)
        .filter(
            PortalPreassignmentTeamExclusion.portal_preassignment_id == preassignment.id,
            PortalPreassignmentTeamExclusion.status == PREASSIGNMENT_EXCLUSION_STATUS_ACTIVE,
        )
        .all()
    )
    if not exclusions:
        return

    currently_valid_ids = _bamboo_client_manager_employee_ids(
        db, email_normalized=user.email_normalized, client_id=client.id
    )
    for exclusion in exclusions:
        if exclusion.employee_id in currently_valid_ids:
            db.add(
                TeamMemberExclusion(
                    user_client_assignment_id=assignment.id,
                    employee_id=exclusion.employee_id,
                    status=EXCLUSION_STATUS_ACTIVE,
                    reason=exclusion.reason,
                    created_by_user_id=exclusion.created_by_user_id,
                )
            )
            db.flush()
            new_exclusion = (
                db.query(TeamMemberExclusion)
                .filter(
                    TeamMemberExclusion.user_client_assignment_id == assignment.id,
                    TeamMemberExclusion.employee_id == exclusion.employee_id,
                )
                .order_by(TeamMemberExclusion.created_at.desc())
                .first()
            )
            _audit(
                db,
                actor_user_id=user.id,
                action="team_member_exclusion.carried_forward",
                target_type="team_member_exclusion",
                target_id=str(new_exclusion.id) if new_exclusion else str(exclusion.id),
                details={
                    "user_client_assignment_id": str(assignment.id),
                    "employee_id": str(exclusion.employee_id),
                    "source_portal_preassignment_team_exclusion_id": str(exclusion.id),
                    "originally_created_by_user_id": (
                        str(exclusion.created_by_user_id) if exclusion.created_by_user_id else None
                    ),
                },
            )
        else:
            _audit(
                db,
                actor_user_id=user.id,
                action="preassignment_team_exclusion.carry_forward_skipped_stale",
                target_type="preassignment_team_exclusion",
                target_id=str(exclusion.id),
                details={
                    "employee_id": str(exclusion.employee_id),
                    "reason": "no_longer_bamboo_derived_for_client",
                },
            )


def find_matching_preassignment(db: Session, email_normalized: str) -> PortalPreassignment | None:
    """
    The most recent PENDING/APPROVED preassignment for a normalized email,
    or None. Shared query used by _maybe_convert_preassignment (real first
    login, below) and compute_prospective_scope (pre-login View-As preview,
    Task 5) - kept identical so a preview sees exactly the preassignment
    that would actually convert on first login.
    """
    if not email_normalized:
        return None
    return (
        db.query(PortalPreassignment)
        .filter(
            PortalPreassignment.email_normalized == email_normalized,
            PortalPreassignment.status.in_((STATUS_PENDING, STATUS_APPROVED)),
        )
        .order_by(PortalPreassignment.created_at.desc())
        .first()
    )


def _maybe_convert_preassignment(db: Session, user: User) -> bool:
    """
    Converts a matching PENDING/APPROVED preassignment for this user
    exactly once (works for both new and existing users). Returns True if
    anything was written.
    """
    if not user.email_normalized:
        return False

    preassignment = find_matching_preassignment(db, user.email_normalized)
    if not preassignment:
        return False

    if preassignment.mode not in SUPPORTED_MODES:
        # REPLACE / RESTRICT are reserved and not acted on this release -
        # leave the row untouched, record why it did not convert.
        _audit(
            db,
            actor_user_id=user.id,
            action="preassignment.convert",
            target_type="portal_preassignment",
            target_id=str(preassignment.id),
            details={"skipped": "unsupported_mode", "mode": preassignment.mode},
        )
        return False

    if not _activate_preassignment(db, user, preassignment):
        # CLIENT_USER/CLIENT_MANAGER with a missing/inactive/invalid
        # client_id_hint (a legacy row predating the mandatory-client
        # validation on create). Leave it PENDING/APPROVED - visible in the
        # Preassignment register, fixable by an admin, and retried on this
        # person's next login - rather than silently marking it CONVERTED
        # with no relationship ever created.
        _audit(
            db,
            actor_user_id=user.id,
            action="preassignment.convert_blocked",
            target_type="portal_preassignment",
            target_id=str(preassignment.id),
            details={
                "reason": "missing_or_inactive_client",
                "intended_role": preassignment.intended_role,
                "email_normalized": preassignment.email_normalized,
            },
        )
        return False

    preassignment.status = STATUS_CONVERTED
    preassignment.converted_at = datetime.now(UTC)
    preassignment.converted_user_id = user.id
    _audit(
        db,
        actor_user_id=user.id,
        action="preassignment.convert",
        target_type="portal_preassignment",
        target_id=str(preassignment.id),
        details={
            "intended_role": preassignment.intended_role,
            "email_normalized": preassignment.email_normalized,
            "client_id_hint": preassignment.client_id_hint,
        },
    )
    return True


def _maybe_complete_invitation_first_login(db: Session, user: User) -> None:
    """
    Portal Invitations hook: on a successful first provision, promote a
    non-terminal invitation for this user's email to
    first_login_completed + audit. Additive, best-effort, same transaction;
    never blocks sign-in.
    """
    try:
        from app.services.invitations import record_first_login

        inv = record_first_login(db, user=user)
        if inv is not None:
            _audit(
                db,
                actor_user_id=user.id,
                action="invitation.first_login_completed",
                target_type="portal_invitation",
                target_id=str(inv.id),
                details={"email_normalized": inv.email_normalized},
            )
    except Exception:  # noqa: BLE001 - invitations must never break auth
        pass


def get_or_provision_user(db: Session, *, entra_object_id: str, email: str, display_name: str) -> User:
    """
    entra_object_id (oid) is the sole stable identity: once a User row
    exists for an oid, that row is always returned, and email is never
    used to re-match an already-provisioned identity. The verified
    email/display-name still keep the row's own fields current
    (_refresh_identity). A brand-new user is never created with a blank
    email - the caller must reject a token with no usable email claim
    first, and this function defends that invariant independently.
    """
    email = (email or "").strip()
    display_name = (display_name or "").strip()
    normalized = normalize_email(email)

    existing = db.query(User).filter(User.entra_object_id == entra_object_id).first()
    if existing:
        changed = _refresh_identity(
            db, existing, email=email, normalized=normalized, display_name=display_name
        )
        if _maybe_convert_preassignment(db, existing):
            changed = True
        # The permanently protected system owner is always an active Portal
        # Admin, self-healing even if the DB row predates is_protected or
        # was tampered with. Never demotes/unprotects anyone else. Also
        # ensures the owner holds the portal_administrator role grant
        # alongside the legacy boolean (architecture plan dual-read window).
        owner_flags_changed = enforce_owner_protection(existing)
        owner_role_changed = ensure_protected_owner_role(db, existing)
        if owner_flags_changed or owner_role_changed:
            changed = True
            _audit(
                db,
                actor_user_id=existing.id,
                action="user.owner_protection_enforced",
                target_type="user",
                target_id=str(existing.id),
                details={"role_granted": owner_role_changed},
            )
        if changed:
            db.commit()
            db.refresh(existing)
        return existing

    if not email or not normalized:
        raise ValueError("Cannot provision a new user with a blank email")

    user = User(
        entra_object_id=entra_object_id,
        email=email,
        email_normalized=normalized,
        display_name=display_name,
        is_active=True,
    )
    db.add(user)
    db.flush()

    # email_normalized is indexed, not unique - a legitimate oid rotation
    # can carry the same email. Detect and audit the collision instead of
    # blocking sign-in.
    duplicate = (
        db.query(User)
        .filter(User.email_normalized == normalized, User.id != user.id, User.entra_object_id.isnot(None))
        .first()
    )
    if duplicate:
        # Identity-sensitive: this address is now shared by two Entra
        # object ids. Quarantine BOTH so neither is served derived access
        # until an admin resolves it (the reconciler also treats this
        # email as ambiguous and fails closed).
        now = datetime.now(UTC)
        user.derived_access_quarantined_at = now
        duplicate.derived_access_quarantined_at = duplicate.derived_access_quarantined_at or now
        _audit(
            db,
            actor_user_id=user.id,
            action="identity.duplicate_email_detected",
            target_type="user",
            target_id=str(duplicate.id),
            details={"email_normalized": normalized},
        )

    _maybe_convert_preassignment(db, user)
    _maybe_complete_invitation_first_login(db, user)

    # The system owner is protected + Portal Admin from their very first
    # login - never a window where the owner exists without protection.
    # Also grants the portal_administrator role alongside the legacy
    # boolean from the very first login.
    owner_flags_changed = enforce_owner_protection(user)
    owner_role_changed = ensure_protected_owner_role(db, user)
    if owner_flags_changed or owner_role_changed:
        _audit(
            db,
            actor_user_id=user.id,
            action="user.owner_protection_enforced",
            target_type="user",
            target_id=str(user.id),
            details={"role_granted": owner_role_changed},
        )

    # derived_access_reconciled_at is left NULL so the first authenticated
    # request runs the narrow derived-access reconcile (app/api/deps.py).
    db.commit()
    db.refresh(user)
    return user
