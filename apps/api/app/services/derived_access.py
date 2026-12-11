"""
Derived-access reconciliation (approved hybrid model).

Two entry points, one shared diff:
- reconcile_user()  - narrow, one identity, run on login via app/api/deps.py
                      when throttled conditions apply (never every request).
- reconcile_all()   - full, every matched identity, run as the last stage
                      of a BambooHR sync (app/services/sync/orchestrator.py),
                      with dry-run support.

Authoritative sources:
- Business Partner : Employee.manager_email (BambooHR "Reports To" - see
                     app/integrations/bamboo/source.py). Grants EMPLOYEE-level
                     visibility only, never the employee's client.
- Client Manager   : client_managers + employee_client_assignment_managers
                     (BambooHR Client Details). Always TEAM_SCOPED - the
                     visible employees are still resolved live per request
                     by scope.py::_bamboo_client_manager_employee_ids from
                     the current junctions.

Safety:
- Entra object id is the identity anchor; email is only a discovery key.
- Blank email  -> derive nothing; revoke any existing derived grants.
- Ambiguous normalized email (>=2 users with an entra object id) -> fail
  closed: derive nothing; revoke existing derived grants; audit
  derived_access.reconciliation_failed.
- An active DerivedAccessSuppression for a grant's source_key blocks
  (re)creation and revokes it if currently active.
- Removal is a soft revoke (status=REVOKED), never a delete - history kept.

Nothing here commits. The caller owns the transaction boundary.
"""
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, true
from sqlalchemy.orm import Session

from app.models.assignment import CLIENT_MANAGER, CLIENT_WIDE
from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.derived_access import (
    DERIVED_MANAGER_SCOPE,
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    KIND_CLIENT_MANAGER,
    SOURCE_CLIENT_DETAILS,
    SOURCE_REPORTS_TO,
    DerivedAccessGrant,
    DerivedAccessSuppression,
    bp_source_key,
    cm_source_key,
)
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.preassignment import (
    MANAGER_SCOPE_TEAM_SCOPED,
    TEAM_MEMBER_STATUS_ACTIVE,
    PortalPreassignmentEmployeeAssignment,
)
from app.models.preassignment_team_exclusion import (
    EXCLUSION_STATUS_ACTIVE as PREASSIGNMENT_EXCLUSION_STATUS_ACTIVE,
)
from app.models.preassignment_team_exclusion import (
    PortalPreassignmentTeamExclusion,
)
from app.models.user import User
from app.repositories.derived_access import (
    active_suppression_keys,
    create_grant,
    grants_for_user,
    reactivate_grant,
    revoke_grant,
    user_ids_with_any_grant,
    verify_grant,
)
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.employment_lifecycle import FUTURE_STARTER
from app.services.provisioning import (
    PORTAL_ADMIN_ROLE,
    find_matching_preassignment,
    resolve_preassignment_client_hint,
)
from app.services.scope import (
    RELATIONSHIP_SOURCE_DERIVED,
    RELATIONSHIP_SOURCE_PORTAL,
    ClientRelationship,
    Scope,
    _bamboo_client_manager_employee_ids,
    _current_employee_ids_for_client,
    resolve_team_scoped_employee_ids,
    team_member_employee_ids_valid_for_client,
)

# A narrow reconcile older than this is considered stale and re-run on the
# next authenticated request (app/api/deps.py). Kept deliberately short so
# a source change is reflected within a day even for a user the six-hourly
# full sync somehow missed, without turning login into a write on every
# request.
DERIVED_ACCESS_STALE_AFTER = timedelta(hours=24)

_RECON_FAILED = "derived_access.reconciliation_failed"

# Delimiters a compound / multi-manager BambooHR value can carry. Any of
# these (or interior whitespace, or a missing/duplicated "@") means the
# stored value is not one usable identity - it is skipped and counted,
# never split-and-guessed here (splitting happens upstream in
# app/integrations/bamboo/client_manager_parsing.py).
_MALFORMED_EMAIL_CHARS = set(",;&| \t")


def _normalize(email: str | None) -> str:
    return (email or "").strip().lower()


def _is_malformed_email(value: str) -> bool:
    v = (value or "").strip()
    if not v:
        return True
    if any(ch in _MALFORMED_EMAIL_CHARS for ch in v):
        return True
    return v.count("@") != 1


def _audit(
    db: Session,
    *,
    actor_user_id: uuid.UUID,
    action: str,
    target_user_id: uuid.UUID,
    correlation_id: str,
    details: dict,
) -> None:
    """Non-committing audit write - composes inside the caller's transaction."""
    db.add(
        AuditEvent(
            actor_user_id=actor_user_id,
            action=action,
            correlation_id=correlation_id,
            target_type="user",
            target_id=str(target_user_id),
            details=details,
        )
    )


# --------------------------------------------------------------------------
# Desired-state queries
# --------------------------------------------------------------------------


def email_is_ambiguous(db: Session, email_normalized: str) -> bool:
    if not email_normalized:
        return False
    count = (
        db.query(func.count(User.id))
        .filter(User.email_normalized == email_normalized, User.entra_object_id.isnot(None))
        .scalar()
    )
    return (count or 0) >= 2


def _desired_bp_employee_ids(db: Session, email_normalized: str) -> set[uuid.UUID]:
    if not email_normalized:
        return set()
    rows = (
        db.query(Employee.id)
        .filter(
            func.lower(Employee.manager_email) == email_normalized,
            Employee.manager_email != "",
            (Employee.status == ACTIVE_STATUS_CANONICAL)
            | (Employee.employment_lifecycle_state == FUTURE_STARTER),
        )
        .all()
    )
    return {row[0] for row in rows}


def _bench_client_ids(db: Session) -> set[uuid.UUID]:
    rows = (
        db.query(Client.id)
        .filter(Client.classification.in_(("internal_bench", "needs_review")))
        .all()
    )
    return {row[0] for row in rows}


def _desired_cm_client_ids(db: Session, email_normalized: str) -> set[uuid.UUID]:
    if not email_normalized:
        return set()
    rows = (
        db.query(ClientManager.client_id)
        .join(
            EmployeeClientAssignmentManager,
            EmployeeClientAssignmentManager.client_manager_id == ClientManager.id,
        )
        .join(
            EmployeeClientAssignment,
            EmployeeClientAssignment.id == EmployeeClientAssignmentManager.employee_client_assignment_id,
        )
        .filter(
            ClientManager.manager_email_normalized == email_normalized,
            ClientManager.is_active == true(),
            EmployeeClientAssignmentManager.is_current == true(),
            EmployeeClientAssignment.status == "CURRENT",
        )
        .distinct()
        .all()
    )
    client_ids = {row[0] for row in rows}
    return client_ids - _bench_client_ids(db)


# --------------------------------------------------------------------------
# Narrow reconcile (one user)
# --------------------------------------------------------------------------


@dataclass
class UserReconcileResult:
    user_id: uuid.UUID
    email_normalized: str
    # ok | skipped_blank_email | skipped_ambiguous_identity | skipped_binding_mismatch
    status: str = "ok"
    created: list[str] = field(default_factory=list)
    reactivated: list[str] = field(default_factory=list)
    verified: list[str] = field(default_factory=list)
    revoked: list[str] = field(default_factory=list)
    suppressed_skipped: list[str] = field(default_factory=list)
    # True when this pass set (or left) the user's identity quarantine.
    quarantined: bool = False

    @property
    def changed(self) -> bool:
        return bool(self.created or self.reactivated or self.revoked)

    @property
    def identity_ok(self) -> bool:
        return self.status == "ok"


def _desired_specs(db: Session, user: User, email_normalized: str) -> dict[str, dict]:
    desired: dict[str, dict] = {}
    for employee_id in _desired_bp_employee_ids(db, email_normalized):
        desired[bp_source_key(user.id, employee_id)] = {
            "kind": KIND_BUSINESS_PARTNER,
            "employee_id": employee_id,
            "client_id": None,
            "manager_scope": None,
            "source": SOURCE_REPORTS_TO,
        }
    for client_id in _desired_cm_client_ids(db, email_normalized):
        desired[cm_source_key(user.id, client_id)] = {
            "kind": KIND_CLIENT_MANAGER,
            "employee_id": None,
            "client_id": client_id,
            "manager_scope": DERIVED_MANAGER_SCOPE,
            "source": SOURCE_CLIENT_DETAILS,
        }
    return desired


def reconcile_user(
    db: Session,
    user: User,
    *,
    actor_user_id: uuid.UUID | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
    suppression_keys: set[str] | None = None,
    correlation_id: str | None = None,
) -> UserReconcileResult:
    now = now or datetime.now(UTC)
    actor = actor_user_id or user.id
    correlation_id = correlation_id or str(uuid.uuid4())
    email = _normalize(user.email_normalized)
    result = UserReconcileResult(user_id=user.id, email_normalized=email)

    existing = {g.source_key: g for g in grants_for_user(db, user.id)}

    def _fail_closed(status: str, reason: str) -> UserReconcileResult:
        _revoke_all_active(db, existing, result, now=now, dry_run=dry_run)
        result.status = status
        result.quarantined = True
        if not dry_run:
            user.derived_access_quarantined_at = user.derived_access_quarantined_at or now
            _audit(
                db,
                actor_user_id=actor,
                action=_RECON_FAILED,
                target_user_id=user.id,
                correlation_id=correlation_id,
                details={"reason": reason, "email_normalized": email},
            )
            db.flush()
        return result

    # --- fail-closed identity checks: quarantine + revoke, never serve ---
    if not email:
        return _fail_closed("skipped_blank_email", "blank_email")

    if email_is_ambiguous(db, email):
        return _fail_closed("skipped_ambiguous_identity", "ambiguous_identity")

    # Entra binding mismatch: an existing grant bound to a DIFFERENT,
    # non-blank object id than the live user row now carries (oid rotation
    # / a recycled address). Never silently re-bind - fail closed.
    for grant in existing.values():
        if (
            grant.status == GRANT_ACTIVE
            and grant.entra_object_id
            and user.entra_object_id
            and grant.entra_object_id != user.entra_object_id
        ):
            return _fail_closed("skipped_binding_mismatch", "entra_binding_mismatch")

    if suppression_keys is None:
        suppression_keys = active_suppression_keys(db, now=now)

    desired = _desired_specs(db, user, email)

    for source_key, spec in desired.items():
        grant = existing.get(source_key)
        if source_key in suppression_keys:
            result.suppressed_skipped.append(source_key)
            if grant is not None and grant.status == GRANT_ACTIVE:
                if not dry_run:
                    revoke_grant(db, grant, now=now)
                    _audit(
                        db,
                        actor_user_id=actor,
                        action="derived_access.revoke",
                        target_user_id=user.id,
                        correlation_id=correlation_id,
                        details={"source_key": source_key, "reason": "suppressed", "kind": spec["kind"]},
                    )
                result.revoked.append(source_key)
            continue

        if grant is None:
            if not dry_run:
                created = create_grant(
                    db,
                    user_id=user.id,
                    entra_object_id=user.entra_object_id or "",
                    kind=spec["kind"],
                    source=spec["source"],
                    source_key=source_key,
                    now=now,
                    client_id=spec["client_id"],
                    employee_id=spec["employee_id"],
                    manager_scope=spec["manager_scope"],
                )
                _audit(
                    db,
                    actor_user_id=actor,
                    action="derived_access.create",
                    target_user_id=user.id,
                    correlation_id=correlation_id,
                    details=_grant_detail(created),
                )
            result.created.append(source_key)
        elif grant.status != GRANT_ACTIVE:
            if not dry_run:
                reactivate_grant(db, grant, entra_object_id=user.entra_object_id or "", now=now)
                _audit(
                    db,
                    actor_user_id=actor,
                    action="derived_access.reactivate",
                    target_user_id=user.id,
                    correlation_id=correlation_id,
                    details=_grant_detail(grant),
                )
            result.reactivated.append(source_key)
        else:
            if not dry_run:
                verify_grant(db, grant, entra_object_id=user.entra_object_id or "", now=now)
            result.verified.append(source_key)

    # active grants no longer supported by the source
    for source_key, grant in existing.items():
        if grant.status == GRANT_ACTIVE and source_key not in desired:
            if not dry_run:
                revoke_grant(db, grant, now=now)
                _audit(
                    db,
                    actor_user_id=actor,
                    action="derived_access.revoke",
                    target_user_id=user.id,
                    correlation_id=correlation_id,
                    details={
                        "source_key": source_key,
                        "reason": "source_relationship_gone",
                        "kind": grant.kind,
                    },
                )
            result.revoked.append(source_key)

    if not dry_run:
        # Identity validated this pass (clean, unambiguous, correctly
        # bound) - lift any quarantine so the newly-supported grants apply.
        if user.derived_access_quarantined_at is not None:
            user.derived_access_quarantined_at = None
        db.flush()
    return result


def _grant_detail(grant: DerivedAccessGrant) -> dict:
    return {
        "source_key": grant.source_key,
        "kind": grant.kind,
        "source": grant.source,
        "client_id": str(grant.client_id) if grant.client_id else None,
        "employee_id": str(grant.employee_id) if grant.employee_id else None,
        "manager_scope": grant.manager_scope,
    }


def _revoke_all_active(
    db: Session,
    existing: dict[str, DerivedAccessGrant],
    result: UserReconcileResult,
    *,
    now: datetime,
    dry_run: bool,
) -> None:
    for source_key, grant in existing.items():
        if grant.status == GRANT_ACTIVE:
            if not dry_run:
                revoke_grant(db, grant, now=now)
            result.revoked.append(source_key)


# --------------------------------------------------------------------------
# Full reconcile (every matched identity)
# --------------------------------------------------------------------------


@dataclass
class FullReconcileResult:
    users_reconciled: int = 0
    created: list[str] = field(default_factory=list)
    reactivated: list[str] = field(default_factory=list)
    verified: list[str] = field(default_factory=list)
    revoked: list[str] = field(default_factory=list)
    suppressed_respected: list[str] = field(default_factory=list)
    ambiguous_identities_skipped: list[str] = field(default_factory=list)
    binding_mismatch_identities_skipped: list[str] = field(default_factory=list)
    blank_email_identities_skipped: int = 0
    malformed_source_identities_skipped: list[str] = field(default_factory=list)
    unmatched_source_identities: list[str] = field(default_factory=list)
    quarantined_identities: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_step_result(self, *, dry_run: bool) -> dict:
        return {
            "status": "dry_run" if dry_run else "applied",
            "users_reconciled": self.users_reconciled,
            "created": len(self.created),
            "reactivated": len(self.reactivated),
            "verified": len(self.verified),
            "revoked": len(self.revoked),
            "suppressed_respected": len(set(self.suppressed_respected)),
            "ambiguous_identities_skipped": sorted(set(self.ambiguous_identities_skipped)),
            "binding_mismatch_identities_skipped": sorted(set(self.binding_mismatch_identities_skipped)),
            "blank_email_identities_skipped": self.blank_email_identities_skipped,
            "malformed_source_identities_skipped": sorted(set(self.malformed_source_identities_skipped)),
            "unmatched_source_identities": sorted(set(self.unmatched_source_identities)),
            "quarantined_identities": sorted(set(self.quarantined_identities)),
            "errors": self.errors,
        }


def _source_emails(db: Session) -> tuple[set[str], set[str]]:
    """Returns (usable_normalized_emails, malformed_raw_values)."""
    bp_rows = (
        db.query(func.lower(Employee.manager_email))
        .filter(
            Employee.manager_email != "",
            (Employee.status == ACTIVE_STATUS_CANONICAL)
            | (Employee.employment_lifecycle_state == FUTURE_STARTER),
        )
        .distinct()
        .all()
    )
    cm_rows = (
        db.query(ClientManager.manager_email_normalized)
        .filter(
            ClientManager.manager_email_normalized != "",
            ClientManager.is_active == true(),
        )
        .distinct()
        .all()
    )
    raw = {r[0] for r in bp_rows if r[0]} | {r[0] for r in cm_rows if r[0]}
    usable: set[str] = set()
    malformed: set[str] = set()
    for value in raw:
        v = (value or "").strip().lower()
        if not v:
            continue
        if _is_malformed_email(v):
            malformed.add(v)
        else:
            usable.add(v)
    return usable, malformed


def reconcile_all(
    db: Session,
    *,
    actor_user_id: uuid.UUID | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
    correlation_id: str | None = None,
) -> FullReconcileResult:
    now = now or datetime.now(UTC)
    correlation_id = correlation_id or str(uuid.uuid4())
    result = FullReconcileResult()
    suppression_keys = active_suppression_keys(db, now=now)

    source_emails, malformed_emails = _source_emails(db)
    result.malformed_source_identities_skipped.extend(malformed_emails)

    # users to touch: everyone whose (normalized) email is present in the
    # source, plus anyone who currently holds a derived grant (so a
    # relationship that has fully disappeared from the source still gets
    # its grant revoked).
    users_by_email: dict[str, list[User]] = {}
    if source_emails:
        for user in (
            db.query(User).filter(User.email_normalized.in_(source_emails)).all()
        ):
            users_by_email.setdefault(_normalize(user.email_normalized), []).append(user)

    seen_user_ids: set[uuid.UUID] = set()

    for email in sorted(source_emails):
        matched = users_by_email.get(email, [])
        if not matched:
            result.unmatched_source_identities.append(email)
            continue
        with_oid = [u for u in matched if u.entra_object_id]
        candidates = with_oid or matched
        if len(candidates) >= 2:
            result.ambiguous_identities_skipped.append(email)
            for user in candidates:
                seen_user_ids.add(user.id)
                _merge_user_result(
                    result,
                    reconcile_user(
                        db,
                        user,
                        actor_user_id=actor_user_id,
                        dry_run=dry_run,
                        now=now,
                        suppression_keys=suppression_keys,
                        correlation_id=correlation_id,
                    ),
                )
            continue
        user = candidates[0]
        seen_user_ids.add(user.id)
        try:
            r = reconcile_user(
                db,
                user,
                actor_user_id=actor_user_id,
                dry_run=dry_run,
                now=now,
                suppression_keys=suppression_keys,
                correlation_id=correlation_id,
            )
            _merge_user_result(result, r)
            if r.status == "skipped_blank_email":
                result.blank_email_identities_skipped += 1
        except Exception as exc:  # noqa: BLE001 - one bad identity must not abort the whole run
            result.errors.append(f"{email}: {exc}")

    # anyone holding a derived grant we didn't already touch (their source
    # relationship is gone entirely)
    for user_id in user_ids_with_any_grant(db) - seen_user_ids:
        user = db.query(User).filter(User.id == user_id).first()
        if user is None:
            continue
        try:
            _merge_user_result(
                result,
                reconcile_user(
                    db,
                    user,
                    actor_user_id=actor_user_id,
                    dry_run=dry_run,
                    now=now,
                    suppression_keys=suppression_keys,
                    correlation_id=correlation_id,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"user {user_id}: {exc}")

    result.users_reconciled = len(seen_user_ids)

    if not dry_run and result.verified and not (result.created or result.reactivated or result.revoked):
        # A quiet "everything still valid" pass - one summary event, never
        # one per grant. Needs a real actor (AuditEvent.actor_user_id is a
        # NOT-NULL FK); skipped entirely if no admin exists yet.
        actor = actor_user_id or _system_actor_id(db)
        if actor is not None:
            db.add(
                AuditEvent(
                    actor_user_id=actor,
                    action="derived_access.verify",
                    correlation_id=correlation_id,
                    target_type="system",
                    target_id="derived_access",
                    details={"verified_count": len(result.verified)},
                )
            )
    if not dry_run:
        db.flush()
    return result


def _system_actor_id(db: Session) -> uuid.UUID | None:
    row = db.query(User.id).filter(User.is_portal_admin == true()).order_by(User.created_at).first()
    return row[0] if row else None


def _merge_user_result(full: FullReconcileResult, r: UserReconcileResult) -> None:
    full.created += r.created
    full.reactivated += r.reactivated
    full.verified += r.verified
    full.revoked += r.revoked
    full.suppressed_respected += r.suppressed_skipped
    if r.status == "skipped_ambiguous_identity":
        full.ambiguous_identities_skipped.append(r.email_normalized)
    elif r.status == "skipped_binding_mismatch":
        full.binding_mismatch_identities_skipped.append(r.email_normalized)
    if r.quarantined:
        full.quarantined_identities.append(r.email_normalized)


# --------------------------------------------------------------------------
# Read-only orphan diagnostics
# --------------------------------------------------------------------------


def find_orphaned_derived_access(db: Session, *, sample: int = 25) -> dict:
    """
    Read-only. Surfaces derived-access rows that can never provide
    effective access (compute_scope already yields nothing for them) so an
    admin can clean them up. Never mutates anything.
    """
    active_bp = (
        db.query(DerivedAccessGrant)
        .filter(DerivedAccessGrant.status == GRANT_ACTIVE, DerivedAccessGrant.kind == KIND_BUSINESS_PARTNER)
        .all()
    )
    active_cm = (
        db.query(DerivedAccessGrant)
        .filter(DerivedAccessGrant.status == GRANT_ACTIVE, DerivedAccessGrant.kind == KIND_CLIENT_MANAGER)
        .all()
    )
    known_employee_ids = {e[0] for e in db.query(Employee.id).all()}
    known_client_ids = {c[0] for c in db.query(Client.id).all()}

    bp_employee_missing = [
        g.source_key for g in active_bp if g.employee_id is None or g.employee_id not in known_employee_ids
    ]
    cm_client_missing = [
        g.source_key for g in active_cm if g.client_id is None or g.client_id not in known_client_ids
    ]

    cm_no_current_junction: list[str] = []
    user_email = {u.id: _normalize(u.email_normalized) for u in db.query(User).all()}
    for g in active_cm:
        if g.client_id is None or g.client_id not in known_client_ids:
            continue
        email = user_email.get(g.user_id, "")
        if not email or g.client_id not in _desired_cm_client_ids(db, email):
            cm_no_current_junction.append(g.source_key)

    grant_keys = {g[0] for g in db.query(DerivedAccessGrant.source_key).all()}
    suppression_without_grant = [
        s.suppression_key
        for s in db.query(DerivedAccessSuppression).filter(DerivedAccessSuppression.is_active == true()).all()
        if s.suppression_key not in grant_keys
    ]

    def _pack(items: list[str]) -> dict:
        return {"count": len(items), "sample": sorted(set(items))[:sample]}

    return {
        "bp_grant_employee_missing": _pack(bp_employee_missing),
        "cm_grant_client_missing": _pack(cm_client_missing),
        "cm_grant_no_current_junction": _pack(cm_no_current_junction),
        "suppression_without_grant": _pack(suppression_without_grant),
    }


# --------------------------------------------------------------------------
# Prospective (pre-login) scope preview - Task 5
# --------------------------------------------------------------------------

# A prospective identity has no `users` row, so Scope.user_id (a required,
# non-nullable field) is filled with the nil UUID rather than left unset.
# Callers must never persist or audit against this value as if it were a
# real user id - it exists only so Scope's normal shape/consumers work
# unmodified against a prospective preview.
PROSPECTIVE_SCOPE_USER_ID = uuid.UUID(int=0)


@dataclass
class ProspectiveScopeResult:
    """
    Result of previewing a not-yet-logged-in identity's eventual scope
    (app/api/v1/admin.py's POST /admin/view-as, target_kind=PROSPECTIVE).

    eligible=False means no supported source relationship resolves for this
    email - the caller must refuse to start a prospective View-As session
    in that case (never returned as a fake empty-but-eligible scope, which
    would look identical to a genuine scope-less portal user).
    """

    eligible: bool
    ineligible_reason: str | None = None
    display_name: str | None = None
    scope: Scope | None = None
    is_business_partner: bool = False
    is_client_manager: bool = False


def _active_preassignment_exclusion_employee_ids(
    db: Session, portal_preassignment_id: uuid.UUID
) -> set[uuid.UUID]:
    rows = (
        db.query(PortalPreassignmentTeamExclusion.employee_id)
        .filter(
            PortalPreassignmentTeamExclusion.portal_preassignment_id == portal_preassignment_id,
            PortalPreassignmentTeamExclusion.status == PREASSIGNMENT_EXCLUSION_STATUS_ACTIVE,
        )
        .all()
    )
    return {row[0] for row in rows}


def compute_prospective_scope(
    db: Session, email_normalized: str, *, display_name_hint: str | None = None
) -> ProspectiveScopeResult:
    """
    Computes what a never-logged-in identity's Scope WOULD be on their
    first real login, straight from the authoritative source relationships
    - never from a `users` row or derived_access_grants (neither exists yet
    for a prospective identity). Reuses the exact same pure desired-state
    functions the real reconciler uses (_desired_bp_employee_ids,
    _desired_cm_client_ids, _bamboo_client_manager_employee_ids) and the
    exact same preassignment resolution the real first-login path uses
    (app/services/provisioning.py::find_matching_preassignment /
    resolve_preassignment_client_hint) - this equality is what the Task 5
    parity tests assert (prospective preview == real first login for the
    same source relationship).

    Fail-closed, same posture as the real reconciler:
    - blank/malformed email -> ineligible.
    - ambiguous email (>=2 provisioned users already share it) -> ineligible
      (deliberately conservative: a prospective preview must never guess
      which of two identities is meant).
    - a PORTAL_ADMIN-only preassignment -> ineligible
      (ineligible_reason="portal_admin_preview_unsupported"), per the
      approved review correction. This never touches the real,
      already-provisioned Portal Admin path - an email that already
      resolves to a `users` row is routed by app/api/v1/admin.py through
      the ordinary PROVISIONED session before this function is ever
      called, so a genuine admin's own View-As-ability is unaffected.
    - no source relationship resolves at all -> ineligible
      (ineligible_reason="no_effective_scope").
    """
    normalized = _normalize(email_normalized)
    if not normalized or _is_malformed_email(normalized):
        return ProspectiveScopeResult(eligible=False, ineligible_reason="blank_or_malformed_email")

    if email_is_ambiguous(db, normalized):
        return ProspectiveScopeResult(eligible=False, ineligible_reason="ambiguous_identity")

    scope = Scope(user_id=PROSPECTIVE_SCOPE_USER_ID, is_portal_admin=False)

    bp_employee_ids = _desired_bp_employee_ids(db, normalized)
    is_bp = bool(bp_employee_ids)
    if is_bp:
        scope.visible_employee_ids |= bp_employee_ids
        scope.bp_derived_employee_ids |= bp_employee_ids
        scope.derived_business_partner = True

    # Deferred per-client merge (v2.10.0 dual-coverage fix - mirrors
    # app/services/scope.py::compute_scope's own team_manager_pending
    # pattern exactly). The BambooHR-CM loop below and the TEAM_SCOPED
    # preassignment branch further down can both target the SAME client
    # for the SAME identity (the validated "Asha" scenario: simultaneously
    # BambooHR-CM-derived AND TEAM_SCOPED-preassigned for one client).
    # Each source's employee ids are deferred into this pending set rather
    # than unioned straight into scope.visible_employee_ids, so that the
    # active PortalPreassignmentTeamExclusion subtraction below runs
    # exactly once, after every source for that client has contributed -
    # never bypassed by whichever source's union lands second. Without
    # this, the BambooHR-CM loop's unconditional union would irreversibly
    # re-introduce an employee the preassignment branch's exclusion was
    # meant to hide (confirmed by the regression test added alongside this
    # fix - it fails against the pre-fix unconditional-union version).
    pending_by_client: dict[uuid.UUID, set[uuid.UUID]] = {}

    bench_client_ids = _bench_client_ids(db)
    cm_client_ids = _desired_cm_client_ids(db, normalized) - bench_client_ids
    is_cm = bool(cm_client_ids)
    for client_id in cm_client_ids:
        scope.client_relationships.append(
            ClientRelationship(
                client_id=client_id,
                assignment_type=CLIENT_MANAGER,
                manager_scope="TEAM_SCOPED",
                source=RELATIONSHIP_SOURCE_DERIVED,
            )
        )
        scope.visible_client_ids.add(client_id)
        pending_by_client.setdefault(client_id, set()).update(
            _bamboo_client_manager_employee_ids(db, email_normalized=normalized, client_id=client_id)
        )

    # Set only when a TEAM_SCOPED preassignment branch below actually
    # contributes to pending_by_client, so the final exclusion-subtraction
    # pass knows which single client (and which single preassignment's
    # exclusion rows) applies - a prospective identity has at most one
    # matched preassignment, so there is never more than one such client.
    team_scoped_preassignment_client_id: uuid.UUID | None = None
    team_scoped_preassignment_id: uuid.UUID | None = None

    preassignment_admin_only = False
    preassignment = find_matching_preassignment(db, normalized)
    if preassignment is not None:
        if preassignment.intended_role == PORTAL_ADMIN_ROLE:
            # Never resolved into is_portal_admin=True here - explicitly
            # out of scope for prospective preview (approved correction). A
            # BP/CM relationship found above (if any) is still returned;
            # only the PORTAL_ADMIN grant itself is withheld.
            preassignment_admin_only = True
        else:
            client = resolve_preassignment_client_hint(db, preassignment)
            if client is not None and client.id not in bench_client_ids:
                if preassignment.intended_role == CLIENT_MANAGER:
                    # Same legacy-null-scope compatibility rule as the real
                    # conversion path (provisioning.py::_resolve_manager_scope):
                    # a NULL manager_scope is interpreted as CLIENT_WIDE.
                    effective_manager_scope = preassignment.manager_scope or CLIENT_WIDE
                else:
                    effective_manager_scope = None

                if effective_manager_scope == MANAGER_SCOPE_TEAM_SCOPED:
                    # TEAM_SCOPED parity fix (v2.9.0): never fall back to
                    # the whole client. Effective prospective employees =
                    # active, still-valid portal-selected team members
                    # UNION legitimate BambooHR-derived employees for this
                    # manager+client, deduplicated, via the exact same
                    # shared resolver compute_scope's real post-
                    # provisioning path uses
                    # (app/services/scope.py::resolve_team_scoped_employee_ids).
                    # No UserClientAssignment exists yet for a genuinely
                    # never-provisioned identity, so there is no
                    # TeamMemberExclusion row to subtract either -
                    # user_client_assignment_id=None is correct by
                    # construction, not an omission.
                    selected_rows = (
                        db.query(PortalPreassignmentEmployeeAssignment)
                        .filter(
                            PortalPreassignmentEmployeeAssignment.portal_preassignment_id
                            == preassignment.id,
                            PortalPreassignmentEmployeeAssignment.status
                            == TEAM_MEMBER_STATUS_ACTIVE,
                        )
                        .all()
                    )
                    # Mirrors provisioning.py's
                    # _team_scope_conversion_blocked_reason exactly: zero
                    # ACTIVE selections, or any selection that is no
                    # longer a valid current employee of this client,
                    # blocks the relationship outright at real conversion
                    # time - the UserClientAssignment is never created.
                    # The preview must therefore withhold this
                    # relationship entirely too (never partially, never
                    # falling back to BambooHR alone, never to the whole
                    # client) rather than silently showing a different
                    # access shape than conversion would actually produce.
                    selected_employee_ids = {row.employee_id for row in selected_rows}
                    valid_selected_ids = team_member_employee_ids_valid_for_client(
                        db, selected_employee_ids, client.id
                    )
                    conversion_would_be_blocked = (
                        not selected_rows or selected_employee_ids != valid_selected_ids
                    )
                    if not conversion_would_be_blocked:
                        employee_ids = resolve_team_scoped_employee_ids(
                            db,
                            client_id=client.id,
                            email_normalized=normalized,
                            portal_selected_employee_ids=valid_selected_ids,
                            user_client_assignment_id=None,
                        )
                        scope.client_relationships.append(
                            ClientRelationship(
                                client_id=client.id,
                                assignment_type=CLIENT_MANAGER,
                                manager_scope=MANAGER_SCOPE_TEAM_SCOPED,
                                source=RELATIONSHIP_SOURCE_PORTAL,
                            )
                        )
                        scope.visible_client_ids.add(client.id)
                        # Deferred (dual-coverage fix, see above) - never
                        # unioned straight into scope.visible_employee_ids.
                        pending_by_client.setdefault(client.id, set()).update(employee_ids)
                        team_scoped_preassignment_client_id = client.id
                        team_scoped_preassignment_id = preassignment.id
                else:
                    # CLIENT_WIDE (explicit, or legacy-null-scope
                    # compatibility), and CLIENT_USER (manager_scope is
                    # always None - unchanged from pre-fix behaviour).
                    scope.client_relationships.append(
                        ClientRelationship(
                            client_id=client.id,
                            assignment_type=preassignment.intended_role,
                            manager_scope=effective_manager_scope,
                            source=RELATIONSHIP_SOURCE_PORTAL,
                        )
                    )
                    scope.visible_client_ids.add(client.id)
                    scope.visible_employee_ids |= _current_employee_ids_for_client(db, client.id)

    # Single, final exclusion pass for every client with a pending set, now
    # that every source for that client (the BambooHR-CM loop above AND
    # any matching TEAM_SCOPED preassignment branch) has had its chance to
    # contribute. Mirrors compute_scope()'s own final pass exactly. Active
    # exclusions only ever apply to the one client the matched
    # preassignment itself concerns - there is no exclusion table entry
    # (and nothing to subtract) for a BambooHR-CM client that isn't also
    # the preassignment's client.
    active_exclusion_employee_ids: set[uuid.UUID] = set()
    if team_scoped_preassignment_id is not None:
        active_exclusion_employee_ids = _active_preassignment_exclusion_employee_ids(
            db, team_scoped_preassignment_id
        )
    for client_id, employee_ids in pending_by_client.items():
        if client_id == team_scoped_preassignment_client_id:
            employee_ids = employee_ids - active_exclusion_employee_ids
        scope.visible_employee_ids |= employee_ids

    # v2.28.0 (CP-02): a prospective (not-yet-signed-in) identity is an
    # ordinary portal user - baseline permissions only - so the Back of
    # House exclusion applies exactly as it will after their first login.
    from app.models.rbac import BASELINE_PERMISSIONS
    from app.services.employee_eligibility import hidden_employee_ids_for

    scope.excluded_employee_ids = hidden_employee_ids_for(db, BASELINE_PERMISSIONS)
    scope.visible_employee_ids -= scope.excluded_employee_ids
    scope.bp_derived_employee_ids -= scope.excluded_employee_ids

    has_effective_scope = bool(
        scope.visible_employee_ids or scope.visible_client_ids or scope.client_relationships
    )
    if not has_effective_scope:
        if preassignment_admin_only:
            return ProspectiveScopeResult(
                eligible=False,
                ineligible_reason="portal_admin_preview_unsupported",
                display_name=display_name_hint,
            )
        return ProspectiveScopeResult(
            eligible=False, ineligible_reason="no_effective_scope", display_name=display_name_hint
        )

    return ProspectiveScopeResult(
        eligible=True,
        display_name=display_name_hint,
        scope=scope,
        is_business_partner=is_bp,
        is_client_manager=is_cm,
    )
