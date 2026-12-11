import base64
import binascii
import uuid
from datetime import UTC, date, datetime, timedelta
from time import monotonic as _time_monotonic

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import and_, false, func, or_, text, true
from sqlalchemy.orm import Session

from app.api.deps import (
    get_active_view_as_session,
    get_permissions,
    require_any_permission,
    require_no_active_view_as,
    require_permission,
)
from app.api.pagination import (
    MAX_PAGE_SIZE,
    clamp_keyset_limit,
    decode_cursor,
    encode_cursor,
    keyset_predicate,
    resolve_offset_page,
    set_next_cursor_header,
    set_offset_headers,
)
from app.core.config import AZURE_HOSTED_ENVIRONMENTS, Settings, get_settings
from app.core.db import get_db
from app.core.protected_admin import is_protected_identity
from app.core.request_cache import invalidate as _invalidate_request_cache
from app.integrations.bamboo.client import BambooHRClient, BambooHRError, sanitize_bamboo_error
from app.integrations.bamboo.source import build_sync_input
from app.models.announcement import DISPLAY_AREA_HERO, DISPLAY_AREA_NEWS, PortalAnnouncement
from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_USER,
    CLIENT_WIDE,
    DIJI_CS,
    STATUS_ACTIVE,
    STATUS_REVOKED,
    ManagerEmployeeAssignment,
    UserClientAssignment,
)
from app.models.audit import AuditEvent
from app.models.audit_hold import HOLD_SCOPE_KINDS, AuditHold
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.derived_access import (
    GRANT_ACTIVE,
    KIND_BUSINESS_PARTNER,
    KIND_CLIENT_MANAGER,
    DerivedAccessGrant,
    DerivedAccessSuppression,
)
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.preassignment import (
    MANAGER_SCOPE_CLIENT_WIDE,
    MANAGER_SCOPE_TEAM_SCOPED,
    STATUS_APPROVED,
    STATUS_PENDING,
    STATUS_REJECTED,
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
from app.models.rbac import (
    BASELINE_PERMISSIONS,
    FIXED_GRANTABLE_ROLES,
    GRANTABLE_DIRECT_PERMISSIONS,
    LEGACY_NON_GRANTABLE_REPLACEMENTS,
    MANAGEMENT_PERMISSIONS,
    NON_GRANTABLE_PERMISSIONS,
    PERM_SYNC_RUN,
    PERMISSION_CATALOGUE,
    ROLE_CATALOGUE,
    ROLE_ORG_WIDE_VIEWER,
    ROLE_PERMISSIONS,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    Role,
    UserPermissionGrant,
    UserRole,
)
from app.models.sync import SOURCE_MANUAL, SOURCE_SCHEDULED, SyncRun
from app.models.team_member_override import EXCLUSION_STATUS_ACTIVE, TeamMemberExclusion
from app.models.user import User
from app.models.view_as import TARGET_KIND_PROSPECTIVE, TARGET_KIND_PROVISIONED, ViewAsSession
from app.repositories.announcements_admin import (
    create_announcement,
    delete_announcement,
    get_announcement,
    list_all_announcements,
    update_announcement,
)
from app.repositories.assignments import grant_client_assignment, revoke_client_assignment
from app.repositories.employees import visible_client_relationships_for_employees
from app.repositories.manager_employee_assignments import (
    SameClientValidationError,
    add_team_member,
    revoke_team_member,
)
from app.repositories.preassignment_team_exclusions import (
    InactiveEmployeeError as PreassignmentExclusionInactiveEmployeeError,
)
from app.repositories.preassignment_team_exclusions import (
    NotProspectiveBambooDerivedError,
    PreassignmentClientUnresolvedError,
    hide_preassignment_team_member,
    list_preassignment_effective_team,
    restore_preassignment_team_member,
)
from app.repositories.preassignment_team_exclusions import (
    PreassignmentNotEditableError as PreassignmentExclusionNotEditableError,
)
from app.repositories.preassignments import (
    PreassignmentAlreadyConvertedError,
    PreassignmentNotEditableError,
    PreassignmentValidationError,
    create_preassignment,
    list_preassignments,
    list_team_members,
    update_pending_team,
    update_preassignment_status,
)
from app.repositories.rbac import (
    active_permission_keys_for_user,
    active_permission_keys_for_users,
    active_role_keys_for_user,
    active_role_keys_for_users,
    count_other_active_full_admins,
    direct_permission_grants_for_user,
    grant_permission,
    grant_role,
    revoke_permission,
    revoke_role,
)
from app.repositories.team_member_exclusions import (
    CrossClientValidationError as TeamOverrideCrossClientValidationError,
)
from app.repositories.team_member_exclusions import (
    InactiveClientError as TeamOverrideInactiveClientError,
)
from app.repositories.team_member_exclusions import (
    InactiveEmployeeError as TeamOverrideInactiveEmployeeError,
)
from app.repositories.team_member_exclusions import (
    NotTeamScopedError,
    PortalOnlyMemberError,
    hide_team_member,
    list_effective_team,
    restore_team_member,
)
from app.schemas.admin import (
    AddTeamMemberRequest,
    AdminClientOut,
    AdminEmployeeOut,
    AdminUserDetailOut,
    AdminUserOut,
    AdminUserRelationshipOut,
    AnnouncementAdminOut,
    AuditEventOut,
    AuditHoldOut,
    AuditRetentionConfigOut,
    AuditTimelineEntryOut,
    AuditTimelineOut,
    ClientLookupOut,
    CreateAnnouncementRequest,
    CreateAuditHoldRequest,
    CreatePreassignmentRequest,
    CreateSuppressionRequest,
    DerivedAccessActionResultOut,
    DerivedAccessActivateRequest,
    DerivedAccessGrantOut,
    DerivedAccessStatusOut,
    DerivedAccessSuppressionOut,
    DirectGrantOut,
    EffectiveAccessOut,
    EffectiveTeamMemberOut,
    GrantPermissionRequest,
    GrantUserClientAssignmentRequest,
    HideTeamMemberRequest,
    ManagerEmployeeAssignmentOut,
    OverviewAccessOut,
    OverviewAlertOut,
    OverviewAuditEntryOut,
    OverviewContentOut,
    OverviewDerivedAccessOut,
    OverviewImpersonationOut,
    OverviewInvitationsOut,
    OverviewRelationshipsByRole,
    OverviewStatusOut,
    OverviewSummaryOut,
    OverviewSyncOut,
    PatchPreassignmentRequest,
    PatchPreassignmentTeamRequest,
    PatchSuppressionRequest,
    PatchUserActiveRequest,
    PatchUserClientAssignmentRequest,
    PatchUserPortalAdminRequest,
    PermissionCatalogueEntryOut,
    PermissionCatalogueOut,
    PreassignmentOut,
    PreassignmentTeamExclusionOut,
    PreassignmentTeamMemberOut,
    ReconcileUserResultOut,
    RelationshipOut,
    RestoreTeamMemberRequest,
    RetentionJobRunRequest,
    SetAutoMaintenanceRequest,
    SyncRunOut,
    SyncStatusOut,
    TeamMemberExclusionOut,
    UpdateAnnouncementRequest,
    UpdateAuditRetentionConfigRequest,
    UserLookupOut,
)
from app.services import derived_access_workflow
from app.services.audit import record_audit_event
from app.services.audit_categories import ALL_AUDIT_CATEGORIES, audit_action_category
from app.services.audit_classification import OPERATIONAL_AUDIT_ACTIONS
from app.services.audit_retention import (
    get_or_create_retention_config,
    plan_retention_sweep,
    run_retention_job,
)
from app.services.content_storage import ContentStorageError, delete_stored_media, save_raw, save_upload
from app.services.derived_access import (
    compute_prospective_scope,
    email_is_ambiguous,
    find_orphaned_derived_access,
    reconcile_all,
    reconcile_user,
)
from app.services.derived_access_config import (
    get_display_state,
    get_or_create_config,
    resolve_effective_config,
)
from app.services.display_name import resolve_display_name
from app.services.document_sniff import PDF_CONTENT_TYPE, sniff_pdf
from app.services.employee_eligibility import hidden_employee_ids_for
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.employment_lifecycle import FUTURE_STARTER
from app.services.html_sanitize import rich_text_to_plain
from app.services.impersonation import can_impersonate
from app.services.permissions import compute_permissions
from app.services.provisioning import (
    PORTAL_ADMIN_ROLE,
    normalize_email,
    resolve_preassignment_client_hint,
)
from app.services.scope import (
    Scope,
    compute_scope,
    internal_bench_client_ids,
    team_member_employee_ids_valid_for_client,
)
from app.services.sync.db_retry import call_with_db_resume_retry
from app.services.sync.error_summary import redact_sync_error, summarize_sync_error
from app.services.sync.lock import release_sync_lock, try_acquire_sync_lock
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, run_full_sync
from app.services.sync.schedule_status import compute_sync_status
from app.services.view_as_lifecycle import (
    close_expired_view_as_sessions,
    insert_view_as_session_if_none_active,
    reconcile_concurrent_view_as_sessions,
)
from app.services.view_as_security import generate_session_key, hash_session_key

router = APIRouter(prefix="/admin", tags=["admin"])


VIEW_AS_SESSION_TTL_MINUTES = 30


class StartViewAsRequest(BaseModel):
    # Exactly one of these two must be set (enforced in start_view_as, not
    # by pydantic validation, so a single clear HTTPException can name
    # both possible violations - "neither" and "both").
    target_user_id: uuid.UUID | None = None
    # A never-logged-in identity to preview (Task 5 - prospective
    # preview). If this email already resolves to a real `users` row, the
    # session is started as an ordinary PROVISIONED session against that
    # row (never a parallel prospective path for someone who already has a
    # real identity) - this is also how a real Portal Admin remains
    # previewable exactly as today.
    target_email: str | None = None
    reason: str
    # Controlled override (mgmt-ux-viewas, 2026-10). When the admin already
    # has an active session, start_view_as normally 409s (see
    # ActiveViewAsSessionOut below). Setting this true on a *retry* of that
    # same request ends the admin's existing session (ended_reason=
    # "superseded") and starts the new one in its place, in one server-side
    # call - never a frontend-only "pretend to exit, then start" sequence.
    # PRECISE, not "atomic": these are two sequential commits within this
    # one request (end-old, then start-new), not a single DB transaction -
    # see the comment at the override's implementation below for the exact
    # consistency guarantee this does provide. Still scoped to the same
    # actor_user_id-filtered query every other view-as operation uses, so
    # this can never end a different administrator's session.
    override_active_session: bool = False


class ActiveViewAsSessionOut(BaseModel):
    """
    Safe, minimal metadata about an admin's own currently-active View-As
    session - returned both by GET /view-as/active and inside the 409
    conflict body below. Never includes the session key/hash or anything
    not already listed in the spec (display name, email, start/expiry).
    Sessions are strictly actor-scoped (every query filters on
    actor_user_id == the calling admin's id - see start_view_as/end_view_as
    below), so this is always the CALLING admin's own session; there is no
    scenario in this codebase where it could belong to a different
    administrator.
    """

    session_id: uuid.UUID
    target_display_name: str
    target_email: str
    is_prospective: bool
    started_at: datetime
    expires_at: datetime
    belongs_to_current_admin: bool = True


class ViewAsSessionOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    # Null only for a PROSPECTIVE session (target_kind below) - there is no
    # `users` row for a never-logged-in identity yet.
    target_user_id: uuid.UUID | None
    target_kind: str
    target_email: str
    target_display_name: str
    # True for a Task 5 PROSPECTIVE preview - the frontend banner must
    # render a visually distinct "Preview - not yet signed in" state,
    # never identical to a real View-As session.
    is_prospective: bool
    reason: str
    started_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    # The raw opaque key - returned exactly once, here, on start. Never
    # persisted (only its hash is), never included in any other response,
    # never logged/audited. The frontend must store this itself
    # (sessionStorage, tab-scoped) and send it back as X-View-As-Session.
    session_key: str | None = None


def _view_as_out(
    session: ViewAsSession, target: User | None, *, session_key: str | None = None
) -> ViewAsSessionOut:
    is_prospective = session.target_kind == TARGET_KIND_PROSPECTIVE
    if is_prospective:
        target_email = session.prospective_email_normalized or ""
        target_display_name = session.prospective_display_name or target_email
    else:
        target_email = target.email if target is not None else ""
        target_display_name = target.display_name if target is not None else ""
    return ViewAsSessionOut(
        id=session.id,
        actor_user_id=session.actor_user_id,
        target_user_id=session.target_user_id,
        target_kind=session.target_kind,
        target_email=target_email,
        target_display_name=target_display_name,
        is_prospective=is_prospective,
        reason=session.reason,
        started_at=session.started_at,
        expires_at=session.expires_at,
        ended_at=session.ended_at,
        session_key=session_key,
    )


def _active_session_out(db: Session, session: ViewAsSession) -> ActiveViewAsSessionOut:
    """Builds the safe metadata block shared by the 409 conflict body and GET /view-as/active."""
    if session.target_kind == TARGET_KIND_PROSPECTIVE:
        target_email = session.prospective_email_normalized or ""
        target_display_name = session.prospective_display_name or target_email
    else:
        target = db.query(User).filter(User.id == session.target_user_id).first()
        target_email = target.email if target is not None else ""
        target_display_name = target.display_name if target is not None else ""
    return ActiveViewAsSessionOut(
        session_id=session.id,
        target_display_name=target_display_name,
        target_email=target_email,
        is_prospective=session.target_kind == TARGET_KIND_PROSPECTIVE,
        started_at=session.started_at,
        expires_at=session.expires_at,
        belongs_to_current_admin=True,
    )


def _assert_provisioned_target_eligible(db: Session, target: User) -> None:
    """
    Fail-closed target-eligibility checks shared by both ways of reaching a
    PROVISIONED session: target_user_id given directly, or target_email
    resolving to an existing `users` row. Eligibility is based on the
    target's EFFECTIVE portal scope (compute_scope - same function every
    authenticated request uses), never solely on whether a direct
    user_client_assignments row exists: a derived-only Business Partner or
    Client Manager (app/services/derived_access.py) has a full, real
    effective scope with zero rows in that table, and must remain
    eligible. A target with a malformed identity (blank normalized email),
    inactive, or currently identity-quarantined is rejected outright; a
    Portal Admin target is always eligible (their "scope" is unbounded
    access represented by is_portal_admin, not a populated set - see
    compute_scope's own early return); everyone else is rejected only if
    compute_scope finds genuinely nothing (no direct relationship, no
    derived grant) to view.
    """
    if not target.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Target user is not active")
    if not target.email_normalized:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Target user has a malformed identity")
    if target.derived_access_quarantined_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Target user's derived access is currently quarantined"
        )
    if not target.is_portal_admin:
        target_scope = compute_scope(db, target)
        has_effective_scope = bool(
            target_scope.client_relationships
            or target_scope.visible_employee_ids
            or target_scope.visible_client_ids
        )
        if not has_effective_scope:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Target user has no effective portal scope"
            )


_PROSPECTIVE_INELIGIBLE_MESSAGES = {
    "blank_or_malformed_email": "Enter a valid email address",
    "ambiguous_identity": "This email matches more than one existing identity",
    "portal_admin_preview_unsupported": "Portal Admin preview is not supported before first login",
    "no_effective_scope": (
        "This identity has no eligible Business Partner, Client Manager, or pre-assigned access to preview"
    ),
}


@router.post("/view-as", response_model=ViewAsSessionOut, status_code=status.HTTP_201_CREATED)
def start_view_as(
    payload: StartViewAsRequest,
    admin: User = Depends(require_permission("impersonation.use")),
    db: Session = Depends(get_db),
) -> ViewAsSessionOut:
    """
    Starts a real, server-enforced View-As session (UAT Round 3 §6). The
    authenticated actor always remains the Portal Admin — this never
    mutates the caller's own identity, only records a server-side session
    that app/api/deps.py's get_effective_user()/get_scope() consult to
    compute an *effective* scope on top of the admin's own, for requests
    that present the returned session_key.

    Task 5 (prospective preview): target_email lets an Admin preview a
    legitimate Business Partner/Client Manager/pre-assigned identity's
    eventual scope before they have ever signed in - target_user_id and
    target_email are mutually exclusive. An email that already resolves to
    a `users` row is never treated as prospective (see
    _assert_provisioned_target_eligible) - it always starts an ordinary
    PROVISIONED session, exactly as target_user_id would.
    """
    if not payload.reason.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="A reason is required to start view-as"
        )
    if bool(payload.target_user_id) == bool(payload.target_email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide exactly one of target_user_id or target_email",
        )

    target: User | None = None
    prospective_email_normalized: str | None = None
    prospective_display_name: str | None = None

    operator_scope = compute_scope(db, admin)
    bench_ids = internal_bench_client_ids(db)
    target_scope: Scope | None = None
    target_holds_function_role = False

    if payload.target_user_id is not None:
        target = db.query(User).filter(User.id == payload.target_user_id).first()
        if not target:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found")
        if target.id == admin.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot view-as yourself")
        _assert_provisioned_target_eligible(db, target)
        target_scope = compute_scope(db, target)
        target_holds_function_role = bool(active_role_keys_for_user(db, target.id))
    else:
        normalized = normalize_email(payload.target_email or "")
        existing_user = (
            db.query(User).filter(User.email_normalized == normalized).first() if normalized else None
        )
        if existing_user is not None:
            target = existing_user
            if target.id == admin.id:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot view-as yourself")
            _assert_provisioned_target_eligible(db, target)
            target_scope = compute_scope(db, target)
            target_holds_function_role = bool(active_role_keys_for_user(db, target.id))
        else:
            result = compute_prospective_scope(db, normalized)
            if not result.eligible:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=_PROSPECTIVE_INELIGIBLE_MESSAGES.get(
                        result.ineligible_reason or "", "Target is not eligible for preview"
                    ),
                )
            prospective_email_normalized = normalized
            prospective_display_name = result.display_name
            target_scope = result.scope

    # Impersonation containment (architecture plan §9): re-checked here,
    # server-side, regardless of what list_view_as_candidates already
    # filtered - the candidate list is never trusted on its own. A scoped
    # operator (not unrestricted, not all_clients_read) can only target an
    # identity whose complete effective visibility is contained in their
    # own; a content-only operator with empty visible sets can therefore
    # never target any real workforce identity, even if impersonation.use
    # was mis-assigned to them.
    if target_scope is not None and not can_impersonate(
        operator_scope=operator_scope,
        target_scope=target_scope,
        target_holds_function_role=target_holds_function_role,
        bench_client_ids=bench_ids,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This identity's access is outside what you are authorized to view-as.",
        )

    # One active session per admin at a time - prevents chained/stacked
    # impersonation and keeps the audit trail unambiguous. An expired row
    # the admin never explicitly exited (closed tab, cleared storage,
    # different device) must not count as "active" here - close it first,
    # exactly like the per-request lazy-expire already does, so it can
    # never wrongly block a genuinely new session.
    close_expired_view_as_sessions(db, actor_user_id=admin.id)
    # Force a fresh read before this safety-critical check (mgmt-ux-viewas
    # concurrency fix, found by a real multi-threaded test - see
    # tests/authorization/test_view_as.py::
    # test_concurrent_start_view_as_calls_never_both_leave_a_usable_active_session,
    # which reproduced this intermittently, ~1 run in 10, before this fix).
    # By this point `db` has already run several SELECTs earlier in this
    # same request (compute_scope/eligibility checks above) without any
    # intervening commit if close_expired_view_as_sessions above found
    # nothing to close - so this session can still be holding the read
    # transaction/snapshot it opened at the VERY FIRST of those SELECTs.
    # Under SQLite's (and some other engines') default isolation, that
    # snapshot does not see a write another connection committed after it
    # was established - so the "existing active session?" query below
    # could wrongly read "none" even though a concurrent request's INSERT
    # has, in real wall-clock time, already landed. `commit()` with
    # nothing pending still ends the current transaction, so the next
    # statement starts a new one and genuinely re-reads the latest
    # committed state - cheap, and the only way to make this check and
    # the later reconcile step trustworthy under real concurrency.
    db.commit()
    existing = (
        db.query(ViewAsSession)
        .filter(ViewAsSession.actor_user_id == admin.id, ViewAsSession.ended_at.is_(None))
        .first()
    )
    existing_target_id = ""
    if existing is not None:
        existing_target_id = (
            str(existing.target_user_id)
            if existing.target_user_id is not None
            else (existing.prospective_email_normalized or "")
        )
        if not payload.override_active_session:
            record_audit_event(
                db,
                actor_user_id=admin.id,
                action="view_as.blocked",
                correlation_id=str(existing.id),
                target_type="user" if existing.target_user_id is not None else "prospective_identity",
                target_id=existing_target_id,
            )
            # Sessions are strictly actor-scoped (the query above is always
            # filtered on actor_user_id == admin.id), so this can only ever
            # be the calling admin's own session - the message says that
            # explicitly rather than implying some other administrator is
            # blocking them.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error_code": "view_as_session_active",
                    "message": (
                        "You already have an active View-As session. Continue it, exit it, "
                        "or end it and start the new one."
                    ),
                    "active_session": _active_session_out(db, existing).model_dump(mode="json"),
                },
            )

        # Controlled override: end the admin's own existing session (never
        # another admin's - same actor_user_id-scoped query as every other
        # view-as operation) and fall through to start the new one below.
        # require_permission("impersonation.use") above already revalidated
        # the admin's impersonation permission for *this* request -
        # overriding re-uses that same check, it is never skipped.
        #
        # PRECISE CONSISTENCY GUARANTEE (not "atomic" - two sequential
        # commits, not one transaction): this closes the old session in its
        # own commit, then creates the new one in a separate commit below.
        # There is a brief window, within this single request, where
        # NEITHER session is active/usable - never a window where both are.
        # The conditional UPDATE (WHERE ... AND ended_at IS NULL) + rowcount
        # check is a compare-and-swap: if a concurrent duplicate override
        # request for this same admin's same existing session already
        # closed it first, `affected` is 0 here and this call skips both
        # the redundant write and the redundant audit event - without this
        # guard, two such concurrent requests could each believe they were
        # the one that ended it and each emit their own view_as.superseded
        # event for the identical closure.
        affected = (
            db.query(ViewAsSession)
            .filter(ViewAsSession.id == existing.id, ViewAsSession.ended_at.is_(None))
            .update({"ended_at": datetime.now(UTC), "ended_reason": "superseded"}, synchronize_session=False)
        )
        db.commit()
        if affected:
            record_audit_event(
                db,
                actor_user_id=admin.id,
                action="view_as.superseded",
                correlation_id=str(existing.id),
                target_type="user" if existing.target_user_id is not None else "prospective_identity",
                target_id=existing_target_id,
                details={"end_reason": "superseded", "reason": payload.reason.strip()},
            )

    now = datetime.now(UTC)
    raw_key = generate_session_key()
    is_prospective = target is None
    session = ViewAsSession(
        actor_user_id=admin.id,
        target_user_id=target.id if target is not None else None,
        target_kind=TARGET_KIND_PROSPECTIVE if is_prospective else TARGET_KIND_PROVISIONED,
        prospective_email_normalized=prospective_email_normalized,
        prospective_display_name=prospective_display_name,
        reason=payload.reason.strip(),
        started_at=now,
        expires_at=now + timedelta(minutes=VIEW_AS_SESSION_TTL_MINUTES),
        session_key_hash=hash_session_key(raw_key),
    )
    # Atomic "insert only if still no active session for this actor" - a
    # single INSERT...WHERE NOT EXISTS statement, not a separate SELECT-
    # then-INSERT (see insert_view_as_session_if_none_active's docstring
    # for why the plain `existing = db.query(...).first()` check far above
    # is not sufficient on its own: it can genuinely pass for two
    # concurrent callers before either INSERT lands). If this returns
    # False, someone else's session now holds the one active slot for
    # this actor - never silently proceed as if this one succeeded.
    if not insert_view_as_session_if_none_active(db, session):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "view_as_session_conflict",
                "message": "Another View-As session for your account was just started. Please try again.",
            },
        )

    # The raw key itself is never included in the audit payload - only
    # the session id (which is not sufficient to authenticate a request).
    start_details: dict[str, object] = {
        "reason": session.reason,
        "expires_at": session.expires_at.isoformat(),
        "prospective": is_prospective,
    }
    if existing is not None and payload.override_active_session:
        start_details["superseded_session_id"] = str(existing.id)
        start_details["previous_target"] = existing_target_id
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="view_as.start",
        correlation_id=str(session.id),
        target_type="user" if target is not None else "prospective_identity",
        target_id=str(target.id) if target is not None else (prospective_email_normalized or ""),
        details=start_details,
    )

    # Secondary, defensive safety net - the primary defense against two
    # ordinary concurrent starts both succeeding is the atomic INSERT...
    # WHERE NOT EXISTS above (insert_view_as_session_if_none_active),
    # which already made that specific scenario impossible. This covers
    # the one gap that atomic insert cannot, by itself, close: the
    # override path above ends the old session and inserts the new one in
    # two SEPARATE commits, so there is a brief window, within this one
    # request, where this actor genuinely has zero active sessions - a
    # third, concurrent, non-override request for the SAME actor could
    # land in exactly that window and also succeed via the same atomic
    # insert. Reconcile now; if this request's own session is not the
    # winner, do not hand back a session_key for what is actually already
    # a dead session - ask the caller to retry instead.
    winner = reconcile_concurrent_view_as_sessions(db, actor_user_id=admin.id)
    if winner is not None and winner.id != session.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error_code": "view_as_session_conflict",
                "message": "Another View-As session for your account was just started. Please try again.",
            },
        )

    return _view_as_out(session, target, session_key=raw_key)


@router.delete("/view-as/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def end_view_as(
    session_id: uuid.UUID,
    admin: User = Depends(require_permission("impersonation.use")),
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
        session.ended_reason = "admin"
        db.commit()

        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="view_as.end",
            correlation_id=str(session.id),
            target_type="user" if session.target_kind == TARGET_KIND_PROVISIONED else "prospective_identity",
            target_id=(
                str(session.target_user_id)
                if session.target_user_id is not None
                else (session.prospective_email_normalized or "")
            ),
        )


@router.get("/view-as/active", response_model=ViewAsSessionOut | None)
def get_active_view_as(
    admin: User = Depends(require_permission("impersonation.use")),
    db: Session = Depends(get_db),
) -> ViewAsSessionOut | None:
    """
    Lets the frontend recover an active session after a hard refresh: it
    still has the raw key in sessionStorage, but needs the display
    metadata (target name/expiry) for the banner without re-sending the
    key over a GET. Never returns the key itself.
    """
    session = (
        db.query(ViewAsSession)
        .filter(ViewAsSession.actor_user_id == admin.id, ViewAsSession.ended_at.is_(None))
        .first()
    )
    if session is None:
        return None
    now = datetime.now(UTC)
    expires_at = session.expires_at if session.expires_at.tzinfo else session.expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        return None
    if session.target_kind == TARGET_KIND_PROSPECTIVE:
        return _view_as_out(session, None)
    target = db.query(User).filter(User.id == session.target_user_id).first()
    if target is None:
        return None
    return _view_as_out(session, target)


class ViewAsCandidateOut(BaseModel):
    """One row in the Task 5 pre-login View-As picker (AdminView.tsx)."""

    email_normalized: str
    display_name: str | None
    # Set only when this email already resolves to a real `users` row - a
    # candidate with this set starts an ordinary PROVISIONED session, one
    # without it starts a PROSPECTIVE preview.
    target_user_id: uuid.UUID | None
    has_logged_in: bool
    roles: list[str]
    eligible: bool
    ineligible_reason: str | None
    represented_employee_count: int
    represented_client_count: int


@router.get("/view-as/candidates", response_model=list[ViewAsCandidateOut])
def list_view_as_candidates(
    q: str = Query(default="", max_length=320),
    admin: User = Depends(require_permission("impersonation.use")),
    db: Session = Depends(get_db),
) -> list[ViewAsCandidateOut]:
    """
    Normalized-email union of: already-provisioned `users` rows, BP-eligible
    `employees.manager_email` values, active `client_managers` emails, and
    PENDING/APPROVED `portal_preassignments` for the supported non-admin
    roles (CLIENT_USER/CLIENT_MANAGER/DIJI_CS) - a PORTAL_ADMIN-intended
    preassignment is excluded from this list entirely (per the approved
    review correction: prospective Portal Admin preview is not supported),
    which keeps the picker free of admin-preview noise rather than merely
    marking those rows ineligible. Eligibility/counts reuse the exact same
    functions the real PROVISIONED/PROSPECTIVE start_view_as path uses, so
    what the picker shows always matches what starting a session on that
    row would actually do.
    """
    roles_by_email: dict[str, set[str]] = {}

    def _add_role(email: str | None, role: str) -> None:
        normalized = normalize_email(email or "")
        if normalized:
            roles_by_email.setdefault(normalized, set()).add(role)

    for (email,) in (
        db.query(Employee.manager_email)
        .filter(
            Employee.manager_email.isnot(None),
            Employee.manager_email != "",
            (Employee.status == ACTIVE_STATUS_CANONICAL)
            | (Employee.employment_lifecycle_state == FUTURE_STARTER),
        )
        .distinct()
        .all()
    ):
        _add_role(email, "BUSINESS_PARTNER")

    for (email,) in (
        db.query(ClientManager.manager_email_normalized)
        .filter(ClientManager.is_active == true(), ClientManager.manager_email_normalized != "")
        .distinct()
        .all()
    ):
        _add_role(email, "CLIENT_MANAGER")

    for email, role in (
        db.query(PortalPreassignment.email_normalized, PortalPreassignment.intended_role)
        .filter(
            PortalPreassignment.status.in_((STATUS_PENDING, STATUS_APPROVED)),
            PortalPreassignment.intended_role.in_((CLIENT_USER, CLIENT_MANAGER, DIJI_CS)),
        )
        .distinct()
        .all()
    ):
        _add_role(email, role)

    for u in db.query(User).filter(User.email_normalized != "").all():
        roles_by_email.setdefault(u.email_normalized, set())

    # Impersonation containment (architecture plan §9): computed once, then
    # applied per-candidate below so a scoped (non-admin) operator never
    # even sees a candidate outside their own effective visibility - not
    # merely marked ineligible, genuinely absent from the list. An
    # unrestricted operator's own scope trivially contains everything.
    operator_scope = compute_scope(db, admin)
    bench_ids = internal_bench_client_ids(db)

    results: list[ViewAsCandidateOut] = []
    for email in sorted(roles_by_email):
        roles = roles_by_email[email]
        existing_user = (
            db.query(User)
            .filter(User.email_normalized == email)
            .order_by(User.created_at)
            .first()
        )

        target_scope: Scope | None = None
        target_holds_function_role = False

        if existing_user is not None:
            display_name = existing_user.display_name or None
            target_user_id: uuid.UUID | None = existing_user.id
            has_logged_in = True
            emp_count = client_count = 0
            target_scope = compute_scope(db, existing_user)
            target_holds_function_role = bool(active_role_keys_for_user(db, existing_user.id))
            if existing_user.is_portal_admin:
                roles.add("PORTAL_ADMIN")
                eligible, ineligible_reason = True, None
            elif email_is_ambiguous(db, email):
                eligible, ineligible_reason = False, "ambiguous_identity"
            elif not existing_user.is_active:
                eligible, ineligible_reason = False, "inactive"
            elif existing_user.derived_access_quarantined_at is not None:
                eligible, ineligible_reason = False, "quarantined"
            else:
                eligible = bool(
                    target_scope.client_relationships
                    or target_scope.visible_employee_ids
                    or target_scope.visible_client_ids
                )
                ineligible_reason = None if eligible else "no_effective_scope"
                emp_count = len(target_scope.visible_employee_ids)
                client_count = len(target_scope.visible_client_ids)
        else:
            target_user_id = None
            has_logged_in = False
            prospective = compute_prospective_scope(db, email)
            display_name = prospective.display_name
            eligible = prospective.eligible
            ineligible_reason = prospective.ineligible_reason
            emp_count = client_count = 0
            target_scope = prospective.scope
            if eligible and prospective.scope is not None:
                if prospective.is_business_partner:
                    roles.add("BUSINESS_PARTNER")
                if prospective.is_client_manager:
                    roles.add("CLIENT_MANAGER")
                emp_count = len(prospective.scope.visible_employee_ids)
                client_count = len(prospective.scope.visible_client_ids)

        if target_scope is not None and not can_impersonate(
            operator_scope=operator_scope,
            target_scope=target_scope,
            target_holds_function_role=target_holds_function_role,
            bench_client_ids=bench_ids,
        ):
            continue

        if q:
            q_lower = q.strip().lower()
            haystack = f"{email} {display_name or ''}".lower()
            if q_lower not in haystack:
                continue

        results.append(
            ViewAsCandidateOut(
                email_normalized=email,
                display_name=display_name,
                target_user_id=target_user_id,
                has_logged_in=has_logged_in,
                roles=sorted(roles),
                eligible=eligible,
                ineligible_reason=ineligible_reason,
                represented_employee_count=emp_count,
                represented_client_count=client_count,
            )
        )

    return results


# ---------------------------------------------------------------------------
# Access Lookup (v2.9.0) - consolidated, read-only pre-login identity
# inspection tool. Management -> Access & Relationships -> Access Lookup.
#
# Permission: deliberately reuses the SAME permission combination already
# gating the Relationships tab's own read-only cross-referencing (see the
# user picker a few hundred lines above, "reachable by
# access_relationships.view/.manage alone") rather than inventing a new
# key or broadening to every Management section's union. This is a
# consolidated READ surface over data several other sections already
# expose piecemeal (Users, Relationships, Derived Access, Preassignments,
# Invitations) - access_relationships.view/.manage is the narrowest
# existing permission that already implies "this admin may cross-
# reference portal identities", and access.manage is kept as the same
# still-valid legacy alternative every other endpoint in this transition
# accepts.
#
# Never writes anything, never triggers a BambooHR sync, never sends an
# invitation - this module only ever SELECTs.
# ---------------------------------------------------------------------------

_ACCESS_LOOKUP_PERMS = (
    "access.manage",
    "access_relationships.view",
    "access_relationships.manage",
    "access_lookup.view",
)


class AccessLookupSummaryOut(BaseModel):
    """One row of a bounded Access Lookup search result."""

    email_normalized: str
    display_name: str | None
    provisioning_state: str  # "not_signed_in" | "provisioned" | "inactive"
    client_names: list[str]
    access_types: list[str]
    invitation_state: str | None
    preassignment_state: str | None
    effective_employee_count: int
    last_relevant_update_at: datetime | None


class AccessLookupBambooRelationshipOut(BaseModel):
    client_id: uuid.UUID
    client_name: str
    relationship_type: str  # "BUSINESS_PARTNER" | "CLIENT_MANAGER"
    employee_count: int
    employee_names: list[str]
    source_label: str
    is_active: bool


class AccessLookupPreassignmentOut(BaseModel):
    # Safe identifiers for contextual navigation into Team Assignments'
    # prospective mode (v2.10.0, Part 1 Proposal C) - the preassignment is
    # re-resolved server-side on arrival there regardless; these are never
    # trusted as authorization on their own.
    id: uuid.UUID
    client_id: uuid.UUID | None
    intended_role: str
    client_hint_name: str | None
    manager_scope: str | None
    selected_team_member_names: list[str]
    status: str
    created_at: datetime
    conversion_state: str


class AccessLookupClientRelationshipOut(BaseModel):
    client_id: uuid.UUID
    client_name: str
    assignment_type: str
    manager_scope: str | None


class AccessLookupProvisionedAccessOut(BaseModel):
    user_id: uuid.UUID
    user_status: str  # "active" | "inactive"
    is_portal_admin: bool
    client_relationships: list[AccessLookupClientRelationshipOut]
    direct_manager_employee_assignment_count: int


class AccessLookupOverridesOut(BaseModel):
    portal_added_employee_names: list[str]
    hidden_employee_names: list[str]


class AccessLookupInvitationOut(BaseModel):
    eligible: bool
    status: str | None
    delivery_status: str | None
    sent_at: datetime | None
    first_login_at: datetime | None


class AccessLookupEffectiveAccessOut(BaseModel):
    employee_total: int
    employee_names: list[str]
    breakdown_by_source: dict[str, int]


class AccessLookupDetailOut(BaseModel):
    email_normalized: str
    display_name: str | None
    provisioning_state: str
    bamboo_relationships: list[AccessLookupBambooRelationshipOut]
    preassignment: AccessLookupPreassignmentOut | None
    provisioned_access: AccessLookupProvisionedAccessOut | None
    overrides: AccessLookupOverridesOut
    invitation: AccessLookupInvitationOut | None
    effective_access: AccessLookupEffectiveAccessOut


def _access_lookup_employee_names(
    db: Session, employee_ids: set[uuid.UUID], hidden: set[uuid.UUID] | None = None
) -> dict[uuid.UUID, str]:
    # v2.28.0 (CP-02): Back of House employees the caller may not see are
    # dropped here - every Access Lookup roster name goes through this.
    if hidden:
        employee_ids = set(employee_ids) - hidden
    if not employee_ids:
        return {}
    rows = db.query(Employee.id, Employee.display_name).filter(Employee.id.in_(employee_ids)).all()
    return {row[0]: (row[1] or "") for row in rows}


def _access_lookup_client_names(db: Session, client_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not client_ids:
        return {}
    rows = db.query(Client.id, Client.name).filter(Client.id.in_(client_ids)).all()
    return {row[0]: (row[1] or "") for row in rows}


def _access_lookup_bamboo_relationships(
    db: Session,
    *,
    email_normalized: str,
    bench_client_ids: set[uuid.UUID],
    hidden: set[uuid.UUID] | None = None,
) -> list[AccessLookupBambooRelationshipOut]:
    """
    BambooHR-sourced evidence - independent of any portal preassignment or
    provisioned relationship: Employee.manager_email (Business Partner,
    "Reports To") and active client_managers rows (Client Manager, Client
    Details), exactly the same two authoritative sources
    app/services/derived_access.py reconciles from.
    """
    out: list[AccessLookupBambooRelationshipOut] = []
    if not email_normalized:
        return out

    bp_rows = (
        db.query(Employee.id, Employee.display_name, EmployeeClientAssignment.client_id)
        .join(EmployeeClientAssignment, EmployeeClientAssignment.employee_id == Employee.id)
        .filter(
            func.lower(Employee.manager_email) == email_normalized,
            Employee.manager_email != "",
            EmployeeClientAssignment.status == "CURRENT",
        )
        .all()
    )
    bp_by_client: dict[uuid.UUID, list[str]] = {}
    for emp_id, display_name, client_id in bp_rows:
        if client_id in bench_client_ids or (hidden and emp_id in hidden):
            continue
        bp_by_client.setdefault(client_id, []).append(display_name or "")
    if bp_by_client:
        client_names = _access_lookup_client_names(db, set(bp_by_client))
        for client_id, names in bp_by_client.items():
            out.append(
                AccessLookupBambooRelationshipOut(
                    client_id=client_id,
                    client_name=client_names.get(client_id, ""),
                    relationship_type="BUSINESS_PARTNER",
                    employee_count=len(names),
                    employee_names=sorted(names),
                    source_label="BambooHR",
                    is_active=True,
                )
            )

    cm_rows = (
        db.query(ClientManager.id, ClientManager.client_id, ClientManager.is_active)
        .filter(ClientManager.manager_email_normalized == email_normalized)
        .all()
    )
    if cm_rows:
        client_names = _access_lookup_client_names(db, {row[1] for row in cm_rows})
        for cm_id, client_id, is_active in cm_rows:
            if client_id in bench_client_ids:
                continue
            emp_ids = {
                row[0]
                for row in (
                    db.query(EmployeeClientAssignment.employee_id)
                    .join(
                        EmployeeClientAssignmentManager,
                        EmployeeClientAssignmentManager.employee_client_assignment_id
                        == EmployeeClientAssignment.id,
                    )
                    .filter(
                        EmployeeClientAssignmentManager.client_manager_id == cm_id,
                        EmployeeClientAssignmentManager.is_current == true(),
                        EmployeeClientAssignment.status == "CURRENT",
                    )
                    .all()
                )
            }
            names = sorted(_access_lookup_employee_names(db, emp_ids, hidden).values())
            out.append(
                AccessLookupBambooRelationshipOut(
                    client_id=client_id,
                    client_name=client_names.get(client_id, ""),
                    relationship_type="CLIENT_MANAGER",
                    employee_count=len(names),
                    employee_names=names,
                    source_label="BambooHR",
                    is_active=bool(is_active),
                )
            )
    return out


def _access_lookup_preassignment_detail(
    db: Session, preassignment: PortalPreassignment, hidden: set[uuid.UUID] | None = None
) -> AccessLookupPreassignmentOut:
    client = resolve_preassignment_client_hint(db, preassignment)
    client_name = client.name if client else None

    selected_names: list[str] = []
    conversion_state = "pending"
    if preassignment.status == "CONVERTED":
        conversion_state = "converted"
    elif preassignment.intended_role == CLIENT_MANAGER and client is not None:
        effective_scope = preassignment.manager_scope or MANAGER_SCOPE_CLIENT_WIDE
        if effective_scope == MANAGER_SCOPE_TEAM_SCOPED:
            rows = (
                db.query(PortalPreassignmentEmployeeAssignment)
                .filter(
                    PortalPreassignmentEmployeeAssignment.portal_preassignment_id == preassignment.id,
                    PortalPreassignmentEmployeeAssignment.status == TEAM_MEMBER_STATUS_ACTIVE,
                )
                .all()
            )
            selected_ids = {row.employee_id for row in rows}
            valid_ids = team_member_employee_ids_valid_for_client(db, selected_ids, client.id)
            selected_names = sorted(_access_lookup_employee_names(db, valid_ids, hidden).values())
            if not rows or selected_ids != valid_ids:
                conversion_state = "would_be_blocked"

    return AccessLookupPreassignmentOut(
        id=preassignment.id,
        client_id=client.id if client else None,
        intended_role=preassignment.intended_role,
        client_hint_name=client_name,
        manager_scope=preassignment.manager_scope,
        selected_team_member_names=selected_names,
        status=preassignment.status,
        created_at=preassignment.created_at,
        conversion_state=conversion_state,
    )


def _access_lookup_provisioned_access(db: Session, user: User) -> AccessLookupProvisionedAccessOut:
    assignments = (
        db.query(UserClientAssignment)
        .filter(UserClientAssignment.user_id == user.id, UserClientAssignment.status == STATUS_ACTIVE)
        .all()
    )
    client_names = _access_lookup_client_names(db, {a.client_id for a in assignments})
    rels = [
        AccessLookupClientRelationshipOut(
            client_id=a.client_id,
            client_name=client_names.get(a.client_id, ""),
            assignment_type=a.assignment_type,
            manager_scope=a.manager_scope,
        )
        for a in assignments
    ]
    direct_count = (
        db.query(func.count(ManagerEmployeeAssignment.id))
        .filter(
            ManagerEmployeeAssignment.user_client_assignment_id.in_([a.id for a in assignments]),
            ManagerEmployeeAssignment.status == STATUS_ACTIVE,
        )
        .scalar()
        if assignments
        else 0
    )
    return AccessLookupProvisionedAccessOut(
        user_id=user.id,
        user_status="active" if user.is_active else "inactive",
        is_portal_admin=user.is_portal_admin,
        client_relationships=rels,
        direct_manager_employee_assignment_count=int(direct_count or 0),
    )


def _access_lookup_overrides(
    db: Session,
    user: User | None,
    preassignment: PortalPreassignment | None = None,
    hidden: set[uuid.UUID] | None = None,
) -> AccessLookupOverridesOut:
    if user is None:
        # Pre-login (v2.10.0): a never-signed-in identity has no
        # UserClientAssignment, so no real ManagerEmployeeAssignment/
        # TeamMemberExclusion rows exist yet - surface the pre-login
        # mirrors instead (PortalPreassignmentEmployeeAssignment /
        # PortalPreassignmentTeamExclusion), when a preassignment was
        # resolved for this identity. Read-only; never creates anything.
        if preassignment is None:
            return AccessLookupOverridesOut(portal_added_employee_names=[], hidden_employee_names=[])
        added_ids = {
            row[0]
            for row in (
                db.query(PortalPreassignmentEmployeeAssignment.employee_id)
                .filter(
                    PortalPreassignmentEmployeeAssignment.portal_preassignment_id == preassignment.id,
                    PortalPreassignmentEmployeeAssignment.status == TEAM_MEMBER_STATUS_ACTIVE,
                )
                .all()
            )
        }
        hidden_ids = {
            row[0]
            for row in (
                db.query(PortalPreassignmentTeamExclusion.employee_id)
                .filter(
                    PortalPreassignmentTeamExclusion.portal_preassignment_id == preassignment.id,
                    PortalPreassignmentTeamExclusion.status == PREASSIGNMENT_EXCLUSION_STATUS_ACTIVE,
                )
                .all()
            )
        }
        return AccessLookupOverridesOut(
            portal_added_employee_names=sorted(_access_lookup_employee_names(db, added_ids, hidden).values()),
            hidden_employee_names=sorted(_access_lookup_employee_names(db, hidden_ids, hidden).values()),
        )
    assignment_ids = [
        row[0]
        for row in (
            db.query(UserClientAssignment.id)
            .filter(UserClientAssignment.user_id == user.id, UserClientAssignment.status == STATUS_ACTIVE)
            .all()
        )
    ]
    if not assignment_ids:
        return AccessLookupOverridesOut(portal_added_employee_names=[], hidden_employee_names=[])

    added_ids = {
        row[0]
        for row in (
            db.query(ManagerEmployeeAssignment.employee_id)
            .filter(
                ManagerEmployeeAssignment.user_client_assignment_id.in_(assignment_ids),
                ManagerEmployeeAssignment.status == STATUS_ACTIVE,
            )
            .all()
        )
    }
    hidden_ids = {
        row[0]
        for row in (
            db.query(TeamMemberExclusion.employee_id)
            .filter(
                TeamMemberExclusion.user_client_assignment_id.in_(assignment_ids),
                TeamMemberExclusion.status == EXCLUSION_STATUS_ACTIVE,
            )
            .all()
        )
    }
    return AccessLookupOverridesOut(
        portal_added_employee_names=sorted(_access_lookup_employee_names(db, added_ids, hidden).values()),
        hidden_employee_names=sorted(_access_lookup_employee_names(db, hidden_ids, hidden).values()),
    )


def _access_lookup_invitation(db: Session, email_normalized: str) -> AccessLookupInvitationOut | None:
    from app.models.invitation import PortalInvitation

    inv = (
        db.query(PortalInvitation).filter(PortalInvitation.email_normalized == email_normalized).first()
    )
    if inv is None:
        return None
    return AccessLookupInvitationOut(
        eligible=True,
        status=inv.status,
        delivery_status=inv.delivery_status,
        sent_at=inv.sent_at,
        first_login_at=inv.first_login_at,
    )


def _access_lookup_effective_access(
    db: Session,
    *,
    scope: Scope | None,
    bamboo: list[AccessLookupBambooRelationshipOut],
    hidden: set[uuid.UUID] | None = None,
) -> AccessLookupEffectiveAccessOut:
    employee_ids: set[uuid.UUID] = set(scope.visible_employee_ids) if scope is not None else set()
    if hidden:
        employee_ids -= hidden
    names = sorted(_access_lookup_employee_names(db, employee_ids).values())
    breakdown: dict[str, int] = {}
    if scope is not None and scope.bp_derived_employee_ids:
        breakdown["business_partner"] = len(scope.bp_derived_employee_ids & employee_ids)
    for rel in bamboo:
        if rel.relationship_type == "CLIENT_MANAGER" and rel.is_active:
            breakdown["bamboo_client_manager"] = breakdown.get("bamboo_client_manager", 0) + rel.employee_count
    non_bp = len(employee_ids) - sum(breakdown.values())
    if non_bp > 0:
        breakdown["portal_or_other"] = non_bp
    return AccessLookupEffectiveAccessOut(
        employee_total=len(employee_ids), employee_names=names, breakdown_by_source=breakdown
    )


@router.get("/access-lookup", response_model=list[AccessLookupSummaryOut])
def search_access_lookup(
    q: str = Query(..., min_length=1, max_length=320),
    limit: int = Query(default=20, ge=1, le=50),
    admin: User = Depends(require_any_permission(*_ACCESS_LOOKUP_PERMS)),
    db: Session = Depends(get_db),
) -> list[AccessLookupSummaryOut]:
    """
    Read-only, consolidated identity search (v2.9.0). Never writes, never
    triggers a BambooHR sync, never sends an invitation. Normalized-email
    union of every supported source (same discovery sources as
    /view-as/candidates, PLUS invitation-only contacts), filtered by q
    against email / display name / connected client name, then narrowed
    by the SAME impersonation-containment check /view-as/candidates uses
    so a scoped (non-unrestricted) admin can never discover a contact
    outside their own authorized visibility. Bounded to `limit` results
    (default 20, max 50) - never an unbounded dump.
    """
    from app.models.invitation import PortalInvitation

    q_lower = q.strip().lower()
    if not q_lower:
        return []

    roles_by_email: dict[str, set[str]] = {}

    def _add_role(email: str | None, role: str) -> None:
        normalized = normalize_email(email or "")
        if normalized:
            roles_by_email.setdefault(normalized, set()).add(role)

    for (email,) in (
        db.query(Employee.manager_email)
        .filter(Employee.manager_email.isnot(None), Employee.manager_email != "")
        .distinct()
        .all()
    ):
        _add_role(email, "BUSINESS_PARTNER")

    for (email,) in (
        db.query(ClientManager.manager_email_normalized)
        .filter(ClientManager.manager_email_normalized != "")
        .distinct()
        .all()
    ):
        _add_role(email, "CLIENT_MANAGER")

    for email, role in (
        db.query(PortalPreassignment.email_normalized, PortalPreassignment.intended_role).distinct().all()
    ):
        _add_role(email, role)

    for (email,) in db.query(PortalInvitation.email_normalized).distinct().all():
        _add_role(email, "INVITATION")

    for u in db.query(User).filter(User.email_normalized != "").all():
        roles_by_email.setdefault(u.email_normalized, set())

    operator_scope = compute_scope(db, admin)
    bench_ids = internal_bench_client_ids(db)
    hidden = _management_hidden_employee_ids(db, admin)

    results: list[AccessLookupSummaryOut] = []
    for email in sorted(roles_by_email):
        if len(results) >= limit:
            break

        existing_user = (
            db.query(User).filter(User.email_normalized == email).order_by(User.created_at).first()
        )
        target_scope: Scope | None = None
        target_holds_function_role = False
        display_name: str | None = None
        provisioning_state: str

        if existing_user is not None:
            display_name = existing_user.display_name or None
            provisioning_state = "provisioned" if existing_user.is_active else "inactive"
            target_scope = compute_scope(db, existing_user)
            target_holds_function_role = bool(active_role_keys_for_user(db, existing_user.id))
        else:
            provisioning_state = "not_signed_in"
            prospective = compute_prospective_scope(db, email)
            display_name = prospective.display_name
            target_scope = prospective.scope

        if target_scope is not None and not can_impersonate(
            operator_scope=operator_scope,
            target_scope=target_scope,
            target_holds_function_role=target_holds_function_role,
            bench_client_ids=bench_ids,
        ):
            continue

        client_names: list[str] = []
        if target_scope is not None and target_scope.visible_client_ids:
            client_names = sorted(_access_lookup_client_names(db, target_scope.visible_client_ids).values())

        haystack = f"{email} {display_name or ''} {' '.join(client_names)}".lower()
        if q_lower not in haystack:
            continue

        inv = (
            db.query(PortalInvitation.status)
            .filter(PortalInvitation.email_normalized == email)
            .first()
        )
        pa = (
            db.query(PortalPreassignment.status)
            .filter(PortalPreassignment.email_normalized == email)
            .order_by(PortalPreassignment.created_at.desc())
            .first()
        )

        results.append(
            AccessLookupSummaryOut(
                email_normalized=email,
                display_name=display_name,
                provisioning_state=provisioning_state,
                client_names=client_names,
                access_types=sorted(roles_by_email[email]),
                invitation_state=inv[0] if inv else None,
                preassignment_state=pa[0] if pa else None,
                effective_employee_count=(
                    len(set(target_scope.visible_employee_ids) - hidden) if target_scope else 0
                ),
                last_relevant_update_at=existing_user.updated_at if existing_user is not None else None,
            )
        )

    return results


# Registered BEFORE /access-lookup/{email_normalized} so the literal
# "initial-options" segment is never swallowed as a path parameter value
# (same precedent as /admin/users/lookup vs /admin/users/{user_id}).
@router.get("/access-lookup/initial-options", response_model=list[AccessLookupSummaryOut])
def access_lookup_initial_options(
    admin: User = Depends(require_any_permission(*_ACCESS_LOOKUP_PERMS)),
    db: Session = Depends(get_db),
) -> list[AccessLookupSummaryOut]:
    """
    Bounded, cheap starting point for Access Lookup's combobox before the
    admin has typed anything (v2.11.0) - deliberately NOT a smaller version
    of search_access_lookup's full union. Queries ONLY the `users` table
    (active, provisioned users), never BambooHR/preassignment/invitation
    sources - those remain typed-search-only via GET /access-lookup. Capped
    at 20 rows, deterministic order (display_name, then email as a
    tiebreaker). Reuses the exact same permission gate and the exact same
    can_impersonate containment check as the full search, so a scoped
    (non-unrestricted) admin never sees a user outside their own authorized
    visibility here either - this endpoint does not relax containment just
    because it's an "initial" list.
    """
    operator_scope = compute_scope(db, admin)
    bench_ids = internal_bench_client_ids(db)
    hidden = _management_hidden_employee_ids(db, admin)

    candidates = (
        db.query(User)
        .filter(User.is_active == true(), User.email_normalized != "")
        .order_by(User.display_name.asc(), User.email_normalized.asc())
        .all()
    )

    results: list[AccessLookupSummaryOut] = []
    for u in candidates:
        if len(results) >= 20:
            break
        target_scope = compute_scope(db, u)
        target_holds_function_role = bool(active_role_keys_for_user(db, u.id))
        if not can_impersonate(
            operator_scope=operator_scope,
            target_scope=target_scope,
            target_holds_function_role=target_holds_function_role,
            bench_client_ids=bench_ids,
        ):
            continue

        client_names: list[str] = []
        if target_scope.visible_client_ids:
            client_names = sorted(_access_lookup_client_names(db, target_scope.visible_client_ids).values())

        results.append(
            AccessLookupSummaryOut(
                email_normalized=u.email_normalized,
                display_name=u.display_name or None,
                provisioning_state="provisioned",
                client_names=client_names,
                access_types=["PROVISIONED"],
                invitation_state=None,
                preassignment_state=None,
                effective_employee_count=len(set(target_scope.visible_employee_ids) - hidden),
                last_relevant_update_at=u.updated_at,
            )
        )

    return results


@router.get("/access-lookup/{email_normalized}", response_model=AccessLookupDetailOut)
def get_access_lookup_detail(
    email_normalized: str,
    admin: User = Depends(require_any_permission(*_ACCESS_LOOKUP_PERMS)),
    db: Session = Depends(get_db),
) -> AccessLookupDetailOut:
    """
    Full read-only dossier for one identity (v2.9.0) - the consolidated
    "what does the portal/BambooHR already know about this person" view.
    Never writes. Containment-checked exactly like the search endpoint:
    an out-of-visibility identity 404s rather than leaking even a summary.
    """
    normalized = normalize_email(email_normalized)
    if not normalized:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    bench_ids = internal_bench_client_ids(db)
    operator_scope = compute_scope(db, admin)

    existing_user = db.query(User).filter(User.email_normalized == normalized).first()
    target_scope: Scope | None
    target_holds_function_role = False
    display_name: str | None
    provisioning_state: str
    provisioned_access: AccessLookupProvisionedAccessOut | None = None

    if existing_user is not None:
        display_name = existing_user.display_name or None
        provisioning_state = "provisioned" if existing_user.is_active else "inactive"
        target_scope = compute_scope(db, existing_user)
        target_holds_function_role = bool(active_role_keys_for_user(db, existing_user.id))
        provisioned_access = _access_lookup_provisioned_access(db, existing_user)
    else:
        provisioning_state = "not_signed_in"
        prospective = compute_prospective_scope(db, normalized)
        display_name = prospective.display_name
        target_scope = prospective.scope

    if target_scope is not None and not can_impersonate(
        operator_scope=operator_scope,
        target_scope=target_scope,
        target_holds_function_role=target_holds_function_role,
        bench_client_ids=bench_ids,
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    hidden = _management_hidden_employee_ids(db, admin)
    bamboo = _access_lookup_bamboo_relationships(
        db, email_normalized=normalized, bench_client_ids=bench_ids, hidden=hidden
    )

    preassignment_row = (
        db.query(PortalPreassignment)
        .filter(PortalPreassignment.email_normalized == normalized)
        .order_by(PortalPreassignment.created_at.desc())
        .first()
    )
    preassignment_detail = (
        _access_lookup_preassignment_detail(db, preassignment_row, hidden)
        if preassignment_row is not None
        else None
    )

    overrides = _access_lookup_overrides(db, existing_user, preassignment_row, hidden)
    invitation = _access_lookup_invitation(db, normalized)
    effective_access = _access_lookup_effective_access(db, scope=target_scope, bamboo=bamboo, hidden=hidden)

    nothing_found = (
        existing_user is None
        and target_scope is None
        and preassignment_row is None
        and not bamboo
        and invitation is None
    )
    if nothing_found:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    return AccessLookupDetailOut(
        email_normalized=normalized,
        display_name=display_name,
        provisioning_state=provisioning_state,
        bamboo_relationships=bamboo,
        preassignment=preassignment_detail,
        provisioned_access=provisioned_access,
        overrides=overrides,
        invitation=invitation,
        effective_access=effective_access,
    )


# ---------------------------------------------------------------------------
# Management Overview summary
# ---------------------------------------------------------------------------
# One permission-scoped endpoint that replaces the old Overview pattern of
# fetching every /admin/{users,clients,employees,relationships,audit-events,
# sync-runs} list up front and aggregating client-side. Every optional block
# is composed ONLY when the (View-As-aware) effective identity holds the
# permission that section needs - a block the caller may not see is left
# None, so the payload itself never carries out-of-scope data.


def _alembic_head(db: Session) -> str | None:
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001 - a status probe must never 500
        return None


def _overview_access(db: Session) -> OverviewAccessOut:
    by_role = OverviewRelationshipsByRole()
    rows = (
        db.query(UserClientAssignment.assignment_type, UserClientAssignment.manager_scope, func.count())
        .filter(UserClientAssignment.status == STATUS_ACTIVE)
        .group_by(UserClientAssignment.assignment_type, UserClientAssignment.manager_scope)
        .all()
    )
    for atype, mscope, count in rows:
        if atype == CLIENT_USER:
            by_role.client_user += count
        elif atype == DIJI_CS:
            by_role.diji_cs += count
        elif atype == CLIENT_MANAGER:
            if mscope == CLIENT_WIDE:
                by_role.client_manager_wide += count
            else:
                by_role.client_manager_team += count
    by_role.business_partner = (
        db.query(func.count(DerivedAccessGrant.id))
        .filter(
            DerivedAccessGrant.status == GRANT_ACTIVE,
            DerivedAccessGrant.kind == KIND_BUSINESS_PARTNER,
        )
        .scalar()
        or 0
    )
    return OverviewAccessOut(
        active_users=db.query(func.count(User.id)).filter(User.is_active == true()).scalar() or 0,
        active_clients=db.query(func.count(Client.id)).filter(Client.is_active == true()).scalar() or 0,
        active_employees=(
            db.query(func.count(Employee.id))
            .filter(Employee.status == ACTIVE_STATUS_CANONICAL)
            .scalar()
            or 0
        ),
        pending_preassignments=(
            db.query(func.count(PortalPreassignment.id))
            .filter(PortalPreassignment.status == STATUS_PENDING)
            .scalar()
            or 0
        ),
        relationships_by_role=by_role,
    )


def _overview_sync(db: Session, settings: Settings) -> OverviewSyncOut:
    runs = db.query(SyncRun).order_by(SyncRun.started_at.desc()).limit(20).all()
    newest = runs[0] if runs else None
    consecutive_failures = 0
    for run in runs:
        if run.status == "FAILED":
            consecutive_failures += 1
        elif run.status in ("SUCCESS", "RUNNING"):
            break
    counts: dict = {}
    if newest and isinstance(newest.step_results, dict):
        for stage, detail in newest.step_results.items():
            if isinstance(detail, dict):
                for k, v in detail.items():
                    if isinstance(v, int) and not isinstance(v, bool):
                        counts[f"{stage}.{k}"] = v
    return OverviewSyncOut(
        last_status=newest.status if newest else None,
        last_mode=newest.mode if newest else None,
        last_started_at=newest.started_at if newest else None,
        last_completed_at=newest.completed_at if newest else None,
        scheduler_enabled=bool(settings.bamboo_sync_scheduler_enabled),
        consecutive_failures=consecutive_failures,
        last_run_counts=dict(list(counts.items())[:12]),
    )


def _overview_derived_access(db: Session) -> OverviewDerivedAccessOut:
    cfg = get_or_create_config(db)
    phase = getattr(cfg, "phase", "NEW") or "NEW"
    display = {"NEW": "Not activated", "ACTIVE": "Active", "PAUSED": "Paused"}.get(phase, phase)
    return OverviewDerivedAccessOut(
        phase=phase,
        display_state=display,
        active_grants=(
            db.query(func.count(DerivedAccessGrant.id))
            .filter(DerivedAccessGrant.status == GRANT_ACTIVE)
            .scalar()
            or 0
        ),
        quarantined_users=(
            db.query(func.count(User.id))
            .filter(User.derived_access_quarantined_at.isnot(None))
            .scalar()
            or 0
        ),
        last_reconcile_at=getattr(cfg, "last_reconcile_at", None),
    )


def _overview_audit_recent(db: Session, hidden: set[uuid.UUID] | None = None) -> list[OverviewAuditEntryOut]:
    rows = db.query(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(8).all()
    actor_labels = _actor_labels_by_id(db, {r.actor_user_id for r in rows})
    target_pairs = {(r.target_type, r.target_id) for r in rows if r.target_type and r.target_id}
    target_labels = _resolve_target_labels(db, target_pairs, hidden)
    out: list[OverviewAuditEntryOut] = []
    for r in rows:
        subject = None
        details = r.details if isinstance(r.details, dict) else {}
        if r.action in ("role.granted", "role.revoked"):
            rk = details.get("role")
            subject = ROLE_CATALOGUE.get(rk, {}).get("display_name", rk) if rk else None
        elif r.action in ("permission.granted", "permission.revoked"):
            subject = details.get("permission")
        out.append(
            OverviewAuditEntryOut(
                id=f"audit:{r.id}",
                action=r.action,
                action_label=_humanize_action_label(r.action),
                actor_label=actor_labels.get(r.actor_user_id, "Unknown"),
                target_label=_target_label(r.target_type, r.target_id, target_labels),
                subject_label=subject,
                created_at=r.created_at,
                category=audit_action_category(r.action),
            )
        )
    return out


def _overview_content(db: Session) -> OverviewContentOut:
    today = datetime.now(UTC).date()
    soon = today + timedelta(days=7)

    def _count(*conds) -> int:
        return db.query(func.count(PortalAnnouncement.id)).filter(*conds).scalar() or 0

    hero = _count(
        PortalAnnouncement.display_area == DISPLAY_AREA_HERO, PortalAnnouncement.is_active == true()
    )
    news = _count(
        PortalAnnouncement.display_area == DISPLAY_AREA_NEWS, PortalAnnouncement.is_active == true()
    )
    expired = _count(
        PortalAnnouncement.is_active == true(),
        PortalAnnouncement.end_date.isnot(None),
        PortalAnnouncement.end_date < today,
    )
    scheduled = _count(
        PortalAnnouncement.is_active == true(),
        PortalAnnouncement.start_date.isnot(None),
        PortalAnnouncement.start_date > today,
    )
    expiring_soon = _count(
        PortalAnnouncement.is_active == true(),
        PortalAnnouncement.end_date.isnot(None),
        PortalAnnouncement.end_date >= today,
        PortalAnnouncement.end_date <= soon,
    )
    inactive = _count(PortalAnnouncement.is_active == false())
    # "Active" here = live now: is_active, started (or no start), not expired.
    active = _count(
        PortalAnnouncement.is_active == true(),
        or_(PortalAnnouncement.start_date.is_(None), PortalAnnouncement.start_date <= today),
        or_(PortalAnnouncement.end_date.is_(None), PortalAnnouncement.end_date >= today),
    )
    needs_attention = expired + _count(
        PortalAnnouncement.is_active == true(),
        PortalAnnouncement.image_url != "",
        PortalAnnouncement.image_url.isnot(None),
        or_(PortalAnnouncement.alt_text == "", PortalAnnouncement.alt_text.is_(None)),
    )
    return OverviewContentOut(
        hero_count=hero,
        news_count=news,
        expired_still_active=expired,
        active=active,
        scheduled=scheduled,
        expiring_soon=expiring_soon,
        expired=expired,
        inactive=inactive,
        needs_attention=needs_attention,
    )


def _overview_invitations(db: Session) -> OverviewInvitationsOut:
    from app.models.invitation import PortalInvitation

    counts: dict[str, int] = dict(
        db.query(PortalInvitation.status, func.count(PortalInvitation.id))
        .group_by(PortalInvitation.status)
        .all()
    )
    send_failed = counts.get("send_failed", 0)
    entra_unmatched = counts.get("entra_unmatched", 0)
    return OverviewInvitationsOut(
        total=sum(counts.values()),
        ready_to_send=counts.get("ready_to_send", 0),
        submitted=counts.get("submitted", 0) + counts.get("retried", 0),
        send_failed=send_failed,
        entra_unmatched=entra_unmatched,
        logged_in=counts.get("first_login_completed", 0) + counts.get("welcome_submitted", 0),
        revoked=counts.get("revoked", 0),
        needs_attention=send_failed + entra_unmatched,
    )


def _overview_alerts(
    *,
    sync: OverviewSyncOut | None,
    access: OverviewAccessOut | None,
    derived: OverviewDerivedAccessOut | None,
    content: OverviewContentOut | None,
    invitations: "OverviewInvitationsOut | None",
    impersonation_active: bool,
    settings: Settings,
) -> list[OverviewAlertOut]:
    alerts: list[OverviewAlertOut] = []
    if sync is not None:
        if sync.consecutive_failures >= 2 or sync.last_status == "FAILED":
            alerts.append(
                OverviewAlertOut(
                    level="danger",
                    code="sync_failing",
                    message="The last BambooHR synchronization run failed.",
                    cta_category="sync",
                )
            )
        if not sync.scheduler_enabled and settings.environment in AZURE_HOSTED_ENVIRONMENTS:
            alerts.append(
                OverviewAlertOut(
                    level="warn",
                    code="scheduler_off",
                    message="The BambooHR synchronization scheduler is disabled in this environment.",
                    cta_category="sync",
                )
            )
    if derived is not None:
        if derived.quarantined_users > 0:
            alerts.append(
                OverviewAlertOut(
                    level="warn",
                    code="derived_quarantine",
                    message=f"{derived.quarantined_users} identity(ies) are quarantined from derived access.",
                    cta_category="access",
                )
            )
        if derived.phase == "PAUSED":
            alerts.append(
                OverviewAlertOut(
                    level="warn",
                    code="derived_paused",
                    message="Derived access is paused.",
                    cta_category="access",
                )
            )
    if access is not None and access.pending_preassignments > 0:
        alerts.append(
            OverviewAlertOut(
                level="info",
                code="pending_preassignments",
                message=f"{access.pending_preassignments} pre-assignment(s) awaiting approval.",
                cta_category="team",
            )
        )
    if content is not None and content.expired_still_active > 0:
        n = content.expired_still_active
        alerts.append(
            OverviewAlertOut(
                level="info",
                code="announcement_expired_active",
                message=f"{n} announcement(s) are past their end date but still active.",
                cta_category="content",
            )
        )
    if invitations is not None:
        if invitations.send_failed > 0:
            alerts.append(
                OverviewAlertOut(
                    level="danger",
                    code="invitations_failed",
                    message=f"{invitations.send_failed} portal invitation(s) failed to send.",
                    cta_category="invitations",
                )
            )
        if invitations.entra_unmatched > 0:
            alerts.append(
                OverviewAlertOut(
                    level="warn",
                    code="invitations_unmatched",
                    message=f"{invitations.entra_unmatched} invitation(s) have no matched Entra identity.",
                    cta_category="invitations",
                )
            )
    if impersonation_active:
        alerts.append(
            OverviewAlertOut(
                level="info", code="view_as_active", message="You have an active View-As session.",
                cta_category="impersonation",
            )
        )
    return alerts


# Process-local TTL cache for the Overview summary. Key: (sorted effective
# permission keys, View-As target id). A mutation-driven refresh passes
# ?fresh=1 to bypass + repopulate. Small and self-pruning.
_OVERVIEW_SUMMARY_CACHE: dict[tuple, tuple[float, "OverviewSummaryOut"]] = {}
_OVERVIEW_SUMMARY_CACHE_MAX = 500


@router.get("/overview-summary", response_model=OverviewSummaryOut)
def get_overview_summary(
    fresh: bool = False,
    settings: Settings = Depends(get_settings),
    permission_set=Depends(get_permissions),
    active_view_as: ViewAsSession | None = Depends(get_active_view_as_session),
    db: Session = Depends(get_db),
) -> OverviewSummaryOut:
    """
    Permission-scoped Management Overview. 403 unless the (View-As-aware)
    effective identity holds at least one Management permission. Each block
    is composed only for the permission it requires - a Content Editor's
    response has no `access` / `sync` / `audit_recent`, a Portal Admin's has
    everything.

    Served from a short process-local TTL cache
    (``settings.overview_summary_cache_seconds``, default 15) keyed on the
    effective permission set + View-As target; ``?fresh=1`` bypasses and
    repopulates it (the Management console sends this on its post-mutation
    refresh).
    """
    if not permission_set.has_any(MANAGEMENT_PERMISSIONS):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="No Management permission"
        )

    ttl = getattr(settings, "overview_summary_cache_seconds", 0) or 0
    cache_key = (
        # The engine identity keeps the process-global cache from bleeding
        # across the many independent in-memory test databases; in a real
        # deployment there is exactly one engine, so this is a constant.
        id(db.get_bind()),
        tuple(sorted(permission_set.permissions)),
        str(active_view_as.id) if active_view_as is not None else "",
    )
    if ttl and not fresh:
        hit = _OVERVIEW_SUMMARY_CACHE.get(cache_key)
        if hit is not None and (_time_monotonic() - hit[0]) < ttl:
            return hit[1]

    status_out = OverviewStatusOut(
        environment=settings.environment,
        version=settings.app_version,
        git_sha=settings.git_sha,
        build_id=settings.build_id,
        migration=_alembic_head(db),
    )

    access = _overview_access(db) if permission_set.has("access.manage") else None
    direct_grant_user_count = None
    if access is not None:
        direct_grant_user_count = (
            db.query(func.count(func.distinct(UserPermissionGrant.user_id)))
            .filter(UserPermissionGrant.revoked_at.is_(None))
            .scalar()
            or 0
        )
    sync = (
        _overview_sync(db, settings)
        if permission_set.has_any(("sync.view", "sync.run"))
        else None
    )
    derived = (
        _overview_derived_access(db) if permission_set.has("derived_access.view") else None
    )
    audit_recent = (
        _overview_audit_recent(db, hidden_employee_ids_for(db, permission_set.permissions, settings))
        if permission_set.has_any(("operational_audit.view", "security_audit.view"))
        else None
    )
    content = (
        _overview_content(db)
        if permission_set.has_any(("dashboard_content.view", "dashboard_content.manage"))
        else None
    )
    impersonation = None
    if permission_set.has("impersonation.use"):
        provisioned = (
            active_view_as
            if active_view_as is not None and active_view_as.target_kind == TARGET_KIND_PROVISIONED
            else None
        )
        target_email = None
        if active_view_as is not None:
            if provisioned is not None:
                tgt = db.query(User).filter(User.id == active_view_as.target_user_id).first()
                target_email = tgt.email if tgt else None
            else:
                target_email = active_view_as.prospective_email_normalized or None
        impersonation = OverviewImpersonationOut(
            active_target_email=target_email,
            active_expires_at=active_view_as.expires_at if active_view_as is not None else None,
        )

    invitations = (
        _overview_invitations(db) if permission_set.has("portal_invitations.manage") else None
    )

    alerts = _overview_alerts(
        sync=sync,
        access=access,
        derived=derived,
        content=content,
        invitations=invitations,
        impersonation_active=active_view_as is not None
        and permission_set.has("impersonation.use"),
        settings=settings,
    )

    summary = OverviewSummaryOut(
        status=status_out,
        alerts=alerts,
        access=access,
        sync=sync,
        derived_access=derived,
        audit_recent=audit_recent,
        content=content,
        impersonation=impersonation,
        invitations=invitations,
        direct_grant_user_count=direct_grant_user_count,
    )
    if ttl:
        if len(_OVERVIEW_SUMMARY_CACHE) > _OVERVIEW_SUMMARY_CACHE_MAX:
            cutoff = _time_monotonic() - ttl
            for k in [k for k, (ts, _v) in _OVERVIEW_SUMMARY_CACHE.items() if ts < cutoff]:
                _OVERVIEW_SUMMARY_CACHE.pop(k, None)
        _OVERVIEW_SUMMARY_CACHE[cache_key] = (_time_monotonic(), summary)
    return summary


# ---------------------------------------------------------------------------
# Users / clients / relationships (FLOW.md §8 P0 admin capabilities, Gate 5)
# ---------------------------------------------------------------------------


def _effective_role_keys(user: User, active_role_keys: set[str]) -> list[str]:
    """
    The role keys shown for a user in the admin surface: their stored active
    grants, plus "portal_administrator" whenever the legacy is_portal_admin
    flag is set (even without a user_roles row). Same union
    compute_permissions() applies for /me.roles, so the admin console and the
    signed-in user never see a different answer. Sorted.
    """
    keys = set(active_role_keys)
    if user.is_portal_admin:
        keys.add(ROLE_PORTAL_ADMINISTRATOR)
    return sorted(keys)


# Sortable columns for GET /admin/users (plan §10) - an allowlist, never a
# free-form ORDER BY. Every sort ends with a deterministic ", User.id"
# secondary key so a page boundary is stable.
_USER_SORT_COLUMNS = {
    "email": User.email,
    "display_name": User.display_name,
    "created_at": User.created_at,
    "is_active": User.is_active,
}


@router.get("/users", response_model=list[AdminUserOut])
def list_users(
    response: Response,
    q: str | None = Query(default=None, description="Search over email and display name, case-insensitive"),
    limit: int = Query(default=500, ge=1, le=2000, description="Safe upper bound - never an unrestricted dump"),
    page: int | None = Query(default=None, ge=1, description="1-based page; offset-paginate + X-* headers"),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    sort: str | None = Query(default=None, description=f"One of {sorted(_USER_SORT_COLUMNS)}"),
    dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    role: str | None = Query(default=None, description="Only users actively holding this function-role key"),
    active: bool | None = Query(default=None, description="Filter by is_active"),
    has_direct_grant: bool | None = Query(default=None, description="Has an active direct permission grant"),
    access_basis: list[str] | None = Query(default=None, description="Match ANY access-basis token"),
    admin: User = Depends(
        require_any_permission("access.manage", "access_users.view", "access_users.manage")
    ),
    db: Session = Depends(get_db),
) -> list[AdminUserOut]:
    query = db.query(User)
    if q:
        # Whitespace-tolerant, case-insensitive over both email and
        # display name (UAT §7.2/§7.5) - collapsing internal whitespace
        # in the search term so "  nadia   silva " still matches.
        normalized = " ".join(q.strip().lower().split())
        like = f"%{normalized}%"
        query = query.filter(or_(func.lower(User.email).like(like), func.lower(User.display_name).like(like)))

    if active is not None:
        query = query.filter(User.is_active == (true() if active else false()))

    if role:
        role_exists = (
            db.query(UserRole.id)
            .join(Role, Role.id == UserRole.role_id)
            .filter(UserRole.user_id == User.id, UserRole.revoked_at.is_(None), Role.key == role)
            .exists()
        )
        if role == ROLE_PORTAL_ADMINISTRATOR:
            query = query.filter(or_(role_exists, User.is_portal_admin == true()))
        else:
            query = query.filter(role_exists)

    if has_direct_grant is not None:
        grant_exists = (
            db.query(UserPermissionGrant.id)
            .filter(UserPermissionGrant.user_id == User.id, UserPermissionGrant.revoked_at.is_(None))
            .exists()
        )
        query = query.filter(grant_exists if has_direct_grant else ~grant_exists)

    if access_basis:
        conds = [c for c in (_user_access_basis_predicate(db, t) for t in access_basis) if c is not None]
        if conds:
            query = query.filter(or_(*conds))

    sort_col = _USER_SORT_COLUMNS.get(sort or "", User.email)
    order = sort_col.desc() if dir == "desc" else sort_col.asc()
    query = query.order_by(order, User.id)

    offset_page = resolve_offset_page(page, page_size)
    if offset_page is not None:
        total = query.order_by(None).count()
        set_offset_headers(response, total=total, page=offset_page)
        users = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        users = query.limit(limit).all()
    # One shared batched serializer (never an N+1 across the list); order
    # preserved from the query.
    out = serialize_admin_users(db, users)
    return [out[u.id] for u in users]


def _user_access_basis_predicate(db: Session, token: str):
    """
    A correlated predicate for one ``access_basis`` filter token (plan
    §10.1). Column checks where possible, else a correlated EXISTS against
    the relationship / grant / derived tables. Unknown token -> None.
    """
    if token == "baseline":
        return true()
    if token == "portal_admin_flag":
        return User.is_portal_admin == true()
    if token == "quarantined":
        return User.derived_access_quarantined_at.isnot(None)
    if token == "direct_grant":
        return (
            db.query(UserPermissionGrant.id)
            .filter(UserPermissionGrant.user_id == User.id, UserPermissionGrant.revoked_at.is_(None))
            .exists()
        )
    if token == "org_wide":
        return (
            db.query(UserRole.id)
            .join(Role, Role.id == UserRole.role_id)
            .filter(
                UserRole.user_id == User.id,
                UserRole.revoked_at.is_(None),
                Role.key == ROLE_ORG_WIDE_VIEWER,
            )
            .exists()
        )
    if token == "portal_relationship":
        return (
            db.query(UserClientAssignment.id)
            .filter(
                UserClientAssignment.user_id == User.id,
                UserClientAssignment.source == "PORTAL",
                UserClientAssignment.status == STATUS_ACTIVE,
            )
            .exists()
        )
    if token == "client_manager":
        return (
            db.query(UserClientAssignment.id)
            .filter(
                UserClientAssignment.user_id == User.id,
                UserClientAssignment.assignment_type == CLIENT_MANAGER,
                UserClientAssignment.status == STATUS_ACTIVE,
            )
            .exists()
        )
    if token in ("derived_cm", "derived_bp"):
        kind = KIND_CLIENT_MANAGER if token == "derived_cm" else KIND_BUSINESS_PARTNER
        return (
            db.query(DerivedAccessGrant.id)
            .filter(
                DerivedAccessGrant.user_id == User.id,
                DerivedAccessGrant.kind == kind,
                DerivedAccessGrant.status == GRANT_ACTIVE,
            )
            .exists()
        )
    if token == "derived_suppressed":
        return (
            db.query(DerivedAccessSuppression.id)
            .filter(
                DerivedAccessSuppression.user_id == User.id,
                DerivedAccessSuppression.is_active == true(),
            )
            .exists()
        )
    if token.startswith("role:"):
        return (
            db.query(UserRole.id)
            .join(Role, Role.id == UserRole.role_id)
            .filter(
                UserRole.user_id == User.id,
                UserRole.revoked_at.is_(None),
                Role.key == token.split(":", 1)[1],
            )
            .exists()
        )
    return None


def _access_basis_batch(
    db: Session,
    users: list[User],
    roles_by_user: dict[uuid.UUID, set[str]],
    direct_by_user: dict[uuid.UUID, set[str]],
) -> dict[uuid.UUID, list[str]]:
    """
    The "Access basis" chip set for every listed user, in batched queries
    (never N+1) - plan §10.1. Explains *why* a user has portal access:
    baseline, function roles, the legacy portal-admin flag, a direct grant,
    a portal-granted client relationship, an explicit Client Manager
    relationship, derived Client-Manager / Business-Partner access, org-wide
    breadth, an active derived-access suppression, and quarantine.
    """
    ids = [u.id for u in users]
    if not ids:
        return {}
    out: dict[uuid.UUID, set[str]] = {u.id: {"baseline"} for u in users}

    for u in users:
        for rk in roles_by_user.get(u.id, set()):
            out[u.id].add(f"role:{rk}")
            if rk == ROLE_ORG_WIDE_VIEWER:
                out[u.id].add("org_wide")
        stored = roles_by_user.get(u.id, set())
        if u.is_portal_admin and ROLE_PORTAL_ADMINISTRATOR not in stored:
            out[u.id].add("portal_admin_flag")
        if direct_by_user.get(u.id):
            out[u.id].add("direct_grant")
        if u.derived_access_quarantined_at is not None:
            out[u.id].add("quarantined")

    for user_id, atype, source in (
        db.query(UserClientAssignment.user_id, UserClientAssignment.assignment_type, UserClientAssignment.source)
        .filter(UserClientAssignment.user_id.in_(ids), UserClientAssignment.status == STATUS_ACTIVE)
        .all()
    ):
        if source == "PORTAL":
            out[user_id].add("portal_relationship")
        if atype == CLIENT_MANAGER:
            out[user_id].add("client_manager")

    for user_id, kind in (
        db.query(DerivedAccessGrant.user_id, DerivedAccessGrant.kind)
        .filter(DerivedAccessGrant.user_id.in_(ids), DerivedAccessGrant.status == GRANT_ACTIVE)
        .all()
    ):
        out[user_id].add("derived_cm" if kind == KIND_CLIENT_MANAGER else "derived_bp")

    for (user_id,) in (
        db.query(DerivedAccessSuppression.user_id)
        .filter(DerivedAccessSuppression.user_id.in_(ids), DerivedAccessSuppression.is_active == true())
        .all()
    ):
        if user_id in out:
            out[user_id].add("derived_suppressed")

    return {uid: sorted(tokens) for uid, tokens in out.items()}


def serialize_admin_users(db: Session, users: list[User]) -> dict[uuid.UUID, AdminUserOut]:
    """
    The single place an ``AdminUserOut`` is built. Every handler that returns
    a user (list, detail, patch-active, patch-portal-admin, set-roles) goes
    through this so the shape never drifts: ``roles`` is always the
    ``_effective_role_keys`` union (stored grants + the legacy is_portal_admin
    shim), and ``access_basis`` / ``direct_permission_keys`` are always
    populated - all in batched queries, never N+1.
    """
    if not users:
        return {}
    user_ids = [u.id for u in users]
    roles_by_user = active_role_keys_for_users(db, user_ids)
    direct_by_user = active_permission_keys_for_users(db, user_ids)
    basis_by_user = _access_basis_batch(db, users, roles_by_user, direct_by_user)
    return {
        u.id: AdminUserOut(
            id=u.id,
            email=u.email,
            display_name=u.display_name,
            is_portal_admin=u.is_portal_admin,
            is_active=u.is_active,
            is_protected=is_protected_identity(u),
            roles=_effective_role_keys(u, roles_by_user.get(u.id, set())),
            direct_permission_keys=sorted(direct_by_user.get(u.id, set())),
            access_basis=basis_by_user.get(u.id, []),
        )
        for u in users
    }


def serialize_admin_user(db: Session, user: User) -> AdminUserOut:
    """Single-user wrapper over :func:`serialize_admin_users`."""
    return serialize_admin_users(db, [user])[user.id]


def _derived_grants_out(
    db: Session,
    grants: list[DerivedAccessGrant],
    *,
    settings: Settings | None = None,
    hidden: set[uuid.UUID] | None = None,
) -> list[DerivedAccessGrantOut]:
    # v2.28.0 (CP-02): a grant targeting a Back of House employee the caller
    # may not see is omitted entirely (its employee id alone identifies them).
    if hidden:
        grants = [g for g in grants if g.employee_id not in hidden]
    if not grants:
        return []
    settings = settings or get_settings()
    read_enabled = resolve_effective_config(db, settings).read_enabled
    client_ids = {g.client_id for g in grants if g.client_id}
    employee_ids = {g.employee_id for g in grants if g.employee_id}
    user_ids = {g.user_id for g in grants}
    client_names = (
        {c.id: c.name for c in db.query(Client).filter(Client.id.in_(client_ids)).all()} if client_ids else {}
    )
    employee_names = (
        {
            e.id: resolve_display_name(
                e.preferred_name, e.display_name, e.first_name, e.last_name, e.work_email
            )
            for e in db.query(Employee).filter(Employee.id.in_(employee_ids)).all()
        }
        if employee_ids
        else {}
    )
    quarantined_user_ids = {
        row[0]
        for row in db.query(User.id)
        .filter(User.id.in_(user_ids), User.derived_access_quarantined_at.isnot(None))
        .all()
    }
    active_suppression_keys = {
        row[0]
        for row in db.query(DerivedAccessSuppression.suppression_key)
        .filter(DerivedAccessSuppression.is_active == true())
        .all()
    }
    out = []
    for g in grants:
        suppressed = g.source_key in active_suppression_keys
        applied = (
            read_enabled
            and g.status == GRANT_ACTIVE
            and not suppressed
            and g.user_id not in quarantined_user_ids
        )
        reason = None
        if not applied:
            if not read_enabled:
                reason = "read_disabled"
            elif g.status != GRANT_ACTIVE:
                reason = "revoked"
            elif suppressed:
                reason = "suppressed"
            elif g.user_id in quarantined_user_ids:
                reason = "identity_quarantined"
        out.append(
            DerivedAccessGrantOut(
                id=g.id,
                user_id=g.user_id,
                kind=g.kind,
                client_id=g.client_id,
                client_name=client_names.get(g.client_id),
                employee_id=g.employee_id,
                employee_display_name=employee_names.get(g.employee_id),
                manager_scope=g.manager_scope,
                status=g.status,
                source=g.source,
                source_key=g.source_key,
                first_derived_at=g.first_derived_at,
                last_verified_at=g.last_verified_at,
                revoked_at=g.revoked_at,
                suppressed=suppressed,
                applied=applied,
                not_applied_reason=reason,
            )
        )
    return out


def _source_key_employee_id(source_key: str | None) -> uuid.UUID | None:
    """The employee a derived-access key names, if any: Business Partner keys
    are ``derived:bp:<user_id>:<employee_id>`` (app/models/derived_access.py)."""
    parts = (source_key or "").split(":")
    if len(parts) == 4 and parts[:2] == ["derived", "bp"]:
        try:
            return uuid.UUID(parts[3])
        except ValueError:
            return None
    return None


def _suppression_employee_ids(row: DerivedAccessSuppression) -> set[uuid.UUID]:
    ids = {row.employee_id} if row.employee_id else set()
    key_emp = _source_key_employee_id(row.suppression_key)
    return ids | ({key_emp} if key_emp else set())


def _suppressions_out(db: Session, rows: list[DerivedAccessSuppression]) -> list[DerivedAccessSuppressionOut]:
    if not rows:
        return []
    labels = _actor_labels_by_id(db, {r.suppressed_by_user_id for r in rows})
    return [
        DerivedAccessSuppressionOut(
            id=r.id,
            suppression_key=r.suppression_key,
            kind=r.kind,
            user_id=r.user_id,
            client_id=r.client_id,
            employee_id=r.employee_id,
            is_active=r.is_active,
            reason=r.reason,
            suppressed_by_label=labels.get(r.suppressed_by_user_id, "unknown"),
            suppressed_at=r.suppressed_at,
            expires_at=r.expires_at,
            lifted_at=r.lifted_at,
        )
        for r in rows
    ]


@router.get("/users/lookup", response_model=list[UserLookupOut])
def list_user_lookup(
    q: str | None = Query(default=None, description="Case-insensitive substring of email or display name"),
    admin: User = Depends(
        require_any_permission("access.manage", "access_relationships.view", "access_relationships.manage")
    ),
    db: Session = Depends(get_db),
) -> list[UserLookupOut]:
    """
    Minimal, active-only user projection for the Relationships grant form's
    User picker (v2.5.0) - reachable by access_relationships.view/.manage
    alone, so a Relationships-only persona never needs access_users.view/
    .manage (and thus never needs the full GET /admin/users surface) just
    to pick a user here. Registered before /users/{user_id} so "lookup"
    is never swallowed as a path parameter.
    """
    query = db.query(User).filter(User.is_active == true())
    if q:
        needle = f"%{q.strip().lower()}%"
        query = query.filter(
            or_(func.lower(User.email).like(needle), func.lower(User.display_name).like(needle))
        )
    query = query.order_by(User.display_name, User.email, User.id)
    return [UserLookupOut(id=u.id, email=u.email, display_name=u.display_name) for u in query.all()]


@router.get("/users/{user_id}", response_model=AdminUserDetailOut)
def get_user_detail(
    user_id: uuid.UUID,
    admin: User = Depends(
        require_any_permission("access.manage", "access_users.view", "access_users.manage")
    ),
    db: Session = Depends(get_db),
) -> AdminUserDetailOut:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    relationship_rows = (
        db.query(UserClientAssignment, Client.name)
        .join(Client, Client.id == UserClientAssignment.client_id)
        .filter(UserClientAssignment.user_id == user.id)
        .order_by(UserClientAssignment.status, Client.name)
        .all()
    )
    grants = (
        db.query(DerivedAccessGrant)
        .filter(DerivedAccessGrant.user_id == user.id)
        .order_by(DerivedAccessGrant.kind, DerivedAccessGrant.source_key)
        .all()
    )
    suppression_rows = (
        db.query(DerivedAccessSuppression)
        .filter(DerivedAccessSuppression.user_id == user.id)
        .order_by(DerivedAccessSuppression.suppressed_at.desc())
        .all()
    )
    hidden = _management_hidden_employee_ids(db, admin)
    # Shared base (roles / access_basis / direct_permission_keys / flags) +
    # the detail-only fields on top - no divergence from the list shape.
    base = serialize_admin_user(db, user)
    return AdminUserDetailOut(
        **base.model_dump(),
        entra_object_id=user.entra_object_id,
        relationships=[
            AdminUserRelationshipOut(
                id=a.id, client_id=a.client_id, client_name=client_name, assignment_type=a.assignment_type,
                manager_scope=a.manager_scope, status=a.status, revoked_at=a.revoked_at, source=a.source,
            )
            for a, client_name in relationship_rows
        ],
        derived_grants=_derived_grants_out(db, grants, hidden=hidden),
        suppressions=_suppressions_out(
            db, [r for r in suppression_rows if not (_suppression_employee_ids(r) & hidden)]
        ),
    )


@router.patch("/users/{user_id}/active", response_model=AdminUserOut)
def patch_user_active(
    user_id: uuid.UUID,
    payload: PatchUserActiveRequest,
    admin: User = Depends(require_any_permission("access.manage", "access_users.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> AdminUserOut:
    """
    Activate/deactivate a portal user. A deactivated user is rejected at
    authentication time (app/api/deps.py: account_deactivated) regardless
    of any relationship they still hold - this never deletes the user or
    their relationship history (FLOW.md §10: revoke/deactivate, not
    delete).
    """
    if user_id == admin.id and not payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own account"
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if not payload.is_active and is_protected_identity(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This Portal Administrator is protected and cannot be deactivated.",
        )

    if (
        not payload.is_active
        and ROLE_PORTAL_SUPER_ADMINISTRATOR in active_role_keys_for_user(db, user.id)
        and ROLE_PORTAL_SUPER_ADMINISTRATOR not in compute_permissions(db, admin).roles
    ):
        # v2.28.0: an ordinary administrator cannot switch off a Portal
        # Super Administrator (the escalation guard's mirror image).
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a Portal Super Administrator can deactivate a Portal Super Administrator.",
        )

    target_is_full_admin = user.is_portal_admin or bool(
        active_role_keys_for_user(db, user.id) & {ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR}
    )
    if not payload.is_active and target_is_full_admin:
        # v2.10.0 (approved plan Part 4/§12) - newly-discovered gap: this
        # endpoint is reachable by access_users.manage alone (not
        # Portal-Administrator-gated), unlike demotion/role-removal, which
        # already count_other_active_full_admins-guard themselves. Without
        # this check, a non-admin holding only access_users.manage could
        # deactivate the last active Portal Administrator and reach the
        # identical zero-admin state through a different door. The OUTER
        # gate here must itself be union-aware (checked via
        # target_is_full_admin above, not user.is_portal_admin alone) -
        # a role-only admin (granted the portal_administrator role without
        # ever having the legacy boolean set) is just as much a "full
        # admin" as a boolean-only one, and checking the boolean alone
        # would silently skip this guard for them. The inner
        # count_other_active_full_admins call is independently
        # union-aware too (counts the OTHER remaining admins by either
        # signal), so deactivating the boolean can't leave zero admins
        # while a role-only admin exists, or vice versa.
        if count_other_active_full_admins(db, exclude_user_id=user.id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="At least one active Portal Administrator must remain.",
            )

    if user.is_active != payload.is_active:
        user.is_active = payload.is_active
        # Atomic: the state change and its audit row land (or roll back)
        # together in one transaction - never a changed row with no audit
        # trail, and never an audit row for a change that didn't stick.
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="user.activate" if payload.is_active else "user.deactivate",
            correlation_id=str(user.id),
            target_type="user",
            target_id=str(user.id),
            commit=False,
        )
        db.commit()
        db.refresh(user)

    return serialize_admin_user(db, user)


@router.patch("/users/{user_id}/portal-admin", response_model=AdminUserOut)
def patch_user_portal_admin(
    user_id: uuid.UUID,
    payload: PatchUserPortalAdminRequest,
    admin: User = Depends(require_any_permission("access.manage", "access_users.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> AdminUserOut:
    """
    Promote a portal user to Portal Administrator, or remove that role.

    Backend/DB-enforced safety rules (never only the UI):
      * The actor must hold the portal_administrator ROLE itself (not just
        access_users.manage) - v2.5.0 closes a real pre-existing gap here,
        matching the same hard guard already used by role grant/revoke and
        Effective Access grant/revoke (_require_actor_is_portal_administrator).
      * The permanently protected system owner cannot be demoted (403).
      * An admin cannot remove their own Portal Administrator access in
        the same session (403) - promote another admin first.
      * The last remaining active Portal Administrator cannot be demoted
        (409 - a state conflict: the system must never be left with no
        admin).
      * Only an active user can be promoted (400).
      * An unknown user id is 404.
    The role change and its audit row are written atomically in one
    transaction (user.portal_admin_granted / _revoked): a failure to
    record the audit event rolls the role change back with it.
    """
    _require_actor_is_portal_administrator(db, admin)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    granting = payload.is_portal_admin

    if not granting:
        if is_protected_identity(user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This Portal Administrator is protected and cannot be demoted.",
            )
        if user.id == admin.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "You cannot remove your own Portal Administrator access. "
                    "Promote another administrator first."
                ),
            )
        if user.is_portal_admin:
            # Union-aware (architecture plan §10): counts a "full admin" by
            # EITHER signal - the legacy is_portal_admin boolean OR an
            # active portal_administrator role grant - so demoting the
            # boolean can't leave zero admins while a role-only admin
            # exists, or vice versa, during the dual-read window. Internally
            # uses `== true()`, never `.is_(True)` (SQLAlchemy renders the
            # latter as invalid `IS 1` T-SQL on mssql).
            if count_other_active_full_admins(db, exclude_user_id=user.id) == 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="At least one active Portal Administrator must remain.",
                )
    else:
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only an active user can be made a Portal Administrator.",
            )

    if user.is_portal_admin != granting:
        user.is_portal_admin = granting
        # The is_portal_admin shim feeds compute_permissions; drop this
        # request's memoised permission sets so any later read in the same
        # request reflects the change.
        _invalidate_request_cache(db, "perms")
        # Atomic: role change + audit row in one transaction. If the audit
        # insert fails, the role change rolls back with it - never a
        # silently unaudited privilege change.
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="user.portal_admin_granted" if granting else "user.portal_admin_revoked",
            correlation_id=str(user.id),
            target_type="user",
            target_id=str(user.id),
            details={"is_portal_admin": granting},
            commit=False,
        )
        db.commit()
        db.refresh(user)

    return serialize_admin_user(db, user)


# ---------------------------------------------------------------------------
# Function-role grants (the four assignable RBAC roles - org_wide_viewer,
# portal_content_editor, portal_operations_manager, portal_administrator).
# Confirmed decision: role assignment is Portal-Administrator-only, even
# though access.manage is the permission gate below - access.manage is not
# delegated to any other role in v1, but this endpoint checks the actor's
# actual role explicitly so it stays correct if that ever changes.
# ---------------------------------------------------------------------------


class GrantRoleRequest(BaseModel):
    role_key: str


class UserRolesOut(BaseModel):
    user_id: uuid.UUID
    roles: list[str]


def _require_actor_is_portal_administrator(db: Session, admin: User) -> None:
    # v2.28.0: a Portal Super Administrator is also a Portal Administrator.
    if not compute_permissions(db, admin).roles & {ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a Portal Administrator can grant or revoke a function role.",
        )


def _management_hidden_employee_ids(db: Session, admin: User) -> set[uuid.UUID]:
    """v2.28.0 (CP-02): Back of House employees an administrator without
    employees.back_of_house.view must not see in Management pickers/rosters.
    Empty when BACK_OF_HOUSE_EXCLUSION_ENABLED is off."""
    return hidden_employee_ids_for(db, compute_permissions(db, admin).permissions)


def _guard_super_administrator_role_change(db: Session, admin: User, target: User, *, removing: bool) -> None:
    """
    v2.28.0: Portal Super Administrator (Back of House visibility + global
    Team Member Leave Approval) can only be granted or revoked by an actor
    who already holds it - an ordinary Portal Administrator can never
    escalate anyone (themselves included) to it - and is never removable
    from the protected system owner.
    """
    if ROLE_PORTAL_SUPER_ADMINISTRATOR not in compute_permissions(db, admin).roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a Portal Super Administrator can grant or revoke the Portal Super Administrator role.",
        )
    if removing and is_protected_identity(target):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The protected system owner always holds Portal Super Administrator.",
        )
    if removing:
        # Removing the role must never leave the portal without a full
        # administrator: a Super Administrator who holds no ordinary
        # administrator signal stops counting once it is gone.
        remains_full_admin = target.is_portal_admin or ROLE_PORTAL_ADMINISTRATOR in active_role_keys_for_user(
            db, target.id
        )
        if not remains_full_admin and count_other_active_full_admins(db, exclude_user_id=target.id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="At least one active Portal Administrator must remain.",
            )


@router.post("/users/{user_id}/roles", response_model=UserRolesOut, status_code=status.HTTP_201_CREATED)
def grant_user_role(
    user_id: uuid.UUID,
    payload: GrantRoleRequest,
    admin: User = Depends(require_any_permission("access.manage", "access_users.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> UserRolesOut:
    """
    Grants one of the four fixed, assignable function roles
    (FIXED_GRANTABLE_ROLES) to a user - never the implicit `portal_user`
    baseline persona, which is not a stored role. Idempotent: granting an
    already-active role is a no-op, no audit event. The role + audit row
    are written atomically (record_audit_event(commit=False) - a failed
    audit insert rolls the grant back with it, exactly like
    patch_user_portal_admin above).
    """
    _require_actor_is_portal_administrator(db, admin)
    if payload.role_key not in FIXED_GRANTABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"role_key must be one of {sorted(FIXED_GRANTABLE_ROLES)}",
        )
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not target.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only an active user can be granted a role."
        )
    if payload.role_key == ROLE_PORTAL_SUPER_ADMINISTRATOR:
        _guard_super_administrator_role_change(db, admin, target, removing=False)

    before_roles = sorted(active_role_keys_for_user(db, target.id))
    _row, changed = grant_role(db, user_id=target.id, role_key=payload.role_key, granted_by_user_id=admin.id)
    if not changed:
        return UserRolesOut(user_id=target.id, roles=before_roles)
    after_roles = sorted(active_role_keys_for_user(db, target.id))
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="role.granted",
        correlation_id=str(target.id),
        target_type="user",
        target_id=str(target.id),
        details={"role": payload.role_key, "old_roles": before_roles, "new_roles": after_roles},
        commit=False,
    )
    db.commit()
    return UserRolesOut(user_id=target.id, roles=after_roles)


@router.delete("/users/{user_id}/roles/{role_key}", response_model=UserRolesOut)
def revoke_user_role(
    user_id: uuid.UUID,
    role_key: str,
    admin: User = Depends(require_any_permission("access.manage", "access_users.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> UserRolesOut:
    """
    Revokes one of the four fixed, assignable function roles.
    Backend/DB-enforced safety rules for portal_administrator specifically
    (mirrors patch_user_portal_admin's rules for the legacy boolean):
      * the protected system owner cannot lose it (403);
      * an admin cannot remove their own portal_administrator role in the
        same session (403) - promote another administrator first;
      * the last remaining active full admin (by either signal - the
        boolean or a role grant) cannot be removed (409).
    Idempotent: revoking an already-inactive/nonexistent grant is a no-op,
    no audit event. Atomic role change + audit, same pattern as every other
    privilege mutation in this router.
    """
    _require_actor_is_portal_administrator(db, admin)
    if role_key not in FIXED_GRANTABLE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"role_key must be one of {sorted(FIXED_GRANTABLE_ROLES)}",
        )
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if role_key == ROLE_PORTAL_SUPER_ADMINISTRATOR:
        _guard_super_administrator_role_change(db, admin, target, removing=True)
    if role_key == ROLE_PORTAL_ADMINISTRATOR:
        if is_protected_identity(target):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This Portal Administrator is protected and cannot be demoted.",
            )
        if target.id == admin.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "You cannot remove your own Portal Administrator role. "
                    "Promote another administrator first."
                ),
            )
        if count_other_active_full_admins(db, exclude_user_id=target.id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="At least one active Portal Administrator must remain.",
            )

    before_roles = sorted(active_role_keys_for_user(db, target.id))
    row = revoke_role(db, user_id=target.id, role_key=role_key, revoked_by_user_id=admin.id)
    if not (row is not None and row.revoked_at is not None and role_key in before_roles):
        return UserRolesOut(user_id=target.id, roles=before_roles)
    after_roles = sorted(active_role_keys_for_user(db, target.id))
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="role.revoked",
        correlation_id=str(target.id),
        target_type="user",
        target_id=str(target.id),
        details={"role": role_key, "old_roles": before_roles, "new_roles": after_roles},
        commit=False,
    )
    db.commit()
    return UserRolesOut(user_id=target.id, roles=after_roles)


class SetUserRolesRequest(BaseModel):
    role_keys: list[str]


@router.put("/users/{user_id}/roles", response_model=AdminUserOut)
def set_user_roles(
    user_id: uuid.UUID,
    payload: SetUserRolesRequest,
    admin: User = Depends(require_any_permission("access.manage", "access_users.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> AdminUserOut:
    """
    Set a user's assignable function roles to exactly ``role_keys`` in one
    transaction - the bulk form the Management role editor calls instead of N
    sequential POST/DELETE round-trips (plus a separate portal-admin PATCH).
    Diffs against the current active set; each add/remove writes its own
    ``role.granted`` / ``role.revoked`` audit event; the portal_administrator
    guards from ``revoke_user_role`` (protected owner, no self-demote,
    last-admin) apply to a removal of that role here too. Idempotent: an
    unchanged set is a no-op with no audit events.

    Returns the full authoritative ``AdminUserOut`` (built by the shared
    ``serialize_admin_user`` - same shape the list/detail endpoints emit, incl.
    ``roles`` as the ``_effective_role_keys`` union and a fresh ``access_basis``)
    so the client can apply it directly without a follow-up read.
    """
    _require_actor_is_portal_administrator(db, admin)
    desired = set(payload.role_keys)
    unknown = desired - set(FIXED_GRANTABLE_ROLES)
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"role_keys must each be one of {sorted(FIXED_GRANTABLE_ROLES)}",
        )
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    before_roles = sorted(active_role_keys_for_user(db, target.id))
    current = set(before_roles)
    to_add = sorted(desired - current)
    to_remove = sorted(current - desired)
    if ROLE_PORTAL_SUPER_ADMINISTRATOR in to_add or ROLE_PORTAL_SUPER_ADMINISTRATOR in to_remove:
        _guard_super_administrator_role_change(
            db, admin, target, removing=ROLE_PORTAL_SUPER_ADMINISTRATOR in to_remove
        )

    if to_add and not target.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only an active user can be granted a role."
        )

    if ROLE_PORTAL_ADMINISTRATOR in to_remove:
        if is_protected_identity(target):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This Portal Administrator is protected and cannot be demoted.",
            )
        if target.id == admin.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "You cannot remove your own Portal Administrator role. "
                    "Promote another administrator first."
                ),
            )
        if count_other_active_full_admins(db, exclude_user_id=target.id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="At least one active Portal Administrator must remain.",
            )

    if not to_add and not to_remove:
        return serialize_admin_user(db, target)

    for role_key in to_add:
        grant_role(db, user_id=target.id, role_key=role_key, granted_by_user_id=admin.id)
    for role_key in to_remove:
        revoke_role(db, user_id=target.id, role_key=role_key, revoked_by_user_id=admin.id)

    after_roles = sorted(active_role_keys_for_user(db, target.id))
    for role_key in to_add:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="role.granted",
            correlation_id=str(target.id),
            target_type="user",
            target_id=str(target.id),
            details={"role": role_key, "old_roles": before_roles, "new_roles": after_roles},
            commit=False,
        )
    for role_key in to_remove:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="role.revoked",
            correlation_id=str(target.id),
            target_type="user",
            target_id=str(target.id),
            details={"role": role_key, "old_roles": before_roles, "new_roles": after_roles},
            commit=False,
        )
    db.commit()
    db.refresh(target)
    return serialize_admin_user(db, target)


# ---------------------------------------------------------------------------
# Per-user additive entitlements (Phase 5)
#
# Roles stay the source of DEFAULT capability (code-defined ROLE_PERMISSIONS).
# These endpoints layer a grant-only per-user permission on top - e.g. "this
# one Organisation-wide Viewer also needs Impersonation" without inventing a
# fifth role. Enforcement is unchanged: every Management route already calls
# require_permission(), which calls compute_permissions(), which now unions in
# a user's active direct grants - so a grant flows through automatically with
# no per-route change. Hidden frontend tabs are never the authorization
# boundary; the route dependency is.
#
# Guardrails (DB/service-enforced, never only the UI):
#   * grant/revoke require access.manage AND the actor holding the
#     portal_administrator role (_require_actor_is_portal_administrator);
#   * no self-escalation - an actor cannot grant a permission to themselves
#     (revoking your own is allowed);
#   * the protected system owner's direct grants cannot be revoked here;
#   * only a non-baseline Management capability is grantable (400 otherwise) -
#     the four baseline *.view keys are held implicitly by everyone;
#   * mutations are blocked during an active View-As (require_no_active_view_as)
#     and are atomic with their audit row (permission.granted / .revoked).
# ---------------------------------------------------------------------------


_ROLES_GRANTING: dict[str, list[str]] = {
    key: sorted(role_key for role_key, perms in ROLE_PERMISSIONS.items() if key in perms)
    for key in PERMISSION_CATALOGUE
}


def _not_grantable_reason(key: str, grantable: set[str]) -> str | None:
    """Why a catalogue key can't be newly granted to one user, so the
    Effective Access panel can label it correctly instead of guessing."""
    if key in grantable:
        return None
    if key in BASELINE_PERMISSIONS:
        return "baseline"
    if key in LEGACY_NON_GRANTABLE_REPLACEMENTS:
        return "legacy"
    return "portal_administrator_only"


@router.get("/permission-catalogue", response_model=PermissionCatalogueOut)
def get_permission_catalogue(
    admin: User = Depends(
        require_any_permission(
            "access.manage", "access_users.view", "access_users.manage",
            "access_effective.view", "access_effective.manage",
        )
    ),
    db: Session = Depends(get_db),
) -> PermissionCatalogueOut:
    """
    The fixed permission catalogue + which roles grant each key + whether the
    key is directly grantable to an individual user. Read straight from the
    code constants - the single source of truth; no DB read of the catalogue.
    """
    grantable = set(GRANTABLE_DIRECT_PERMISSIONS)
    return PermissionCatalogueOut(
        permissions=[
            PermissionCatalogueEntryOut(
                key=key,
                description=description,
                granted_by_roles=_ROLES_GRANTING.get(key, []),
                directly_grantable=key in grantable,
                is_baseline=key in BASELINE_PERMISSIONS,
                not_grantable_reason=_not_grantable_reason(key, grantable),
                replaced_by=list(LEGACY_NON_GRANTABLE_REPLACEMENTS.get(key, ())),
            )
            for key, description in PERMISSION_CATALOGUE.items()
        ],
        roles={key: meta["display_name"] for key, meta in ROLE_CATALOGUE.items()},
    )


def _effective_access_out(db: Session, target: User) -> EffectiveAccessOut:
    permission_set = compute_permissions(db, target)
    grant_rows = direct_permission_grants_for_user(db, target.id)
    actor_ids = {r.granted_by_user_id for r in grant_rows if r.granted_by_user_id} | {
        r.revoked_by_user_id for r in grant_rows if r.revoked_by_user_id
    }
    labels = _actor_labels_by_id(db, actor_ids) if actor_ids else {}
    return EffectiveAccessOut(
        user_id=target.id,
        email=target.email,
        display_name=target.display_name,
        is_portal_admin=target.is_portal_admin,
        roles=sorted(permission_set.roles),
        role_permissions=sorted(permission_set.role_permissions),
        direct_permissions=sorted(permission_set.direct_permissions),
        direct_grants=[
            DirectGrantOut(
                permission_key=r.permission_key,
                granted_by_label=labels.get(r.granted_by_user_id) if r.granted_by_user_id else None,
                granted_at=r.granted_at,
                reason=r.reason,
                revoked_at=r.revoked_at,
                revoked_by_label=labels.get(r.revoked_by_user_id) if r.revoked_by_user_id else None,
            )
            for r in grant_rows
        ],
        effective_permissions=sorted(permission_set.permissions),
    )


@router.get("/users/{user_id}/effective-access", response_model=EffectiveAccessOut)
def get_user_effective_access(
    user_id: uuid.UUID,
    admin: User = Depends(
        require_any_permission("access.manage", "access_effective.view", "access_effective.manage")
    ),
    db: Session = Depends(get_db),
) -> EffectiveAccessOut:
    """Assigned roles, role-inherited permissions, direct grants (with history) and the enforced union."""
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return _effective_access_out(db, target)


@router.post(
    "/users/{user_id}/permissions", response_model=EffectiveAccessOut, status_code=status.HTTP_201_CREATED
)
def grant_user_permission(
    user_id: uuid.UUID,
    payload: GrantPermissionRequest,
    admin: User = Depends(require_any_permission("access.manage", "access_effective.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> EffectiveAccessOut:
    """
    Grant one non-baseline Management capability directly to a user, additively.
    Idempotent (an already-active grant just refreshes its reason, no audit).
    Atomic grant + audit row (permission.granted). Returns the recomputed
    effective access.
    """
    if not settings.entitlements_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The per-user entitlement layer is currently disabled (ENTITLEMENTS_ENABLED).",
        )
    _require_actor_is_portal_administrator(db, admin)
    if payload.permission_key in NON_GRANTABLE_PERMISSIONS:
        replacements = LEGACY_NON_GRANTABLE_REPLACEMENTS.get(payload.permission_key)
        if replacements:
            # v2.10.0: access.manage / team_assignments.manage - retired
            # from NEW direct grants only (existing holders are unaffected;
            # see migration q3a4b5c6d7e8 and app/models/rbac.py). Name the
            # specific replacement key(s) so the caller knows what to grant
            # instead, rather than the access_effective.manage-specific
            # rationale below, which would be the wrong reason here.
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"'{payload.permission_key}' is retired from new direct grants - "
                    f"grant the specific permission(s) this user needs instead "
                    f"(one or more of {sorted(replacements)})."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Effective Access management is Portal-Administrator-only and cannot be granted directly.",
        )
    if payload.permission_key not in GRANTABLE_DIRECT_PERMISSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "permission_key must be a non-baseline Management capability "
                f"(one of {sorted(GRANTABLE_DIRECT_PERMISSIONS)})"
            ),
        )
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not target.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only an active user can be granted a permission.",
        )
    if target.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot grant a permission to yourself. Ask another Portal Administrator.",
        )

    before = sorted(active_permission_keys_for_user(db, target.id))
    _row, changed = grant_permission(
        db,
        user_id=target.id,
        permission_key=payload.permission_key,
        granted_by_user_id=admin.id,
        reason=payload.reason,
    )
    if changed:
        after = sorted(active_permission_keys_for_user(db, target.id))
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="permission.granted",
            correlation_id=str(target.id),
            target_type="user",
            target_id=str(target.id),
            details={
                "permission": payload.permission_key,
                "reason": payload.reason,
                "old_direct_permissions": before,
                "new_direct_permissions": after,
            },
            commit=False,
        )
        db.commit()
    return _effective_access_out(db, target)


@router.delete("/users/{user_id}/permissions/{permission_key}", response_model=EffectiveAccessOut)
def revoke_user_permission(
    user_id: uuid.UUID,
    permission_key: str,
    admin: User = Depends(require_any_permission("access.manage", "access_effective.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> EffectiveAccessOut:
    """
    Remove a direct per-user grant. Never touches roles or is_portal_admin, so
    it can never cause admin lockout. The protected system owner's grants
    cannot be revoked here (403). Idempotent; atomic revoke + audit
    (permission.revoked).
    """
    _require_actor_is_portal_administrator(db, admin)
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if is_protected_identity(target):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This Portal Administrator is protected; their access cannot be revoked.",
        )

    before = sorted(active_permission_keys_for_user(db, target.id))
    row = revoke_permission(
        db, user_id=target.id, permission_key=permission_key, revoked_by_user_id=admin.id
    )
    if row is not None and row.revoked_at is not None and permission_key in before:
        after = sorted(active_permission_keys_for_user(db, target.id))
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="permission.revoked",
            correlation_id=str(target.id),
            target_type="user",
            target_id=str(target.id),
            details={
                "permission": permission_key,
                "old_direct_permissions": before,
                "new_direct_permissions": after,
            },
            commit=False,
        )
        db.commit()
    return _effective_access_out(db, target)


# ---------------------------------------------------------------------------
# Audit retention (Phase 7 - policy + hot-path only)
#
# Read the retention config (security_audit.view), update it
# (access.manage + Portal-Administrator actor + no active View-As, audited as
# audit_retention.config_updated), and a READ-ONLY projection of how many
# audit rows are past their hot window per class. No archive/purge job runs
# yet and this system never performs a physical audit-row delete in this
# phase - see docs/operations/AUDIT_RETENTION.md.
# ---------------------------------------------------------------------------


_RETENTION_TRACKED_FIELDS = (
    "auth_hot_days", "admin_hot_days", "operational_hot_days",
    "auth_cold_days", "admin_cold_days", "operational_cold_days",
    "cold_enabled", "archive_destination",
)


def _retention_config_out(db: Session, cfg, settings: Settings) -> AuditRetentionConfigOut:
    label = None
    if cfg.updated_by_user_id:
        label = _actor_labels_by_id(db, {cfg.updated_by_user_id}).get(cfg.updated_by_user_id)
    return AuditRetentionConfigOut(
        auth_hot_days=cfg.auth_hot_days,
        admin_hot_days=cfg.admin_hot_days,
        operational_hot_days=cfg.operational_hot_days,
        auth_cold_days=cfg.auth_cold_days,
        admin_cold_days=cfg.admin_cold_days,
        operational_cold_days=cfg.operational_cold_days,
        cold_enabled=cfg.cold_enabled,
        archive_destination=cfg.archive_destination,
        job_enabled=bool(getattr(settings, "audit_retention_job_enabled", False)),
        archive_adapter_configured=bool(getattr(settings, "audit_archive_local_dir", "")),
        last_archived_at=cfg.last_archived_at,
        last_purged_at=cfg.last_purged_at,
        updated_by_label=label,
        updated_at=cfg.updated_at,
        last_reviewed_at=cfg.last_reviewed_at,
    )


@router.get("/audit-retention-config", response_model=AuditRetentionConfigOut)
def get_audit_retention_config(
    admin: User = Depends(require_permission("security_audit.view")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuditRetentionConfigOut:
    return _retention_config_out(db, get_or_create_retention_config(db), settings)


@router.put("/audit-retention-config", response_model=AuditRetentionConfigOut)
def update_audit_retention_config(
    payload: UpdateAuditRetentionConfigRequest,
    admin: User = Depends(require_permission("access.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> AuditRetentionConfigOut:
    _require_actor_is_portal_administrator(db, admin)
    cfg = get_or_create_retention_config(db)
    before = {f: getattr(cfg, f) for f in _RETENTION_TRACKED_FIELDS}
    changes = payload.model_dump(exclude_none=True)
    if not changes:
        return _retention_config_out(db, cfg, settings)
    for field, value in changes.items():
        setattr(cfg, field, value)
    cfg.updated_by_user_id = admin.id
    cfg.last_reviewed_at = datetime.now(UTC)
    after = {f: getattr(cfg, f) for f in _RETENTION_TRACKED_FIELDS}
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="audit_retention.config_updated",
        correlation_id="audit_retention_config",
        target_type="audit_retention_config",
        target_id="singleton",
        details={"before": before, "after": after},
        commit=False,
    )
    db.commit()
    db.refresh(cfg)
    return _retention_config_out(db, cfg, settings)


@router.get("/audit-retention-projection")
def get_audit_retention_projection(
    admin: User = Depends(require_permission("security_audit.view")),
    db: Session = Depends(get_db),
) -> dict:
    """Read-only: rows past their hot window per class. Never mutates or deletes anything."""
    return plan_retention_sweep(db).as_dict()


@router.post("/audit-retention/run")
def run_audit_retention_job(
    payload: RetentionJobRunRequest,
    admin: User = Depends(require_permission("security_audit.view")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> dict:
    """
    Manually trigger the archive+verify+purge job. `dry_run: true` (default)
    reports what WOULD be archived/purged and touches nothing. A live run
    additionally requires Portal Administrator, AUDIT_RETENTION_JOB_ENABLED,
    `cold_enabled` on the config, and a configured archive adapter - and only
    purges rows this run archived AND verified AND that are free of any active
    hold.
    """
    if not payload.dry_run:
        _require_actor_is_portal_administrator(db, admin)
    result = run_retention_job(
        db, settings=settings, actor_user_id=admin.id,
        dry_run=payload.dry_run, batch_limit=payload.batch_limit,
    )
    return result.as_dict()


def _audit_hold_out(db: Session, rows: list[AuditHold]) -> list[AuditHoldOut]:
    ids = {r.placed_by_user_id for r in rows if r.placed_by_user_id} | {
        r.released_by_user_id for r in rows if r.released_by_user_id
    }
    labels = _actor_labels_by_id(db, ids) if ids else {}
    return [
        AuditHoldOut(
            id=r.id,
            scope_kind=r.scope_kind,
            scope_value=r.scope_value,
            reason=r.reason,
            placed_by_label=labels.get(r.placed_by_user_id) if r.placed_by_user_id else None,
            placed_at=r.placed_at,
            released_by_label=labels.get(r.released_by_user_id) if r.released_by_user_id else None,
            released_at=r.released_at,
            active=r.released_at is None,
        )
        for r in rows
    ]


@router.get("/audit-holds", response_model=list[AuditHoldOut])
def list_audit_holds(
    include_released: bool = Query(default=True),
    admin: User = Depends(require_permission("security_audit.view")),
    db: Session = Depends(get_db),
) -> list[AuditHoldOut]:
    q = db.query(AuditHold)
    if not include_released:
        q = q.filter(AuditHold.released_at.is_(None))
    return _audit_hold_out(db, q.order_by(AuditHold.placed_at.desc()).all())


@router.post("/audit-holds", response_model=AuditHoldOut, status_code=status.HTTP_201_CREATED)
def create_audit_hold(
    payload: CreateAuditHoldRequest,
    admin: User = Depends(require_permission("security_audit.view")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> AuditHoldOut:
    _require_actor_is_portal_administrator(db, admin)
    if payload.scope_kind not in HOLD_SCOPE_KINDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"scope_kind must be one of {sorted(HOLD_SCOPE_KINDS)}",
        )
    if payload.scope_kind != "all" and not payload.scope_value.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="scope_value is required unless scope_kind is 'all'",
        )
    hold = AuditHold(
        scope_kind=payload.scope_kind,
        scope_value=payload.scope_value.strip(),
        reason=payload.reason,
        placed_by_user_id=admin.id,
        placed_at=datetime.now(UTC),
    )
    db.add(hold)
    db.flush()
    record_audit_event(
        db, actor_user_id=admin.id, action="audit_hold.placed",
        correlation_id=str(hold.id), target_type="audit_hold", target_id=str(hold.id),
        details={"scope_kind": hold.scope_kind, "scope_value": hold.scope_value, "reason": hold.reason},
        commit=False,
    )
    db.commit()
    db.refresh(hold)
    return _audit_hold_out(db, [hold])[0]


@router.delete("/audit-holds/{hold_id}", response_model=AuditHoldOut)
def release_audit_hold(
    hold_id: uuid.UUID,
    admin: User = Depends(require_permission("security_audit.view")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> AuditHoldOut:
    _require_actor_is_portal_administrator(db, admin)
    hold = db.query(AuditHold).filter(AuditHold.id == hold_id).first()
    if not hold:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hold not found")
    if hold.released_at is None:
        hold.released_at = datetime.now(UTC)
        hold.released_by_user_id = admin.id
        record_audit_event(
            db, actor_user_id=admin.id, action="audit_hold.released",
            correlation_id=str(hold.id), target_type="audit_hold", target_id=str(hold.id),
            details={"scope_kind": hold.scope_kind, "scope_value": hold.scope_value},
            commit=False,
        )
        db.commit()
        db.refresh(hold)
    return _audit_hold_out(db, [hold])[0]


@router.get("/clients", response_model=list[AdminClientOut])
def list_clients(
    response: Response,
    q: str | None = Query(default=None, description="Case-insensitive substring of the client name"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    admin: User = Depends(require_permission("access.manage")),
    db: Session = Depends(get_db),
) -> list[AdminClientOut]:
    query = db.query(Client)
    if q:
        query = query.filter(func.lower(Client.name).like(f"%{q.strip().lower()}%"))
    query = query.order_by(Client.name, Client.id)
    offset_page = resolve_offset_page(page, page_size)
    if offset_page is not None:
        set_offset_headers(response, total=query.order_by(None).count(), page=offset_page)
        clients = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        clients = query.all()
    return [
        AdminClientOut(
            id=c.id,
            name=c.name,
            is_active=c.is_active,
            is_internal_bench=c.is_internal_bench,
            classification=c.classification,
        )
        for c in clients
    ]


@router.get("/clients/lookup", response_model=list[ClientLookupOut])
def list_client_lookup(
    q: str | None = Query(default=None, description="Case-insensitive substring of the client name"),
    admin: User = Depends(
        require_any_permission(
            "access.manage", "team_assignments.manage",
            "preassignments.view", "preassignments.manage",
            "access_relationships.view", "access_relationships.manage",
            "team_assignments.view",
        )
    ),
    db: Session = Depends(get_db),
) -> list[ClientLookupOut]:
    """
    Minimal, active-only client projection for the Preassignments and
    Relationships Client fields - reachable by team_assignments.manage,
    preassignments.*, or access_relationships.* alone (v2.5.0) so none of
    those narrower personas ever needs the full Access & Relationships
    surface, which GET /clients and its admin-only fields are reserved for,
    just to pick a client here.
    """
    query = db.query(Client).filter(Client.is_active == true())
    if q:
        query = query.filter(func.lower(Client.name).like(f"%{q.strip().lower()}%"))
    query = query.order_by(Client.name, Client.id)
    return [ClientLookupOut(id=c.id, name=c.name, is_active=c.is_active) for c in query.all()]


@router.get("/employees", response_model=list[AdminEmployeeOut])
def list_employees(
    response: Response,
    q: str | None = Query(default=None, description="Case-insensitive substring of name / employee number"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    admin: User = Depends(
        require_any_permission("access.manage", "team_assignments.manage", "team_assignments.view")
    ),
    db: Session = Depends(get_db),
) -> list[AdminEmployeeOut]:
    """
    Global employee list for admin use (picking a team member/BP target) -
    not scope-filtered (every client is visible to an admin picker), but
    IS active-status-filtered: the portal is active-team-member-only end
    to end, so an admin must never be able to select/assign an inactive
    person through this or any picker built on it (team assignment, BP
    assignment, preassignment matching).
    """
    admin_scope = Scope(user_id=admin.id, is_portal_admin=True)
    query = db.query(Employee).filter(
        (Employee.status == ACTIVE_STATUS_CANONICAL)
        | (Employee.employment_lifecycle_state == FUTURE_STARTER)
    )
    hidden = _management_hidden_employee_ids(db, admin)
    if hidden:
        query = query.filter(Employee.id.notin_(hidden))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(Employee.display_name).like(like),
                func.lower(Employee.first_name).like(like),
                func.lower(Employee.last_name).like(like),
                func.lower(Employee.preferred_name).like(like),
                func.lower(Employee.employee_number).like(like),
            )
        )
    query = query.order_by(Employee.display_name, Employee.id)
    offset_page = resolve_offset_page(page, page_size)
    if offset_page is not None:
        set_offset_headers(response, total=query.order_by(None).count(), page=offset_page)
        employees = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        employees = query.all()
    # Batched the same way /staff's list endpoint was (see
    # visible_client_relationships_for_employees's own docstring) - this
    # used to call current_client_for_employee (and, underneath it,
    # visible_client_relationships_for_employee) once per employee, an
    # N+1 that measured at 3.3s for ~330 employees in live Azure Dev
    # testing. One batched query, then take each employee's first
    # (alphabetically-by-client-name) relationship as the "primary" -
    # exactly what current_client_for_employee already did per-employee.
    relationships_by_employee = visible_client_relationships_for_employees(
        db, admin_scope, {e.id for e in employees}
    )
    out = []
    for e in employees:
        rels = relationships_by_employee.get(e.id, [])
        if rels:
            client_id, client_name, is_bench, classification, _assignment_id = rels[0]
        else:
            client_id, client_name, is_bench, classification = None, None, False, "external"
        out.append(
            AdminEmployeeOut(
                id=e.id,
                display_name=resolve_display_name(
                    e.preferred_name, e.display_name, e.first_name, e.last_name, e.work_email
                ),
                first_name=e.first_name,
                last_name=e.last_name,
                preferred_name=e.preferred_name,
                employee_number=e.employee_number,
                bamboo_employee_id=e.bamboo_employee_id,
                job_title=e.job_title, status=e.status, client_id=client_id, client_name=client_name,
                is_internal_bench=is_bench, classification=classification,
                employment_lifecycle_state=e.employment_lifecycle_state, hire_date=e.hire_date,
            )
        )
    return out


_RELATIONSHIP_SORT_COLUMNS: dict[str, object] = {
    "user_email": User.email,
    "client_name": Client.name,
    "assignment_type": UserClientAssignment.assignment_type,
    "status": UserClientAssignment.status,
}


@router.get("/relationships", response_model=list[RelationshipOut])
def list_relationships(
    response: Response,
    q: str | None = Query(default=None, description="Case-insensitive substring of user email / client name"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    sort: str | None = Query(default=None, description=f"One of {sorted(_RELATIONSHIP_SORT_COLUMNS)}"),
    dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    status_filter: str | None = Query(default=None, alias="status"),
    assignment_type: str | None = Query(default=None),
    source: str | None = Query(default=None),
    admin: User = Depends(
        # team_assignments.manage added alongside the access_relationships.*
        # permissions (not merely a frontend-only fix - see
        # apps/web/components/AdminView.tsx's `relationships` loader
        # comment): a Team-Assignments-only administrator must be able to
        # see which TEAM_SCOPED Client Manager relationships exist so the
        # Team Assignments manager/client dropdown can populate when that
        # tab is opened directly, exactly the same reasoning that already
        # granted team_assignments.manage read access to the narrower
        # /admin/clients/lookup endpoint above.
        require_any_permission(
            "access.manage",
            "access_relationships.view",
            "access_relationships.manage",
            "team_assignments.manage",
            "team_assignments.view",
        )
    ),
    db: Session = Depends(get_db),
) -> list[RelationshipOut]:
    query = (
        db.query(UserClientAssignment, User.email, Client.name)
        .join(User, User.id == UserClientAssignment.user_id)
        .join(Client, Client.id == UserClientAssignment.client_id)
    )
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(
            or_(func.lower(User.email).like(like), func.lower(Client.name).like(like))
        )
    if status_filter:
        query = query.filter(UserClientAssignment.status == status_filter)
    if assignment_type:
        query = query.filter(UserClientAssignment.assignment_type == assignment_type)
    if source:
        query = query.filter(UserClientAssignment.source == source)
    sort_col = _RELATIONSHIP_SORT_COLUMNS.get(sort or "")
    if sort_col is not None:
        query = query.order_by(
            sort_col.desc() if dir == "desc" else sort_col.asc(), UserClientAssignment.id
        )
    else:
        query = query.order_by(UserClientAssignment.status, User.email, UserClientAssignment.id)
    offset_page = resolve_offset_page(page, page_size)
    if offset_page is not None:
        set_offset_headers(response, total=query.order_by(None).count(), page=offset_page)
        rows = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        rows = query.all()
    return [
        RelationshipOut(
            id=assignment.id,
            user_id=assignment.user_id,
            user_email=user_email,
            client_id=assignment.client_id,
            client_name=client_name,
            assignment_type=assignment.assignment_type,
            manager_scope=assignment.manager_scope,
            status=assignment.status,
            revoked_at=assignment.revoked_at,
            source=assignment.source,
        )
        for assignment, user_email, client_name in rows
    ]


def _relationship_out(db: Session, assignment) -> RelationshipOut:
    """
    The full Relationships-table row shape for a single assignment - the
    mutation endpoints return this (not the thinner UserClientAssignmentOut)
    so the console can splice the returned row straight into its list without
    a follow-up refetch. RelationshipOut is a superset of
    UserClientAssignmentOut, so existing consumers are unaffected.
    """
    user_email = db.query(User.email).filter(User.id == assignment.user_id).scalar() or ""
    client_name = db.query(Client.name).filter(Client.id == assignment.client_id).scalar() or ""
    return RelationshipOut(
        id=assignment.id,
        user_id=assignment.user_id,
        user_email=user_email,
        client_id=assignment.client_id,
        client_name=client_name,
        assignment_type=assignment.assignment_type,
        manager_scope=assignment.manager_scope,
        status=assignment.status,
        revoked_at=assignment.revoked_at,
        source=assignment.source,
    )


@router.post(
    "/user-client-assignments", response_model=RelationshipOut, status_code=status.HTTP_201_CREATED
)
def create_user_client_assignment(
    payload: GrantUserClientAssignmentRequest,
    admin: User = Depends(require_any_permission("access.manage", "access_relationships.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> RelationshipOut:
    assignment, created = grant_client_assignment(
        db,
        user_id=payload.user_id,
        client_id=payload.client_id,
        assignment_type=payload.assignment_type,
        manager_scope=payload.manager_scope,
        granted_by_user_id=admin.id,
    )
    if created:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="user_client_assignment.grant",
            correlation_id=str(assignment.id),
            target_type="user_client_assignment",
            target_id=str(assignment.id),
            details={"assignment_type": assignment.assignment_type},
        )
    return _relationship_out(db, assignment)


@router.patch("/user-client-assignments/{assignment_id}", response_model=RelationshipOut)
def patch_user_client_assignment(
    assignment_id: uuid.UUID,
    payload: PatchUserClientAssignmentRequest,
    admin: User = Depends(require_any_permission("access.manage", "access_relationships.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> RelationshipOut:
    if payload.status != STATUS_REVOKED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Only status={STATUS_REVOKED!r} is supported"
        )

    assignment = revoke_client_assignment(db, assignment_id=assignment_id, revoked_by_user_id=admin.id)
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Relationship not found")

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="user_client_assignment.revoke",
        correlation_id=str(assignment.id),
        target_type="user_client_assignment",
        target_id=str(assignment.id),
    )
    return _relationship_out(db, assignment)


_MEA_SORT_COLUMNS: dict[str, object] = {
    "manager_email": User.email,
    "employee_display_name": Employee.display_name,
    "status": ManagerEmployeeAssignment.status,
    "created_at": ManagerEmployeeAssignment.created_at,
}


@router.get("/manager-employee-assignments", response_model=list[ManagerEmployeeAssignmentOut])
def list_manager_employee_assignments(
    response: Response,
    q: str | None = Query(default=None, description="Substring of manager email / employee name"),
    status_filter: str | None = Query(default=None, alias="status"),
    user_client_assignment_id: uuid.UUID | None = Query(default=None),
    sort: str | None = Query(default=None, description=f"One of {sorted(_MEA_SORT_COLUMNS)}"),
    dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "access.manage", "team_assignments.view")
    ),
    db: Session = Depends(get_db),
) -> list[ManagerEmployeeAssignmentOut]:
    """
    The team-member roster for every TEAM_SCOPED Client Manager
    relationship - the server-driven list the Team Assignments tab was
    missing (it previously had only an add form). Manager email / client
    name / employee display name are joined once (never N+1).
    """
    query = (
        db.query(ManagerEmployeeAssignment, User.email, Client.name, Employee.display_name)
        .join(UserClientAssignment, UserClientAssignment.id == ManagerEmployeeAssignment.user_client_assignment_id)
        .join(User, User.id == UserClientAssignment.user_id)
        .join(Client, Client.id == UserClientAssignment.client_id)
        .join(Employee, Employee.id == ManagerEmployeeAssignment.employee_id)
    )
    hidden = _management_hidden_employee_ids(db, admin)
    if hidden:
        # v2.28.0 (CP-02): Back of House team members never listed.
        query = query.filter(ManagerEmployeeAssignment.employee_id.notin_(hidden))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(
            or_(func.lower(User.email).like(like), func.lower(Employee.display_name).like(like))
        )
    if status_filter:
        query = query.filter(ManagerEmployeeAssignment.status == status_filter)
    if user_client_assignment_id:
        query = query.filter(
            ManagerEmployeeAssignment.user_client_assignment_id == user_client_assignment_id
        )
    sort_col = _MEA_SORT_COLUMNS.get(sort or "")
    if sort_col is not None:
        query = query.order_by(
            sort_col.desc() if dir == "desc" else sort_col.asc(), ManagerEmployeeAssignment.id
        )
    else:
        query = query.order_by(
            ManagerEmployeeAssignment.status, User.email, ManagerEmployeeAssignment.id
        )
    offset_page = resolve_offset_page(page, page_size)
    if offset_page is not None:
        set_offset_headers(response, total=query.order_by(None).count(), page=offset_page)
        rows = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        rows = query.all()
    return [
        ManagerEmployeeAssignmentOut(
            id=mea.id,
            user_client_assignment_id=mea.user_client_assignment_id,
            employee_id=mea.employee_id,
            status=mea.status,
            source=mea.source,
            manager_email=manager_email,
            client_name=client_name,
            employee_display_name=employee_display_name,
            revoked_at=mea.revoked_at,
            created_at=mea.created_at,
        )
        for mea, manager_email, client_name, employee_display_name in rows
    ]


@router.post(
    "/manager-employee-assignments",
    response_model=ManagerEmployeeAssignmentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_manager_employee_assignment(
    payload: AddTeamMemberRequest,
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "team_assignments.manage_assignments")
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> ManagerEmployeeAssignmentOut:
    if payload.employee_id in _management_hidden_employee_ids(db, admin):
        # Same response as an unknown employee - never confirms existence.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    try:
        row, created = add_team_member(
            db, user_client_assignment_id=payload.user_client_assignment_id, employee_id=payload.employee_id
        )
    except SameClientValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if created:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="manager_employee_assignment.grant",
            correlation_id=str(row.id),
            target_type="manager_employee_assignment",
            target_id=str(row.id),
            details={
                "user_client_assignment_id": str(row.user_client_assignment_id),
                "employee_id": str(row.employee_id),
                "previous_state": "absent",
                "resulting_state": "active",
            },
        )
    return ManagerEmployeeAssignmentOut(
        id=row.id, user_client_assignment_id=row.user_client_assignment_id,
        employee_id=row.employee_id, status=row.status, source=row.source,
    )


@router.patch("/manager-employee-assignments/{assignment_id}", response_model=ManagerEmployeeAssignmentOut)
def patch_manager_employee_assignment(
    assignment_id: uuid.UUID,
    payload: PatchUserClientAssignmentRequest,
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "team_assignments.manage_assignments")
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> ManagerEmployeeAssignmentOut:
    if payload.status != STATUS_REVOKED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Only status={STATUS_REVOKED!r} is supported"
        )

    # v2.28.0 (CP-02): an assignment for a Back of House employee the caller
    # may not see is "not found" - checked BEFORE the revoke, so a guessed id
    # can neither mutate nor confirm the record.
    target = db.get(ManagerEmployeeAssignment, assignment_id)
    if target is not None and target.employee_id in _management_hidden_employee_ids(db, admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member assignment not found")
    row = revoke_team_member(db, assignment_id=assignment_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member assignment not found")

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="manager_employee_assignment.revoke",
        correlation_id=str(row.id),
        target_type="manager_employee_assignment",
        target_id=str(row.id),
        details={
            "user_client_assignment_id": str(row.user_client_assignment_id),
            "employee_id": str(row.employee_id),
            "previous_state": "active",
            "resulting_state": "removed",
        },
    )
    return ManagerEmployeeAssignmentOut(
        id=row.id, user_client_assignment_id=row.user_client_assignment_id,
        employee_id=row.employee_id, status=row.status, source=row.source,
    )


@router.get(
    "/manager-employee-assignments/{user_client_assignment_id}/effective-team",
    response_model=list[EffectiveTeamMemberOut],
)
def get_effective_team(
    user_client_assignment_id: uuid.UUID,
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "access.manage", "team_assignments.view")
    ),
    db: Session = Depends(get_db),
) -> list[EffectiveTeamMemberOut]:
    """
    BambooHR Team Defaults with Portal Add/Hide Overrides (v2.7.0). The
    full roster - BambooHR default UNION portal-added, including currently
    hidden members so the admin can restore them - for exactly one
    Team-scoped Client Manager relationship. Centralizes the same
    union/subtraction arithmetic app/services/scope.py uses for real
    employee visibility, so this view and Assigned Team/Leave never
    disagree.
    """
    try:
        members = list_effective_team(db, user_client_assignment_id=user_client_assignment_id)
    except NotTeamScopedError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    hidden = _management_hidden_employee_ids(db, admin)
    members = [m for m in members if m.employee_id not in hidden]

    if not members:
        return []
    employee_rows = {
        row.id: row
        for row in db.query(Employee).filter(Employee.id.in_([m.employee_id for m in members])).all()
    }
    names = {
        eid: resolve_display_name(row.preferred_name, row.display_name, row.first_name, row.last_name)
        for eid, row in employee_rows.items()
    }
    return [
        EffectiveTeamMemberOut(
            employee_id=m.employee_id,
            employee_display_name=names.get(m.employee_id, ""),
            in_bamboo=m.in_bamboo,
            portal_added=m.portal_added,
            portal_added_assignment_id=m.portal_added_assignment_id,
            hidden=m.hidden,
            exclusion_id=m.exclusion_id,
            effective_visible=m.effective_visible,
            source_label=m.source_label,
            # Same has_photo derivation as staff.py/leave.py (v2.9.0) - lets
            # Effective Team reuse the existing Assigned Team/Microsoft
            # Graph photo-proxy avatar mechanism without a second,
            # inconsistent avatar system.
            has_photo=bool(employee_rows[m.employee_id].photo_url) if m.employee_id in employee_rows else False,
        )
        for m in members
    ]


@router.post(
    "/manager-employee-assignments/{user_client_assignment_id}/hide",
    response_model=TeamMemberExclusionOut,
    status_code=status.HTTP_201_CREATED,
)
def hide_effective_team_member(
    user_client_assignment_id: uuid.UUID,
    payload: HideTeamMemberRequest,
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "team_assignments.manage_exclusions")
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> TeamMemberExclusionOut:
    """
    Hides a BambooHR-derived (or BambooHR + portal-added, i.e. dual-source)
    employee from exactly one Team-scoped Client Manager's portal view.
    Never writes to BambooHR, never affects any other manager/client
    relationship, and is fully reversible via the restore endpoint below.

    Hide is REJECTED (400) for a portal-only member - there is no BambooHR
    relationship for an exclusion to act on; that member must be removed
    via the existing ManagerEmployeeAssignment removal endpoint instead
    (PATCH /manager-employee-assignments/{id} status=REVOKED). Enforced
    here server-side regardless of what the frontend offers.
    """
    if payload.employee_id in _management_hidden_employee_ids(db, admin):
        # v2.28.0 (CP-02): indistinguishable from an unknown employee.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    try:
        row, created = hide_team_member(
            db,
            user_client_assignment_id=user_client_assignment_id,
            employee_id=payload.employee_id,
            actor_user_id=admin.id,
            reason=payload.reason,
        )
    except NotTeamScopedError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except (
        TeamOverrideCrossClientValidationError,
        TeamOverrideInactiveEmployeeError,
        TeamOverrideInactiveClientError,
        PortalOnlyMemberError,
    ) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if created:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="team_member_exclusion.hide",
            correlation_id=str(row.id),
            target_type="team_member_exclusion",
            target_id=str(row.id),
            details={
                "user_client_assignment_id": str(user_client_assignment_id),
                "employee_id": str(payload.employee_id),
                "previous_state": "visible",
                "resulting_state": "hidden",
                "reason": payload.reason,
            },
        )
    return TeamMemberExclusionOut(
        id=row.id,
        user_client_assignment_id=row.user_client_assignment_id,
        employee_id=row.employee_id,
        status=row.status,
        reason=row.reason,
        created_at=row.created_at,
        restored_at=row.restored_at,
    )


@router.post(
    "/manager-employee-assignments/{user_client_assignment_id}/restore",
    response_model=TeamMemberExclusionOut,
)
def restore_effective_team_member(
    user_client_assignment_id: uuid.UUID,
    payload: RestoreTeamMemberRequest,
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "team_assignments.manage_exclusions")
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> TeamMemberExclusionOut:
    """
    Restores a previously hidden employee: removes the exclusion and hands
    control back to the normal effective-scope calculation (BambooHR
    default, or BambooHR + Portal added, applies again automatically).
    Never creates a new BambooHR relationship - restoring only ever
    reverses a portal-only exclusion.
    """
    if payload.employee_id in _management_hidden_employee_ids(db, admin):
        # v2.28.0 (CP-02): indistinguishable from an unknown employee.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    existing = (
        db.query(TeamMemberExclusion)
        .filter(
            TeamMemberExclusion.user_client_assignment_id == user_client_assignment_id,
            TeamMemberExclusion.employee_id == payload.employee_id,
        )
        .first()
    )
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No hide override found for this employee"
        )

    was_active = existing.status == EXCLUSION_STATUS_ACTIVE
    row = restore_team_member(db, exclusion_id=existing.id, actor_user_id=admin.id)

    if was_active:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="team_member_exclusion.restore",
            correlation_id=str(row.id),
            target_type="team_member_exclusion",
            target_id=str(row.id),
            details={
                "user_client_assignment_id": str(user_client_assignment_id),
                "employee_id": str(payload.employee_id),
                "previous_state": "hidden",
                "resulting_state": "visible",
            },
        )
    return TeamMemberExclusionOut(
        id=row.id,
        user_client_assignment_id=row.user_client_assignment_id,
        employee_id=row.employee_id,
        status=row.status,
        reason=row.reason,
        created_at=row.created_at,
        restored_at=row.restored_at,
    )


def _actor_labels_by_id(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """One batched lookup (never N+1) resolving User.display_name, falling back to User.email when blank."""
    if not user_ids:
        return {}
    rows = db.query(User.id, User.display_name, User.email).filter(User.id.in_(user_ids)).all()
    return {row.id: (row.display_name or row.email) for row in rows}


_TARGET_TYPE_LABELS: dict[str, str] = {
    "derived_access_config": "Derived Access configuration",
    "derived_access_suppression": "Derived Access suppression",
    "manager_employee_assignment": "Team assignment",
    "team_member_exclusion": "Team member override",
    "portal_preassignment": "Pending access assignment",
    "portal_announcement": "Announcement",
    "client_document": "Client document",
    "merchandise_request": "Merchandise request",
    "sync_run": "BambooHR sync run",
    "user_client_assignment": "Client assignment",
    "system": "System",
}


_RESTRICTED_EMPLOYEE_LABEL = "Restricted employee"
_RESTRICTED_VALUE = "restricted"


def _redact_audit_details(details, hidden_strs: set[str], *, target_restricted: bool = False):
    """
    v2.28.0 (CP-02): presentation-only redaction of one audit row's details
    for a caller who may not see Back of House staff. The stored row is never
    altered - this returns a redacted COPY. Any value equal to a hidden
    employee id becomes "restricted"; in any dict that referenced one (or at
    the top level when the row's target itself is restricted), name/email
    fields are replaced too so the person cannot be identified.
    """
    if not hidden_strs:
        return details

    def walk(value):
        if isinstance(value, str):
            return (_RESTRICTED_VALUE, True) if value in hidden_strs else (value, False)
        if isinstance(value, list):
            items = [walk(v) for v in value]
            return [v for v, _ in items], any(hit for _, hit in items)
        if isinstance(value, dict):
            out, hit_any = {}, False
            for k, v in value.items():
                out[k], hit = walk(v)
                hit_any = hit_any or hit
            return out, hit_any
        return value, False

    def scrub_identity(d: dict) -> dict:
        return {
            k: (_RESTRICTED_EMPLOYEE_LABEL if isinstance(v, str) and ("name" in k or "email" in k) else v)
            for k, v in d.items()
        }

    def redact(value, force: bool = False):
        if isinstance(value, dict):
            out, hit = walk(value)
            out = {k: redact(v) if isinstance(v, dict | list) else v for k, v in out.items()}
            return scrub_identity(out) if (hit or force) else out
        if isinstance(value, list):
            return [redact(v) if isinstance(v, dict | list) else walk(v)[0] for v in value]
        return walk(value)[0]

    return redact(details, force=target_restricted)


def _resolve_target_labels(
    db: Session, pairs: set[tuple[str, str]], hidden: set[uuid.UUID] | None = None
) -> dict[tuple[str, str], str]:
    """
    One batched set of lookups (never N+1, one query per entity kind
    present in `pairs` rather than per row) resolving each audit/timeline
    row's (target_type, target_id) into a human-readable label - "Aslam
    Marikkar (aslam.marikkar@dijitalteam.com)" instead of the raw
    "user:b1349cb7-...". Every entity kind record_audit_event actually
    writes as a target is covered; anything else - or a row whose target
    has since been deleted - is left for _target_label's fallback, which
    still never shows a bare unlabelled id.
    """
    labels: dict[tuple[str, str], str] = {}

    def _uuids_for(target_type: str) -> set[uuid.UUID]:
        ids: set[uuid.UUID] = set()
        for t, raw_id in pairs:
            if t == target_type and raw_id:
                try:
                    ids.add(uuid.UUID(raw_id))
                except (ValueError, TypeError):
                    pass
        return ids

    user_ids = _uuids_for("user")
    if user_ids:
        for row in db.query(User.id, User.display_name, User.email).filter(User.id.in_(user_ids)).all():
            name = row.display_name or row.email
            labels[("user", str(row.id))] = (
                f"{name} ({row.email})" if row.display_name and row.display_name != row.email else name
            )

    employee_ids = _uuids_for("employee")
    if employee_ids:
        for row in (
            db.query(
                Employee.id,
                Employee.preferred_name,
                Employee.display_name,
                Employee.first_name,
                Employee.last_name,
                Employee.work_email,
            )
            .filter(Employee.id.in_(employee_ids))
            .all()
        ):
            labels[("employee", str(row.id))] = (
                _RESTRICTED_EMPLOYEE_LABEL
                if hidden and row.id in hidden
                else resolve_display_name(
                    row.preferred_name, row.display_name, row.first_name, row.last_name, row.work_email
                )
            )

    uca_ids = _uuids_for("user_client_assignment")
    if uca_ids:
        rows = (
            db.query(UserClientAssignment.id, User.display_name, User.email, Client.name)
            .join(User, User.id == UserClientAssignment.user_id)
            .join(Client, Client.id == UserClientAssignment.client_id)
            .filter(UserClientAssignment.id.in_(uca_ids))
            .all()
        )
        for uca_id, display_name, email, client_name in rows:
            labels[("user_client_assignment", str(uca_id))] = f"{display_name or email} → {client_name}"

    mea_ids = _uuids_for("manager_employee_assignment")
    if mea_ids:
        rows = (
            db.query(
                ManagerEmployeeAssignment.id,
                Employee.id,
                Employee.preferred_name,
                Employee.display_name,
                Employee.first_name,
                Employee.last_name,
                Employee.work_email,
            )
            .join(Employee, Employee.id == ManagerEmployeeAssignment.employee_id)
            .filter(ManagerEmployeeAssignment.id.in_(mea_ids))
            .all()
        )
        for mea_id, emp_id, pref, disp, first, last, wemail in rows:
            labels[("manager_employee_assignment", str(mea_id))] = (
                _RESTRICTED_EMPLOYEE_LABEL
                if hidden and emp_id in hidden
                else resolve_display_name(pref, disp, first, last, wemail)
            )

    preassignment_ids = _uuids_for("portal_preassignment")
    if preassignment_ids:
        rows = (
            db.query(PortalPreassignment.id, PortalPreassignment.email, PortalPreassignment.intended_role)
            .filter(PortalPreassignment.id.in_(preassignment_ids))
            .all()
        )
        for pid, email, role in rows:
            labels[("portal_preassignment", str(pid))] = f"{email} ({role})"

    announcement_ids = _uuids_for("portal_announcement")
    if announcement_ids:
        rows = (
            db.query(PortalAnnouncement.id, PortalAnnouncement.title)
            .filter(PortalAnnouncement.id.in_(announcement_ids))
            .all()
        )
        for aid, title in rows:
            labels[("portal_announcement", str(aid))] = title or "Untitled announcement"

    return labels


def _target_label(target_type: str, target_id: str, resolved: dict[tuple[str, str], str]) -> str | None:
    """
    The human-readable label for one audit/timeline row's target.
    Prefers a DB-resolved name (see _resolve_target_labels); falls back to
    a friendly type name + short id for anything unresolved, so the UI
    never shows a bare "target_type:uuid" string. Returns None only when
    there is no target at all.
    """
    if not target_type:
        return None
    label = resolved.get((target_type, target_id))
    if label:
        return label
    if target_type == "prospective_identity":
        # target_id IS the not-yet-provisioned email, not a UUID.
        return f"{target_id} (not yet signed in)" if target_id else "Prospective user"
    base = _TARGET_TYPE_LABELS.get(target_type, target_type.replace("_", " ").title())
    return f"{base} ({target_id[:8]})" if target_id else base


def _humanize_action_label(action: str) -> str:
    """Light generic humanization for any action not explicitly special-cased - not a full mapping table."""
    if action == "sync_run.trigger":
        return "BambooHR manual synchronization triggered"
    words = action.replace("_", " ").replace(".", " ").split()
    return " ".join(w.capitalize() for w in words) if words else action


@router.get("/audit-events", response_model=list[AuditEventOut])
def list_audit_events(
    response: Response,
    admin: User = Depends(require_permission("security_audit.view")),
    db: Session = Depends(get_db),
    limit: int = 100,
    cursor: str | None = Query(
        default=None,
        description="Opaque keyset cursor from a previous page's X-Next-Cursor header; "
        "when set, returns the next page after that row (created_at DESC, id DESC).",
    ),
) -> list[AuditEventOut]:
    keyset = decode_cursor(cursor)
    page_limit = clamp_keyset_limit(limit) if cursor is not None else min(limit, 500)
    query = db.query(AuditEvent)
    if keyset is not None:
        query = query.filter(keyset_predicate(AuditEvent.created_at, AuditEvent.id, keyset))
    # Deterministic (created_at DESC, id DESC) - the composite index
    # ix_audit_events_created_at_id (migration a1b2c3d4e5f6) serves this and
    # the keyset predicate above.
    rows = (
        query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(page_limit + 1)
        .all()
    )
    has_more = len(rows) > page_limit
    rows = rows[:page_limit]
    if has_more and rows:
        set_next_cursor_header(response, encode_cursor(rows[-1].created_at, rows[-1].id))
    actor_labels = _actor_labels_by_id(db, {r.actor_user_id for r in rows})
    hidden = _management_hidden_employee_ids(db, admin)
    hidden_strs = {str(h) for h in hidden}
    target_labels = _resolve_target_labels(db, {(r.target_type, r.target_id) for r in rows}, hidden)
    out: list[AuditEventOut] = []
    for r in rows:
        restricted = target_labels.get((r.target_type, r.target_id)) == _RESTRICTED_EMPLOYEE_LABEL
        out.append(
            AuditEventOut(
                id=r.id,
                actor_user_id=r.actor_user_id,
                actor_label=actor_labels.get(r.actor_user_id, "Unknown user"),
                action=r.action,
                action_label=_humanize_action_label(r.action),
                correlation_id=_RESTRICTED_VALUE if r.correlation_id in hidden_strs else r.correlation_id,
                target_type=r.target_type,
                target_id=_RESTRICTED_VALUE if restricted or r.target_id in hidden_strs else r.target_id,
                target_label=_target_label(r.target_type, r.target_id, target_labels),
                details=_redact_audit_details(r.details, hidden_strs, target_restricted=restricted),
                created_at=r.created_at,
            )
        )
    return out


def _audit_event_to_timeline_entry(
    r: AuditEvent, actor_label: str, target_label: str | None, hidden_strs: set[str] | None = None
) -> AuditTimelineEntryOut:
    """
    A real AuditEvent row, as-is - never duplicated with a synthesized
    entry for its own SyncRun (manual sync-run.trigger events are excluded
    from the scheduled-only SyncRun query below by construction).
    """
    is_sync_trigger = r.action == "sync_run.trigger"
    restricted = target_label == _RESTRICTED_EMPLOYEE_LABEL
    run_id = None
    if is_sync_trigger:
        try:
            run_id = uuid.UUID(r.target_id)
        except (ValueError, TypeError):
            run_id = None
    return AuditTimelineEntryOut(
        id=f"audit:{r.id}",
        timestamp=r.created_at,
        actor_type="user",
        actor_label=actor_label,
        action_label=_humanize_action_label(r.action),
        action=r.action,
        category=audit_action_category(r.action),
        source="manual" if is_sync_trigger else None,
        mode=r.details.get("mode") if is_sync_trigger else None,
        status=r.details.get("status") if is_sync_trigger else None,
        run_id=run_id,
        correlation_id=(
            _RESTRICTED_VALUE if hidden_strs and r.correlation_id in hidden_strs else r.correlation_id
        ),
        target_type=r.target_type,
        target_id=(
            _RESTRICTED_VALUE
            if restricted or (hidden_strs and r.target_id in hidden_strs)
            else r.target_id
        ),
        target_label=target_label,
        duration_seconds=None,
        details=_redact_audit_details(r.details, hidden_strs or set(), target_restricted=restricted),
    )


_SCHEDULER_ACTOR_LABEL = "System — BambooHR Scheduler"


def _scheduled_sync_run_to_timeline_entry(run: SyncRun) -> AuditTimelineEntryOut:
    """
    Exactly one synthesized entry per scheduled SyncRun row, never
    persisted anywhere - derived purely from the run's current state.
    Never called for a manual SyncRun (source == SOURCE_MANUAL); those
    are already represented by their real AuditEvent row from
    _audit_event_to_timeline_entry above.
    """
    target_label = _target_label("sync_run", str(run.id), {})
    if run.completed_at is None:
        return AuditTimelineEntryOut(
            id=f"sync:{run.id}",
            timestamp=run.started_at,
            actor_type="system",
            actor_label=_SCHEDULER_ACTOR_LABEL,
            action_label="BambooHR scheduled synchronization started",
            category="sync_operations",
            source="scheduled",
            mode=run.mode,
            status="RUNNING",
            run_id=run.id,
            correlation_id=run.correlation_id,
            target_type="sync_run",
            target_id=str(run.id),
            target_label=target_label,
            duration_seconds=None,
            details={},
        )

    duration_seconds = (run.completed_at - run.started_at).total_seconds()
    if run.status == "SUCCESS":
        return AuditTimelineEntryOut(
            id=f"sync:{run.id}",
            timestamp=run.completed_at,
            actor_type="system",
            actor_label=_SCHEDULER_ACTOR_LABEL,
            action_label="BambooHR scheduled synchronization completed",
            category="sync_operations",
            source="scheduled",
            mode=run.mode,
            status="SUCCESS",
            run_id=run.id,
            correlation_id=run.correlation_id,
            target_type="sync_run",
            target_id=str(run.id),
            target_label=target_label,
            duration_seconds=duration_seconds,
            details={},
        )

    # FAILED - v2.30.0: only the fixed display-safe summary is surfaced; the
    # stored text can hold raw SQL/constraint/database names.
    sanitized_error = (summarize_sync_error(run.sanitized_error) or "")[:300]
    return AuditTimelineEntryOut(
        id=f"sync:{run.id}",
        timestamp=run.completed_at,
        actor_type="system",
        actor_label=_SCHEDULER_ACTOR_LABEL,
        action_label="BambooHR scheduled synchronization failed",
        category="sync_operations",
        source="scheduled",
        mode=run.mode,
        status="FAILED",
        run_id=run.id,
        correlation_id=run.correlation_id,
        target_type="sync_run",
        target_id=str(run.id),
        target_label=target_label,
        duration_seconds=duration_seconds,
        details={"sanitized_error": sanitized_error} if sanitized_error else {},
    )


# Safety cap on the underlying per-source queries - NOT a pagination
# mechanism (page/page_size below is). At today's volume (tens to low
# hundreds of rows across every environment observed) this is thousands of
# times more headroom than actually needed; it exists only to bound a
# single request's memory/work if the table ever grows unexpectedly large,
# never to silently truncate a normal history the way the old bare
# `limit` parameter did.
_AUDIT_TIMELINE_QUERY_SAFETY_CAP = 5000


_AUDIT_TIMELINE_SORTS = ("timestamp", "action", "actor", "category")


def _audit_timeline_cursor_encode(entry: "AuditTimelineEntryOut") -> str:
    ts = entry.timestamp
    ts = ts.replace(tzinfo=None) if ts.tzinfo is not None else ts
    return base64.urlsafe_b64encode(f"{ts.isoformat()}|{entry.id}".encode()).decode("ascii")


def _audit_timeline_cursor_decode(raw: str) -> tuple[datetime, str]:
    try:
        decoded = base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8")
        ts_str, entry_id = decoded.split("|", 1)
        return datetime.fromisoformat(ts_str), entry_id
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed cursor") from exc


@router.get("/audit-timeline", response_model=AuditTimelineOut)
def list_audit_timeline(
    response: Response,
    admin: User = Depends(require_any_permission("operational_audit.view", "security_audit.view")),
    db: Session = Depends(get_db),
    category: str | None = Query(default=None, description="Filter to one UI category"),
    action: list[str] | None = Query(default=None, description="Exact-match action key(s)"),
    actor_user_id: uuid.UUID | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    q: str | None = Query(default=None, description="Matches action or actor name/email only"),
    sort: str = Query(default="timestamp", description=f"One of {_AUDIT_TIMELINE_SORTS}"),
    dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    cursor: str | None = Query(default=None, description="Keyset cursor (default timestamp/desc sort only)"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> AuditTimelineOut:
    """
    Read-only, derived, filtered, paginated merge of real AuditEvent rows
    and synthesized entries for scheduled-only SyncRun rows (source ==
    SOURCE_SCHEDULED - manual SyncRun rows are excluded here since they're
    already represented via their real AuditEvent row). Nothing is
    persisted by this endpoint - see AuditTimelineEntryOut's docstring.

    A caller with only operational_audit.view (never security_audit.view -
    e.g. Portal Operations Manager) sees the timeline FILTERED to
    audit_action_class(action) == "operational" (sync execution, scheduler
    health, verification and reconcile results only - see
    app/services/audit_classification.py; an unmapped action defaults to
    security, so a new audit action is invisible to this caller until a
    reviewer explicitly promotes it). Every synthesized scheduled-run entry
    is operational by construction (no PII), so it is never filtered out.
    A security_audit.view holder sees everything, unfiltered - today's
    behaviour, unchanged. This permission gate is applied FIRST and is
    completely independent of `category` (a presentational grouping, see
    app/services/audit_categories.py) - category never widens or narrows
    who can see a row, only how already-authorized rows are grouped.

    Filtering, sorting, and pagination all happen server-side over the
    FULL filtered+authorized set before slicing to `page`/`page_size`, so
    `total` and `category_counts` are always exact - never an artifact of
    an earlier hard-truncation the way the old bare `limit` param was.
    `category_counts` reflects every filter above except `category` itself
    (so switching category tabs doesn't change the other tabs' counts).
    """
    operational_only = not compute_permissions(db, admin).has("security_audit.view")

    audit_query = db.query(AuditEvent)
    if operational_only:
        audit_query = audit_query.filter(AuditEvent.action.in_(OPERATIONAL_AUDIT_ACTIONS))
    if action:
        audit_query = audit_query.filter(AuditEvent.action.in_(action))
    if actor_user_id is not None:
        audit_query = audit_query.filter(AuditEvent.actor_user_id == actor_user_id)
    if since is not None:
        audit_query = audit_query.filter(AuditEvent.created_at >= since)
    if until is not None:
        audit_query = audit_query.filter(AuditEvent.created_at <= until)
    if q:
        normalized_q = f"%{q.strip().lower()}%"
        audit_query = audit_query.outerjoin(User, User.id == AuditEvent.actor_user_id).filter(
            or_(
                func.lower(AuditEvent.action).like(normalized_q),
                func.lower(User.display_name).like(normalized_q),
                func.lower(User.email).like(normalized_q),
            )
        )
    audit_rows = (
        audit_query.order_by(AuditEvent.created_at.desc()).limit(_AUDIT_TIMELINE_QUERY_SAFETY_CAP).all()
    )

    # Synthesized scheduled-sync entries have no actor_user_id/action key of
    # their own, so an actor or exact-action filter can never match one -
    # excluded up front rather than silently mismatched.
    include_synthetic = actor_user_id is None and not action
    scheduled_runs: list[SyncRun] = []
    if include_synthetic:
        sync_query = db.query(SyncRun).filter(SyncRun.source == SOURCE_SCHEDULED)
        if since is not None:
            sync_query = sync_query.filter(SyncRun.started_at >= since)
        if until is not None:
            sync_query = sync_query.filter(SyncRun.started_at <= until)
        scheduled_runs = (
            sync_query.order_by(SyncRun.started_at.desc()).limit(_AUDIT_TIMELINE_QUERY_SAFETY_CAP).all()
        )

    actor_labels = _actor_labels_by_id(db, {r.actor_user_id for r in audit_rows})
    hidden = _management_hidden_employee_ids(db, admin)
    hidden_strs = {str(h) for h in hidden}
    target_labels = _resolve_target_labels(db, {(r.target_type, r.target_id) for r in audit_rows}, hidden)

    entries = [
        _audit_event_to_timeline_entry(
            r,
            actor_labels.get(r.actor_user_id, "Unknown user"),
            _target_label(r.target_type, r.target_id, target_labels),
            hidden_strs,
        )
        for r in audit_rows
    ]
    entries.extend(_scheduled_sync_run_to_timeline_entry(run) for run in scheduled_runs)

    if q and include_synthetic:
        normalized_q = q.strip().lower()
        entries = [
            e
            for e in entries
            if e.action is not None  # real rows already SQL-filtered above
            or normalized_q in e.actor_label.lower()
            or normalized_q in e.action_label.lower()
        ]

    # SQLite (used by tests, not the real Azure SQL backend) doesn't
    # round-trip tzinfo on DateTime(timezone=True) columns, so a
    # freshly-constructed-but-not-yet-reloaded object can carry an aware
    # datetime while one fetched straight from the DB is naive. Both
    # represent the same UTC clock value either way, so normalize to
    # naive for the sort comparison only - never mutates what's returned.
    def _ts_naive(entry: AuditTimelineEntryOut) -> datetime:
        ts = entry.timestamp
        return ts.replace(tzinfo=None) if ts.tzinfo is not None else ts

    # Deterministic total order. Column sorts always break ties on
    # (timestamp desc, id desc) so a page boundary is stable.
    sort = sort if sort in _AUDIT_TIMELINE_SORTS else "timestamp"
    if sort == "action":
        entries.sort(
            key=lambda e: ((e.action or e.action_label or "").lower(), _ts_naive(e), e.id),
            reverse=(dir == "desc"),
        )
    elif sort == "actor":
        entries.sort(key=lambda e: (e.actor_label.lower(), _ts_naive(e), e.id), reverse=(dir == "desc"))
    elif sort == "category":
        entries.sort(key=lambda e: (e.category, _ts_naive(e), e.id), reverse=(dir == "desc"))
    else:  # timestamp
        entries.sort(key=lambda e: (_ts_naive(e), e.id), reverse=(dir == "desc"))

    category_counts: dict[str, int] = {c: 0 for c in ALL_AUDIT_CATEGORIES}
    for e in entries:
        category_counts[e.category] = category_counts.get(e.category, 0) + 1

    if category:
        entries = [e for e in entries if e.category == category]

    total = len(entries)

    # Keyset paging is only meaningful for the default (timestamp, desc)
    # order - every other sort falls back to offset over the same exact,
    # fully-materialised set (bounded by the query safety cap).
    next_cursor: str | None = None
    keyset = sort == "timestamp" and dir == "desc" and cursor is not None
    if keyset:
        c_ts, c_id = _audit_timeline_cursor_decode(cursor)
        entries = [e for e in entries if (_ts_naive(e), e.id) < (c_ts, c_id)]
        page_entries = entries[:page_size]
        if len(entries) > page_size:
            next_cursor = _audit_timeline_cursor_encode(page_entries[-1])
    else:
        start = (page - 1) * page_size
        page_entries = entries[start : start + page_size]
        if sort == "timestamp" and dir == "desc" and page_entries and start + page_size < total:
            next_cursor = _audit_timeline_cursor_encode(page_entries[-1])

    if next_cursor:
        response.headers["X-Next-Cursor"] = next_cursor

    return AuditTimelineOut(
        entries=page_entries,
        total=total,
        page=page,
        page_size=page_size,
        category_counts=category_counts,
        next_cursor=next_cursor,
    )


# ---------------------------------------------------------------------------
# Portal preassignments (approved access intent before first Entra login)
# ---------------------------------------------------------------------------


def _audit_exclusion_invalidation(db: Session, *, admin_id: uuid.UUID, row) -> None:
    """
    Emits preassignment_team_exclusion.invalidated_by_scope_change for
    every exclusion the repository layer just system-revoked as a side
    effect of a client/role/scope change (see
    app/repositories/preassignments.py's `_exclusion_invalidation`
    transient attribute - never persisted, read-once-then-ignored). A
    no-op when nothing was invalidated.
    """
    info = getattr(row, "_exclusion_invalidation", None)
    if not info:
        return
    for employee_id in info["employee_ids"]:
        record_audit_event(
            db,
            actor_user_id=admin_id,
            action="preassignment_team_exclusion.invalidated_by_scope_change",
            correlation_id=str(row.id),
            target_type="preassignment_team_exclusion",
            target_id=str(row.id),
            details={
                "portal_preassignment_id": str(row.id),
                "employee_id": str(employee_id),
                "trigger": info["trigger"],
            },
        )


def _preassignment_out(db: Session, row, hidden: set[uuid.UUID] | None = None) -> PreassignmentOut:
    client_name = None
    if row.client_id_hint:
        try:
            client_row = db.query(Client).filter(Client.id == uuid.UUID(row.client_id_hint)).first()
            client_name = client_row.name if client_row else None
        except (ValueError, AttributeError):
            client_name = None
    team_members = []
    if row.intended_role == CLIENT_MANAGER:
        team_rows = list_team_members(db, row.id)
        if hidden:
            # v2.28.0 (CP-02): hidden Back of House team members are omitted.
            team_rows = [t for t in team_rows if t.employee_id not in hidden]
        if team_rows:
            employees_by_id = {
                e.id: e
                for e in db.query(Employee).filter(Employee.id.in_([t.employee_id for t in team_rows])).all()
            }
            team_members = [
                PreassignmentTeamMemberOut(
                    id=t.id,
                    employee_id=t.employee_id,
                    display_name=(
                        employees_by_id[t.employee_id].display_name if t.employee_id in employees_by_id else ""
                    ),
                    status=t.status,
                )
                for t in team_rows
            ]
    return PreassignmentOut(
        id=row.id, email=row.email, intended_role=row.intended_role,
        client_id_hint=row.client_id_hint, client_name=client_name, status=row.status,
        mode=row.mode, manager_scope=row.manager_scope, converted_at=row.converted_at,
        team_members=team_members,
    )


_PREASSIGNMENT_SORT_COLUMNS: dict[str, object] = {
    "email": PortalPreassignment.email,
    "intended_role": PortalPreassignment.intended_role,
    "status": PortalPreassignment.status,
    "created_at": PortalPreassignment.created_at,
}


@router.get("/preassignments", response_model=list[PreassignmentOut])
def list_preassignments_endpoint(
    response: Response,
    q: str | None = Query(default=None, description="Case-insensitive substring of the pre-assigned email"),
    status_filter: str | None = Query(default=None, alias="status", description="Exact status filter"),
    intended_role: str | None = Query(default=None, description="Exact intended_role filter"),
    sort: str | None = Query(default=None, description=f"One of {sorted(_PREASSIGNMENT_SORT_COLUMNS)}"),
    dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    admin: User = Depends(
        require_any_permission(
            "access.manage", "team_assignments.manage", "preassignments.view", "preassignments.manage"
        )
    ),
    db: Session = Depends(get_db),
) -> list[PreassignmentOut]:
    offset_page = resolve_offset_page(page, page_size)
    if offset_page is None and not q and not status_filter and not intended_role and not sort:
        # Unchanged historical behaviour (repo ordering preserved).
        hidden = _management_hidden_employee_ids(db, admin)
        return [_preassignment_out(db, r, hidden) for r in list_preassignments(db)]
    query = db.query(PortalPreassignment)
    if q:
        query = query.filter(func.lower(PortalPreassignment.email).like(f"%{q.strip().lower()}%"))
    if status_filter:
        query = query.filter(PortalPreassignment.status == status_filter)
    if intended_role:
        query = query.filter(PortalPreassignment.intended_role == intended_role)
    sort_col = _PREASSIGNMENT_SORT_COLUMNS.get(sort or "")
    if sort_col is not None:
        query = query.order_by(
            sort_col.desc() if dir == "desc" else sort_col.asc(), PortalPreassignment.id.desc()
        )
    else:
        query = query.order_by(PortalPreassignment.created_at.desc(), PortalPreassignment.id.desc())
    if offset_page is not None:
        set_offset_headers(response, total=query.order_by(None).count(), page=offset_page)
        rows = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        rows = query.all()
    hidden = _management_hidden_employee_ids(db, admin)
    return [_preassignment_out(db, r, hidden) for r in rows]


# DIJI_BP is deliberately excluded: a Business Partner relationship targets
# an employee, which PortalPreassignment has no field for. Business Partner
# access is now derived automatically from BambooHR Reports-To
# (app/services/derived_access.py) - it never needs a pre-assignment.
_VALID_PREASSIGNMENT_ROLES = (CLIENT_USER, CLIENT_MANAGER, DIJI_CS, PORTAL_ADMIN_ROLE)

# A pre-assignment for these two roles is meaningless without a real client -
# first login would otherwise silently grant no access at all (see
# provisioning._activate_preassignment). DIJI_CS/PORTAL_ADMIN keep the
# existing optional behaviour - neither is inherently client-scoped.
_CLIENT_MANDATORY_PREASSIGNMENT_ROLES = (CLIENT_USER, CLIENT_MANAGER)


@router.post("/preassignments", response_model=PreassignmentOut, status_code=status.HTTP_201_CREATED)
def create_preassignment_endpoint(
    payload: CreatePreassignmentRequest,
    admin: User = Depends(
        require_any_permission("access.manage", "team_assignments.manage", "preassignments.manage")
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> PreassignmentOut:
    if payload.intended_role not in _VALID_PREASSIGNMENT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"intended_role must be one of {_VALID_PREASSIGNMENT_ROLES}",
        )
    if payload.mode not in SUPPORTED_MODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"mode must be one of {SUPPORTED_MODES} (REPLACE/RESTRICT are reserved, not implemented)",
        )
    if payload.intended_role in _CLIENT_MANDATORY_PREASSIGNMENT_ROLES:
        if payload.client_id_hint is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A client is required for Client User and Client Manager pre-assignments.",
            )
        valid_client = (
            db.query(Client)
            .filter(Client.id == payload.client_id_hint, Client.is_active == true())
            .first()
        )
        if valid_client is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Select a valid, active client.",
            )
    try:
        row = create_preassignment(
            db,
            email=payload.email,
            intended_role=payload.intended_role,
            client_id_hint=payload.client_id_hint,
            mode=payload.mode,
            reopen=payload.reopen,
            manager_scope=payload.manager_scope,
            employee_ids=payload.employee_ids,
            actor_user_id=admin.id,
        )
    except PreassignmentAlreadyConvertedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PreassignmentValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": exc.code, "message": exc.message}
        ) from exc
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="preassignment.create",
        correlation_id=str(row.id),
        target_type="portal_preassignment",
        target_id=str(row.id),
        details={
            "email": row.email,
            "intended_role": row.intended_role,
            "mode": row.mode,
            "manager_scope": row.manager_scope,
            "team_member_count": len(payload.employee_ids),
        },
    )
    _audit_exclusion_invalidation(db, admin_id=admin.id, row=row)
    return _preassignment_out(db, row, _management_hidden_employee_ids(db, admin))


@router.patch("/preassignments/{preassignment_id}", response_model=PreassignmentOut)
def patch_preassignment_endpoint(
    preassignment_id: uuid.UUID,
    payload: PatchPreassignmentRequest,
    admin: User = Depends(
        require_any_permission("access.manage", "team_assignments.manage", "preassignments.manage")
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> PreassignmentOut:
    # PENDING is the explicit "reopen a CONVERTED intent" action - required
    # so an ordinary create can safely refuse to silently re-arm one.
    if payload.status not in (STATUS_APPROVED, STATUS_REJECTED, STATUS_PENDING):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be one of {STATUS_APPROVED!r}, {STATUS_REJECTED!r}, {STATUS_PENDING!r}",
        )
    row = update_preassignment_status(db, preassignment_id=preassignment_id, status=payload.status)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preassignment not found")

    action = (
        "preassignment.reopen"
        if payload.status == STATUS_PENDING
        else f"preassignment.{payload.status.lower()}"
    )
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action=action,
        correlation_id=str(row.id),
        target_type="portal_preassignment",
        target_id=str(row.id),
    )
    return _preassignment_out(db, row, _management_hidden_employee_ids(db, admin))


@router.get("/preassignments/eligible-employees", response_model=list[AdminEmployeeOut])
def list_preassignment_eligible_employees(
    client_id: uuid.UUID = Query(..., description="Only active employees currently associated with this client"),
    q: str | None = Query(default=None, description="Case-insensitive substring of name / employee number"),
    admin: User = Depends(
        require_any_permission(
            "access.manage",
            "team_assignments.manage",
            "preassignments.view",
            "preassignments.manage",
            "team_assignments.view",
            "team_assignments.manage_assignments",
        )
    ),
    db: Session = Depends(get_db),
) -> list[AdminEmployeeOut]:
    """
    Active-employee-of-this-client-only projection backing the Team-scoped
    pre-assignment multi-select (Required behaviour §3) - never exposes an
    employee from another client, and never an inactive one.
    """
    valid_client = db.query(Client).filter(Client.id == client_id, Client.is_active == true()).first()
    if valid_client is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Select a valid, active client.")

    query = (
        db.query(Employee)
        .join(EmployeeClientAssignment, EmployeeClientAssignment.employee_id == Employee.id)
        .filter(
            Employee.status == "Active",
            EmployeeClientAssignment.client_id == client_id,
            EmployeeClientAssignment.status == "CURRENT",
        )
    )
    hidden = _management_hidden_employee_ids(db, admin)
    if hidden:
        query = query.filter(Employee.id.notin_(hidden))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(Employee.display_name).like(like),
                func.lower(Employee.first_name).like(like),
                func.lower(Employee.last_name).like(like),
                func.lower(Employee.preferred_name).like(like),
                func.lower(Employee.employee_number).like(like),
            )
        )
    employees = query.order_by(Employee.display_name, Employee.id).all()
    return [
        AdminEmployeeOut(
            id=e.id,
            display_name=e.display_name,
            first_name=e.first_name,
            last_name=e.last_name,
            preferred_name=e.preferred_name,
            employee_number=e.employee_number,
            bamboo_employee_id=e.bamboo_employee_id,
            job_title=e.job_title,
            status=e.status,
            client_id=valid_client.id,
            client_name=valid_client.name,
            employment_lifecycle_state=e.employment_lifecycle_state,
            hire_date=e.hire_date,
        )
        for e in employees
    ]


@router.patch("/preassignments/{preassignment_id}/team", response_model=PreassignmentOut)
def patch_preassignment_team_endpoint(
    preassignment_id: uuid.UUID,
    payload: PatchPreassignmentTeamRequest,
    admin: User = Depends(
        require_any_permission(
            "access.manage",
            "team_assignments.manage",
            "preassignments.manage",
            "team_assignments.manage_assignments",
        )
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> PreassignmentOut:
    """
    Edits a PENDING/APPROVED Team-scoped (or Client-wide -> Team-scoped)
    Client Manager pre-assignment's scope and/or selected team before first
    login (Required behaviour §4/§7). Manage-only (never reachable with
    view-only preassignments.view) - enforced here, not just hidden in the
    frontend. Refuses a CONVERTED/REJECTED row (Required behaviour §7).
    """
    row = db.query(PortalPreassignment).filter(PortalPreassignment.id == preassignment_id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preassignment not found")
    if row.intended_role != CLIENT_MANAGER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only a Client Manager pre-assignment has a manager scope/team to edit.",
        )

    before_scope = row.manager_scope
    current_members = list_team_members(db, row.id)
    before_team_ids = sorted(str(t.employee_id) for t in current_members)
    # v2.28.0 (CP-02): an administrator who cannot see Back of House staff
    # can neither add one (indistinguishable from an unknown employee) nor
    # silently drop one they were never shown - hidden existing members are
    # carried over unchanged.
    hidden = _management_hidden_employee_ids(db, admin)
    employee_ids = list(payload.employee_ids)
    if hidden:
        if set(employee_ids) & hidden:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "employee_not_found", "message": "One or more employees were not found."},
            )
        employee_ids += [
            t.employee_id
            for t in current_members
            if t.employee_id in hidden and t.status == TEAM_MEMBER_STATUS_ACTIVE
        ]
    try:
        row = update_pending_team(
            db,
            preassignment=row,
            manager_scope=payload.manager_scope,
            employee_ids=employee_ids,
            actor_user_id=admin.id,
        )
    except PreassignmentNotEditableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except PreassignmentValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": exc.code, "message": exc.message}
        ) from exc

    after_team_ids = sorted(str(eid) for eid in employee_ids)
    added_employee_ids = sorted(set(after_team_ids) - set(before_team_ids))
    removed_employee_ids = sorted(set(before_team_ids) - set(after_team_ids))
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="preassignment.team_updated",
        correlation_id=str(row.id),
        target_type="portal_preassignment",
        target_id=str(row.id),
        details={
            "scope_before": before_scope,
            "scope_after": row.manager_scope,
            "team_count_before": len(before_team_ids),
            "team_count_after": len(after_team_ids),
            "added_employee_ids": added_employee_ids,
            "removed_employee_ids": removed_employee_ids,
        },
    )
    _audit_exclusion_invalidation(db, admin_id=admin.id, row=row)
    return _preassignment_out(db, row, _management_hidden_employee_ids(db, admin))


# ---------------------------------------------------------------------------
# Pre-login ("prospective") Team Visibility - hide/restore/effective-team
# (v2.10.0). Pre-login mirror of the manager-employee-assignments hide/
# restore/effective-team endpoints above, keyed to a portal_preassignment_id
# instead of a user_client_assignment_id - see
# app/repositories/preassignment_team_exclusions.py and the approved plan's
# Part 1a/§8 for the full API contract. Never requires sign-in, never
# fabricates a permanent relationship, never writes to BambooHR.
# ---------------------------------------------------------------------------


@router.get(
    "/preassignments/{preassignment_id}/effective-team",
    response_model=list[EffectiveTeamMemberOut],
)
def get_preassignment_effective_team(
    preassignment_id: uuid.UUID,
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "access.manage", "team_assignments.view")
    ),
    db: Session = Depends(get_db),
) -> list[EffectiveTeamMemberOut]:
    """
    The prospective full roster - BambooHR default UNION portal-selected,
    including currently hidden members - for exactly one pending
    TEAM_SCOPED CLIENT_MANAGER pre-assignment. Re-resolves the
    preassignment and its client server-side on every call; never trusts
    a frontend-supplied client/scope.
    """
    try:
        members = list_preassignment_effective_team(db, portal_preassignment_id=preassignment_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (PreassignmentExclusionNotEditableError, PreassignmentClientUnresolvedError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    hidden = _management_hidden_employee_ids(db, admin)
    members = [m for m in members if m.employee_id not in hidden]
    if not members:
        return []
    employee_rows = {
        row.id: row
        for row in db.query(Employee).filter(Employee.id.in_([m.employee_id for m in members])).all()
    }
    names = {
        eid: resolve_display_name(row.preferred_name, row.display_name, row.first_name, row.last_name)
        for eid, row in employee_rows.items()
    }
    return [
        EffectiveTeamMemberOut(
            employee_id=m.employee_id,
            employee_display_name=names.get(m.employee_id, ""),
            in_bamboo=m.in_bamboo,
            portal_added=m.portal_added,
            portal_added_assignment_id=m.portal_added_assignment_id,
            hidden=m.hidden,
            exclusion_id=m.exclusion_id,
            effective_visible=m.effective_visible,
            source_label=m.source_label,
            has_photo=bool(employee_rows[m.employee_id].photo_url) if m.employee_id in employee_rows else False,
        )
        for m in members
    ]


@router.post(
    "/preassignments/{preassignment_id}/hide",
    response_model=PreassignmentTeamExclusionOut,
    status_code=status.HTTP_201_CREATED,
)
def hide_preassignment_effective_team_member(
    preassignment_id: uuid.UUID,
    payload: HideTeamMemberRequest,
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "team_assignments.manage_exclusions")
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> PreassignmentTeamExclusionOut:
    """
    Hides a BambooHR-derived employee from exactly one pending TEAM_SCOPED
    CLIENT_MANAGER pre-assignment's prospective preview - the pre-login
    mirror of POST /manager-employee-assignments/{id}/hide. Never writes
    to BambooHR, never affects any other preassignment/relationship, fully
    reversible via the restore endpoint below. Rejected (400) for a
    preassignment that is not editable, has no resolvable client, or
    isn't TEAM_SCOPED CLIENT_MANAGER; rejected (400) for an employee who
    is not currently BambooHR-derived for this manager+client.
    """
    if payload.employee_id in _management_hidden_employee_ids(db, admin):
        # v2.28.0 (CP-02): indistinguishable from an unknown employee.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    try:
        row, created = hide_preassignment_team_member(
            db,
            portal_preassignment_id=preassignment_id,
            employee_id=payload.employee_id,
            actor_user_id=admin.id,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (
        PreassignmentExclusionNotEditableError,
        PreassignmentClientUnresolvedError,
        PreassignmentExclusionInactiveEmployeeError,
        NotProspectiveBambooDerivedError,
    ) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if created:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="preassignment_team_exclusion.hide",
            correlation_id=str(row.id),
            target_type="preassignment_team_exclusion",
            target_id=str(row.id),
            details={
                "portal_preassignment_id": str(preassignment_id),
                "employee_id": str(payload.employee_id),
                "previous_state": "visible",
                "resulting_state": "hidden",
                "reason": payload.reason,
            },
        )
    return PreassignmentTeamExclusionOut(
        id=row.id,
        portal_preassignment_id=row.portal_preassignment_id,
        employee_id=row.employee_id,
        status=row.status,
        reason=row.reason,
        created_at=row.created_at,
        restored_at=row.restored_at,
    )


@router.post(
    "/preassignments/{preassignment_id}/restore",
    response_model=PreassignmentTeamExclusionOut,
)
def restore_preassignment_effective_team_member(
    preassignment_id: uuid.UUID,
    payload: RestoreTeamMemberRequest,
    admin: User = Depends(
        require_any_permission("team_assignments.manage", "team_assignments.manage_exclusions")
    ),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> PreassignmentTeamExclusionOut:
    """
    Restores a previously pre-login-hidden employee - the pre-login mirror
    of POST /manager-employee-assignments/{id}/restore. Idempotent;
    restoring an already-restored (or never-hidden) pair is a 404 only
    when no row exists at all, otherwise a no-op success.
    """
    if payload.employee_id in _management_hidden_employee_ids(db, admin):
        # v2.28.0 (CP-02): indistinguishable from an unknown employee.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    existing = (
        db.query(PortalPreassignmentTeamExclusion)
        .filter(
            PortalPreassignmentTeamExclusion.portal_preassignment_id == preassignment_id,
            PortalPreassignmentTeamExclusion.employee_id == payload.employee_id,
        )
        .first()
    )
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No hide override found for this employee"
        )

    was_active = existing.status == PREASSIGNMENT_EXCLUSION_STATUS_ACTIVE
    row = restore_preassignment_team_member(db, exclusion_id=existing.id, actor_user_id=admin.id)

    if was_active:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="preassignment_team_exclusion.restore",
            correlation_id=str(row.id),
            target_type="preassignment_team_exclusion",
            target_id=str(row.id),
            details={
                "portal_preassignment_id": str(preassignment_id),
                "employee_id": str(payload.employee_id),
                "previous_state": "hidden",
                "resulting_state": "visible",
            },
        )
    return PreassignmentTeamExclusionOut(
        id=row.id,
        portal_preassignment_id=row.portal_preassignment_id,
        employee_id=row.employee_id,
        status=row.status,
        reason=row.reason,
        created_at=row.created_at,
        restored_at=row.restored_at,
    )


# ---------------------------------------------------------------------------
# Derived access (auto Business Partner / Client Manager) - admin visibility
# and deliberate exceptions. Admins never create a derived grant directly;
# they suppress one, lift a suppression, or trigger reconciliation.
# ---------------------------------------------------------------------------


@router.get("/derived-access-grants", response_model=list[DerivedAccessGrantOut])
def list_derived_access_grants(
    response: Response,
    user_id: uuid.UUID | None = Query(default=None),
    include_revoked: bool = Query(default=True),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    admin: User = Depends(require_permission("derived_access.view")),
    db: Session = Depends(get_db),
) -> list[DerivedAccessGrantOut]:
    query = db.query(DerivedAccessGrant)
    if user_id is not None:
        query = query.filter(DerivedAccessGrant.user_id == user_id)
    if not include_revoked:
        query = query.filter(DerivedAccessGrant.status == GRANT_ACTIVE)
    query = query.order_by(
        DerivedAccessGrant.kind, DerivedAccessGrant.source_key, DerivedAccessGrant.id
    )
    offset_page = resolve_offset_page(page, page_size)
    if offset_page is not None:
        set_offset_headers(response, total=query.order_by(None).count(), page=offset_page)
        grants = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        grants = query.all()
    return _derived_grants_out(db, grants, hidden=_management_hidden_employee_ids(db, admin))


@router.post(
    "/derived-access-suppressions",
    response_model=DerivedAccessSuppressionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_derived_access_suppression(
    payload: CreateSuppressionRequest,
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> DerivedAccessSuppressionOut:
    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A suppression reason is required")

    now = datetime.now(UTC)
    grant = (
        db.query(DerivedAccessGrant)
        .filter(DerivedAccessGrant.source_key == payload.source_key)
        .order_by(DerivedAccessGrant.created_at.desc())
        .first()
    )

    existing = (
        db.query(DerivedAccessSuppression)
        .filter(DerivedAccessSuppression.suppression_key == payload.source_key)
        .first()
    )
    # v2.28.0 (CP-02): the backend - not the hidden UI - decides. A key that
    # names a Back of House employee the caller may not see (through its
    # grant, an existing suppression, or the key itself) is "not found", even
    # when the caller typed the key by hand and no grant exists yet.
    named = {_source_key_employee_id(payload.source_key)}
    if grant is not None:
        named.add(grant.employee_id)
    if existing is not None:
        named |= _suppression_employee_ids(existing)
    if (named - {None}) & _management_hidden_employee_ids(db, admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Derived access grant not found")
    if existing is not None:
        existing.is_active = True
        existing.reason = reason
        existing.suppressed_by_user_id = admin.id
        existing.suppressed_at = now
        existing.expires_at = payload.expires_at
        existing.lifted_by_user_id = None
        existing.lifted_at = None
        row = existing
    else:
        row = DerivedAccessSuppression(
            suppression_key=payload.source_key,
            kind=(grant.kind if grant else "UNKNOWN"),
            user_id=(grant.user_id if grant else None),
            client_id=(grant.client_id if grant else None),
            employee_id=(grant.employee_id if grant else None),
            is_active=True,
            reason=reason,
            suppressed_by_user_id=admin.id,
            suppressed_at=now,
            expires_at=payload.expires_at,
        )
        db.add(row)

    # Remove effective access immediately.
    if grant is not None and grant.status == GRANT_ACTIVE:
        grant.status = "REVOKED"
        grant.revoked_at = now

    db.commit()
    db.refresh(row)
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="derived_access.suppress",
        correlation_id=str(row.id),
        target_type="derived_access_suppression",
        target_id=str(row.id),
        details={"suppression_key": payload.source_key, "reason": reason},
    )
    return _suppressions_out(db, [row])[0]


@router.patch("/derived-access-suppressions/{suppression_id}", response_model=DerivedAccessSuppressionOut)
def patch_derived_access_suppression(
    suppression_id: uuid.UUID,
    payload: PatchSuppressionRequest,
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> DerivedAccessSuppressionOut:
    if payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only lifting a suppression (is_active=false) is supported here; re-create to re-suppress.",
        )
    row = (
        db.query(DerivedAccessSuppression)
        .filter(DerivedAccessSuppression.id == suppression_id)
        .first()
    )
    if not row or _suppression_employee_ids(row) & _management_hidden_employee_ids(db, admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suppression not found")

    now = datetime.now(UTC)
    if row.is_active:
        row.is_active = False
        row.lifted_by_user_id = admin.id
        row.lifted_at = now
        db.commit()
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="derived_access.unsuppress",
            correlation_id=str(row.id),
            target_type="derived_access_suppression",
            target_id=str(row.id),
            details={"suppression_key": row.suppression_key},
        )
        # Re-derive any now-valid source access for the affected user.
        if row.user_id is not None:
            target = db.query(User).filter(User.id == row.user_id).first()
            if target is not None:
                reconcile_user(db, target, actor_user_id=admin.id)
                target.derived_access_reconciled_at = now
                target.needs_derived_reconcile = False
                db.commit()
    return _suppressions_out(db, [row])[0]


def _reconcile_result_out(result, hidden: set[uuid.UUID] | frozenset = frozenset()) -> ReconcileUserResultOut:
    # v2.28.0 (CP-02): Business Partner keys name an employee - keys for a
    # Back of House employee the caller may not see are left out.
    def keep(keys: list[str]) -> list[str]:
        return [k for k in keys if _source_key_employee_id(k) not in hidden] if hidden else list(keys)

    return ReconcileUserResultOut(
        user_id=result.user_id,
        email_normalized=result.email_normalized,
        status=result.status,
        created=keep(result.created),
        reactivated=keep(result.reactivated),
        verified=keep(result.verified),
        revoked=keep(result.revoked),
        suppressed_skipped=keep(result.suppressed_skipped),
    )


@router.post(
    "/users/{user_id}/reconcile-derived-access", response_model=ReconcileUserResultOut
)
def reconcile_user_derived_access(
    user_id: uuid.UUID,
    dry_run: bool = Query(default=True),
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> ReconcileUserResultOut:
    """
    dry_run=true (default): safe diagnostic - computes the proposed change
    for one user and writes nothing. Always available.
    dry_run=false: materialises grants for one user ("Refresh this user's
    BambooHR access"). Always available to a Portal Admin - it is a
    targeted maintenance action, deliberately decoupled from the guided
    workflow's phase and from automatic maintenance. Whenever a
    derived_access_config row exists (i.e. after migration c4d6e8a0b2f3
    has run - every deployed environment), a grant it creates has NO
    effect on authorization until the row's phase is ACTIVE, because
    resolve_effective_config only reports read_enabled while ACTIVE. The
    one legacy state where a freshly materialised grant would take effect
    immediately is no row present AND DERIVED_ACCESS_READ_ENABLED=True -
    which is exactly today's Dev behaviour and is unreachable once the
    migration has run. The one hard block is the
    DERIVED_ACCESS_EMERGENCY_DISABLE override, which nothing may bypass.
    """
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if not dry_run and settings.derived_access_emergency_disable:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Derived access is under an emergency disable (DERIVED_ACCESS_EMERGENCY_DISABLE). "
                "Clear that environment override before materialising any derived grant. "
                "Call with dry_run=true for a read-only diagnostic in the meantime."
            ),
        )

    result = reconcile_user(db, target, actor_user_id=admin.id, dry_run=dry_run)
    if not dry_run:
        target.derived_access_reconciled_at = datetime.now(UTC)
        target.needs_derived_reconcile = False
        db.commit()
    else:
        db.rollback()
    return _reconcile_result_out(result, _management_hidden_employee_ids(db, admin))


@router.get("/derived-access/dry-run")
def derived_access_dry_run(
    user_id: uuid.UUID | None = Query(default=None),
    admin: User = Depends(require_permission("derived_access.view")),
    db: Session = Depends(get_db),
) -> dict:
    """
    Explicit, always-available diagnostic. Runs the FULL (or single-user,
    if user_id is given) derived-access reconciliation in dry-run mode and
    rolls back - zero writes, regardless of any feature flag. This is the
    safe path referenced by the deployment plan's 'run one explicitly
    authorized dry run' step.
    """
    try:
        if user_id is not None:
            target = db.query(User).filter(User.id == user_id).first()
            if not target:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
            result = reconcile_user(db, target, actor_user_id=admin.id, dry_run=True)
            return {
                "scope": "user",
                **_reconcile_result_out(result, _management_hidden_employee_ids(db, admin)).model_dump(),
            }
        full = reconcile_all(db, actor_user_id=admin.id, dry_run=True)
        return {"scope": "full", **full.as_step_result(dry_run=True)}
    finally:
        db.rollback()


@router.get("/derived-access/orphans")
def derived_access_orphans(
    admin: User = Depends(require_permission("derived_access.view")),
    db: Session = Depends(get_db),
) -> dict:
    """Read-only. Derived grants/suppressions that can never provide effective access."""
    return find_orphaned_derived_access(db)


# ---------------------------------------------------------------------------
# Derived Access Control Centre - the guided workflow surface
# (Preview -> Reconcile all users -> Review -> Activate -> Automatic
# maintenance) plus Pause / Emergency rollback. Every transition is
# enforced in app/services/derived_access_workflow.py; these endpoints
# only translate a DerivedAccessTransitionError into 403 and shape the
# response. See docs/architecture/DERIVED_ACCESS_CONTROL_CENTRE.md.
# ---------------------------------------------------------------------------

ACTIVATE_CONFIRMATION_PHRASE = "ACTIVATE DERIVED ACCESS IN PRODUCTION"


def _is_production(settings: Settings) -> bool:
    return settings.environment == "prod"


def _derived_access_status_out(
    db: Session, settings: Settings, *, view_as_active: bool = False
) -> DerivedAccessStatusOut:
    row = get_or_create_config(db)
    effective = resolve_effective_config(db, settings)
    emergency = settings.derived_access_emergency_disable
    phase = row.phase
    # Guided-workflow availability (the backend still enforces each rule;
    # this only lets the UI grey buttons out). Every mutating action is
    # additionally blocked while the caller has an active View-As session
    # (require_no_active_view_as -> 403), so fold that in here too.
    blocked = view_as_active
    # Reconcile stays available even under an emergency disable - it never
    # grants effective access on its own, and refreshing grant state
    # before clearing the override is a legitimate step (matches
    # derived_access_workflow._refuse_if_emergency_disabled's docstring).
    can_reconcile = not blocked
    can_activate = (not blocked) and (not emergency) and phase in ("RECONCILED", "PAUSED")
    can_pause = (not blocked) and phase == "ACTIVE"
    can_enable_auto = (
        (not blocked) and (not emergency) and phase == "ACTIVE" and not row.auto_maintenance_enabled
    )
    can_rollback = (not blocked) and (phase == "ACTIVE" or row.auto_maintenance_enabled)
    return DerivedAccessStatusOut(
        display_state=get_display_state(effective),
        phase=phase,
        auto_maintenance_enabled=row.auto_maintenance_enabled,
        read_enabled=effective.read_enabled,
        sync_reconcile_enabled=effective.sync_reconcile_enabled,
        login_reconcile_enabled=effective.login_reconcile_enabled,
        config_source=effective.source,
        emergency_disable_active=emergency,
        environment=settings.environment,
        view_as_active=view_as_active,
        activation_confirmation_phrase=(
            ACTIVATE_CONFIRMATION_PHRASE if _is_production(settings) else ""
        ),
        last_reconcile_at=row.last_reconcile_at,
        last_reconcile_actor_id=row.last_reconcile_actor_id,
        last_reconcile_summary=row.last_reconcile_result or {},
        can_preview=not blocked,
        can_reconcile=can_reconcile,
        can_activate=can_activate,
        can_pause=can_pause,
        can_enable_auto_maintenance=can_enable_auto,
        can_emergency_rollback=can_rollback,
    )


def _run_workflow_action(fn):
    """Invoke a derived_access_workflow.* call, mapping its
    DerivedAccessTransitionError to 403 (an out-of-order guided step)."""
    try:
        return fn()
    except derived_access_workflow.DerivedAccessTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/derived-access/status", response_model=DerivedAccessStatusOut)
def derived_access_status(
    admin: User = Depends(require_permission("derived_access.view")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    view_as_session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> DerivedAccessStatusOut:
    """Plain-English status of the derived Business Partner / Client
    Manager capability, plus the technical detail and which guided-workflow
    actions are currently available. Read-only, so it is reachable during
    a View-As session (unlike the actions) - but it reports
    view_as_active + zeroed can_* so the UI greys the buttons out."""
    return _derived_access_status_out(db, settings, view_as_active=view_as_session is not None)


@router.post("/derived-access/preview", response_model=DerivedAccessActionResultOut)
def derived_access_preview(
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> DerivedAccessActionResultOut:
    """Step 1 - dry-run reconciliation. Zero writes: reports the grants
    and revocations that would happen and any ambiguous/unmatched
    identities. Never changes the config row."""
    result = derived_access_workflow.preview(db)
    return DerivedAccessActionResultOut(
        ok=True,
        status=_derived_access_status_out(db, settings),
        reconcile_result=result,
        message="Preview only - nothing was changed.",
    )


@router.post("/derived-access/reconcile", response_model=DerivedAccessActionResultOut)
def derived_access_reconcile(
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> DerivedAccessActionResultOut:
    """Step 2 - 'Reconcile all users'. Materialises grants for real
    (create / verify / revoke). Idempotent. First success moves the
    workflow from NEW to RECONCILED, which is what makes Activate
    possible."""
    result = _run_workflow_action(
        lambda: derived_access_workflow.reconcile_all_users(db, actor_user_id=admin.id)
    )
    return DerivedAccessActionResultOut(
        ok=True,
        status=_derived_access_status_out(db, settings),
        reconcile_result=result,
        message="Reconciliation applied.",
    )


@router.post("/derived-access/activate", response_model=DerivedAccessActionResultOut)
def derived_access_activate(
    payload: DerivedAccessActivateRequest,
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> DerivedAccessActionResultOut:
    """Step 4 - Activate. compute_scope() starts honouring reconciled
    grants. Blocked until at least one successful reconcile
    (phase != NEW). In Production, the request body must carry the exact
    confirmation phrase."""
    if _is_production(settings) and payload.confirmation.strip() != ACTIVATE_CONFIRMATION_PHRASE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Production activation requires the confirmation phrase "
                f"{ACTIVATE_CONFIRMATION_PHRASE!r}."
            ),
        )
    _run_workflow_action(lambda: derived_access_workflow.activate(db, actor_user_id=admin.id))
    return DerivedAccessActionResultOut(
        ok=True,
        status=_derived_access_status_out(db, settings),
        message="Derived access is now active.",
    )


@router.post("/derived-access/pause", response_model=DerivedAccessActionResultOut)
def derived_access_pause(
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> DerivedAccessActionResultOut:
    """Pause. Grants stop being used by authorization without being
    deleted; automatic maintenance is also switched off. Reactivating
    later restores the same grants with no re-reconcile."""
    derived_access_workflow.pause(db, actor_user_id=admin.id)
    return DerivedAccessActionResultOut(
        ok=True,
        status=_derived_access_status_out(db, settings),
        message="Derived access is paused. Existing grants are kept.",
    )


@router.post("/derived-access/auto-maintenance", response_model=DerivedAccessActionResultOut)
def derived_access_auto_maintenance(
    payload: SetAutoMaintenanceRequest,
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> DerivedAccessActionResultOut:
    """Step 5 - turn automatic maintenance (reconcile during BambooHR sync
    and at login) on or off. Enabling requires derived access to already
    be Active. Disabling is always allowed."""
    _run_workflow_action(
        lambda: derived_access_workflow.set_auto_maintenance(
            db, actor_user_id=admin.id, enabled=payload.enabled
        )
    )
    return DerivedAccessActionResultOut(
        ok=True,
        status=_derived_access_status_out(db, settings),
        message=(
            "Automatic maintenance enabled."
            if payload.enabled
            else "Automatic maintenance disabled."
        ),
    )


@router.post("/derived-access/emergency-rollback", response_model=DerivedAccessActionResultOut)
def derived_access_emergency_rollback(
    admin: User = Depends(require_permission("derived_access.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> DerivedAccessActionResultOut:
    """Break-glass. Immediately Pause and switch automatic maintenance
    off. Never deletes grants or audit history. Safe from any phase."""
    derived_access_workflow.emergency_rollback(db, actor_user_id=admin.id)
    return DerivedAccessActionResultOut(
        ok=True,
        status=_derived_access_status_out(db, settings),
        message="Emergency rollback applied - derived access is paused and automatic maintenance is off.",
    )


# ---------------------------------------------------------------------------
# Portal announcements (Dashboard hero/news content management)
# ---------------------------------------------------------------------------


def _announcement_out(row) -> AnnouncementAdminOut:
    return AnnouncementAdminOut(
        id=row.id, title=row.title, subtitle=row.subtitle, cta_label=row.cta_label, cta_url=row.cta_url,
        image_url=row.image_url, alt_text=row.alt_text,
        attachment_url=row.attachment_url, attachment_name=row.attachment_name,
        attachment_mime=row.attachment_mime,
        display_area=row.display_area, sort_order=row.sort_order,
        is_active=row.is_active, start_date=row.start_date, end_date=row.end_date,
        updated_at=getattr(row, "updated_at", None),
    )


@router.post("/announcements/media", status_code=status.HTTP_201_CREATED)
async def upload_announcement_media(
    file: UploadFile = File(...),
    admin: User = Depends(require_permission("dashboard_content.manage")),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> dict[str, str]:
    """
    Stores one image for use as an announcement's image_url (local-dev
    ContentStorage implementation - see app/services/content_storage.py
    for the swap point to Azure Blob Storage in production). The returned
    url is what the admin then sets as image_url on a create/update call;
    this endpoint does not itself touch any announcement row.
    """
    body = await file.read()
    try:
        url = save_upload(body, settings=settings)
    except ContentStorageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    return {"url": url}


@router.delete("/announcements/media", status_code=status.HTTP_204_NO_CONTENT)
def delete_staged_announcement_media(
    url: str,
    admin: User = Depends(require_permission("dashboard_content.manage")),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> None:
    """
    Cleans up a locally-stored file the admin uploaded but then removed/
    replaced/cancelled *before saving* - the frontend only ever calls this
    for a staged, not-yet-persisted upload (a file already referenced by
    a saved announcement's image_url/attachment_url is left alone here;
    the existing update/delete endpoints' own lifecycle cleanup handles
    that case when the announcement itself is actually saved/deleted).
    Safe no-op for anything that isn't a locally-stored url this store
    issued (delete_stored_media already enforces that), so this can never
    be used to delete an arbitrary path or an external https:// URL.
    """
    delete_stored_media(url, settings=settings)


@router.post("/announcements/attachment", status_code=status.HTTP_201_CREATED)
async def upload_announcement_attachment(
    file: UploadFile = File(...),
    admin: User = Depends(require_permission("dashboard_content.manage")),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> dict[str, str]:
    """
    Stores one PDF for use as an announcement's optional downloadable
    attachment. DOCX is explicitly not supported this pass (see
    app/services/document_sniff.py) - only a real, complete PDF (magic
    header + trailer) is accepted, never trusted by extension/declared
    content-type alone. The original filename is kept only as a display
    label (attachment_name) - the stored file itself always gets a
    server-generated name (save_upload never trusts a client filename).
    """
    body = await file.read()
    if len(body) > settings.announcement_attachment_max_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Attachment exceeds the {settings.announcement_attachment_max_bytes // (1024 * 1024)}MB limit",
        )
    if not sniff_pdf(body):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unrecognized attachment format - only PDF is accepted (DOCX is not yet supported)",
        )
    url = save_raw(body, extension=".pdf", settings=settings)
    return {"url": url, "name": file.filename or "attachment.pdf", "mime": PDF_CONTENT_TYPE}


_ANNOUNCEMENT_SORT_COLUMNS: dict[str, object] = {
    "sort_order": PortalAnnouncement.sort_order,
    "title": PortalAnnouncement.title,
    "display_area": PortalAnnouncement.display_area,
    "start_date": PortalAnnouncement.start_date,
    "end_date": PortalAnnouncement.end_date,
    "updated_at": PortalAnnouncement.updated_at,
}


def _announcement_status_condition(status_key: str, today: date):
    """
    A SQL predicate for the derived Dashboard-Content status (plan §10) -
    there is deliberately no status column; the state is is_active plus the
    optional start/end window vs. today.
    """
    live_window = and_(
        or_(PortalAnnouncement.start_date.is_(None), PortalAnnouncement.start_date <= today),
        or_(PortalAnnouncement.end_date.is_(None), PortalAnnouncement.end_date >= today),
    )
    if status_key == "inactive":
        return PortalAnnouncement.is_active == false()
    if status_key == "scheduled":
        return and_(PortalAnnouncement.is_active == true(), PortalAnnouncement.start_date.isnot(None),
                    PortalAnnouncement.start_date > today)
    if status_key == "expired":
        return and_(PortalAnnouncement.is_active == true(), PortalAnnouncement.end_date.isnot(None),
                    PortalAnnouncement.end_date < today)
    if status_key == "active":
        return and_(PortalAnnouncement.is_active == true(), live_window)
    return None


@router.get("/announcements", response_model=list[AnnouncementAdminOut])
def list_announcements_endpoint(
    response: Response,
    q: str | None = Query(default=None, description="Substring of title / subtitle"),
    display_area: str | None = Query(default=None, description="Hero | News"),
    status_filter: str | None = Query(default=None, alias="status", description="derived status"),
    sort: str | None = Query(default=None, description=f"One of {sorted(_ANNOUNCEMENT_SORT_COLUMNS)}"),
    dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    admin: User = Depends(require_permission("dashboard_content.view")),
    db: Session = Depends(get_db),
) -> list[AnnouncementAdminOut]:
    offset_page = resolve_offset_page(page, page_size)
    if offset_page is None and not q and not display_area and not status_filter and not sort:
        # Unchanged historical behaviour (repo ordering preserved).
        return [_announcement_out(r) for r in list_all_announcements(db)]
    query = db.query(PortalAnnouncement)
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(
            or_(func.lower(PortalAnnouncement.title).like(like),
                func.lower(PortalAnnouncement.subtitle).like(like))
        )
    if display_area:
        query = query.filter(PortalAnnouncement.display_area == display_area)
    if status_filter:
        cond = _announcement_status_condition(status_filter, datetime.now(UTC).date())
        if cond is not None:
            query = query.filter(cond)
    sort_col = _ANNOUNCEMENT_SORT_COLUMNS.get(sort or "")
    if sort_col is not None:
        query = query.order_by(
            sort_col.desc() if dir == "desc" else sort_col.asc(), PortalAnnouncement.id
        )
    else:
        query = query.order_by(PortalAnnouncement.display_area, PortalAnnouncement.sort_order,
                               PortalAnnouncement.id)
    if offset_page is not None:
        set_offset_headers(response, total=query.order_by(None).count(), page=offset_page)
        rows = query.offset(offset_page.offset).limit(offset_page.page_size).all()
    else:
        rows = query.all()
    return [_announcement_out(r) for r in rows]


@router.post("/announcements", response_model=AnnouncementAdminOut, status_code=status.HTTP_201_CREATED)
def create_announcement_endpoint(
    payload: CreateAnnouncementRequest,
    admin: User = Depends(require_permission("dashboard_content.manage")),
    db: Session = Depends(get_db),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> AnnouncementAdminOut:
    if payload.display_area not in ("Hero", "News"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="display_area must be 'Hero' or 'News'"
        )
    # payload.title is already rich-text-sanitized; make sure it still carries
    # real text (a title of only disallowed markup collapses to "").
    if not rich_text_to_plain(payload.title):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="title is required")

    row = create_announcement(db, created_by_user_id=admin.id, **payload.model_dump())
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="announcement.create",
        correlation_id=str(row.id),
        target_type="portal_announcement",
        target_id=str(row.id),
        details={"title": rich_text_to_plain(row.title), "display_area": row.display_area},
    )
    return _announcement_out(row)


@router.patch("/announcements/{announcement_id}", response_model=AnnouncementAdminOut)
def update_announcement_endpoint(
    announcement_id: uuid.UUID,
    payload: UpdateAnnouncementRequest,
    admin: User = Depends(require_permission("dashboard_content.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> AnnouncementAdminOut:
    existing = get_announcement(db, announcement_id=announcement_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")
    previous_image_url = existing.image_url
    previous_attachment_url = existing.attachment_url

    fields = payload.model_dump(exclude_unset=True)
    row = update_announcement(db, announcement_id=announcement_id, updated_by_user_id=admin.id, **fields)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")

    # Clean up a now-orphaned locally-stored file only when its field
    # actually changed to something else - never on every unrelated edit,
    # and never for an externally-hosted URL (delete_stored_media is a
    # no-op for anything it didn't itself issue).
    if "image_url" in fields and row.image_url != previous_image_url:
        delete_stored_media(previous_image_url, settings=settings)
    if "attachment_url" in fields and row.attachment_url != previous_attachment_url:
        delete_stored_media(previous_attachment_url, settings=settings)

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="announcement.update",
        correlation_id=str(row.id),
        target_type="portal_announcement",
        target_id=str(row.id),
    )
    return _announcement_out(row)


@router.delete("/announcements/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_announcement_endpoint(
    announcement_id: uuid.UUID,
    admin: User = Depends(require_permission("dashboard_content.manage")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> None:
    existing = get_announcement(db, announcement_id=announcement_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")
    image_url = existing.image_url
    attachment_url = existing.attachment_url

    deleted = delete_announcement(db, announcement_id=announcement_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")

    # A hard delete of the announcement row is the only thing that also
    # cleans up its stored image/attachment - deactivating/expiring an
    # announcement (still "active":false or past its date window) leaves
    # the files in place, since the row itself still exists and could
    # reference them again (docs/releases/DELIVERY_STATUS.md documents this
    # explicitly).
    delete_stored_media(image_url, settings=settings)
    delete_stored_media(attachment_url, settings=settings)

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="announcement.delete",
        correlation_id=str(announcement_id),
        target_type="portal_announcement",
        target_id=str(announcement_id),
    )


class TriggerSyncRequest(BaseModel):
    dry_run: bool = False


@router.post("/sync-runs", response_model=SyncRunOut, status_code=status.HTTP_201_CREATED)
def trigger_sync_run(
    payload: TriggerSyncRequest,
    admin: User = Depends(require_permission("sync.run")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _view_as_guard: None = Depends(require_no_active_view_as),
) -> SyncRunOut:
    """
    Manual BambooHR synchronization, triggered from the admin UI.
    Read-only against BambooHR throughout; writes (when dry_run=False) go
    through the same idempotent orchestrator scripts/live_bamboo_sync.py
    uses - created/updated/unchanged counts per stage are in step_results,
    duplicate-safe by construction (source_key/natural-key upserts).
    Any BambooHR error is sanitized (the configured API key scrubbed)
    before it reaches the SyncRun row, the audit log, or this response -
    never the raw exception text.
    """
    if not settings.bamboo_company_domain or not settings.bamboo_api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="BambooHR is not configured on this server (BAMBOO_COMPANY_DOMAIN/BAMBOO_API_KEY)",
        )

    # Dry runs are always allowed (they write nothing - see MODE_DRY_RUN in
    # run_full_sync, which rolls back its own transaction). A live run is
    # the one operation that actually writes BambooHR-sourced data into
    # this environment's database, so it's gated on an explicit,
    # per-environment opt-in - the same guard the CLI's --live flag
    # doesn't need only because dry_run defaults to False there too but
    # is invoked deliberately by a human, not exposed as a UI toggle any
    # Portal Admin could click without realizing what it does.
    if not payload.dry_run and not settings.enable_bamboo_sync_writes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Live BambooHR synchronization is disabled on this server (ENABLE_BAMBOO_SYNC_WRITES=false).",
        )

    # v2.30.0: a live run is refused while synthetic leave approval test
    # data exists (also enforced in run_full_sync). Dry runs proceed.
    if not payload.dry_run:
        from app.services.leave_approval_synthetic import SYNC_BLOCKED_MESSAGE, synthetic_data_present

        if synthetic_data_present(db):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=SYNC_BLOCKED_MESSAGE)

    # Mutual exclusion with the scheduled 6-hourly sync (app/services/
    # scheduler.py) and with any other concurrent manual trigger - never
    # blocks/waits, so a 409 here means "try again shortly", not "hung".
    #
    # Reuses the same bounded retry/backoff as the scheduler for the same
    # confirmed-transient Azure SQL auto-pause/resume error (40613): this
    # request's db session is already open (FastAPI's Depends(get_db)
    # resolved it earlier in the dependency chain), so there's no new
    # session to create or leak here - only db.rollback() to clear the
    # failed statement's aborted-transaction state before the retried
    # attempt, never a full close/dispose of the shared request session.
    lock_token = call_with_db_resume_retry(
        lambda: try_acquire_sync_lock(db, holder=f"manual:{admin.id}"), cleanup=db.rollback
    )
    if not lock_token:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A BambooHR sync is already running. Try again shortly.",
        )

    client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
    try:
        try:
            sync_input, _report = build_sync_input(client, db)
        except BambooHRError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=sanitize_bamboo_error(str(exc), api_key=settings.bamboo_api_key),
            ) from exc

        sync_input.actor_user_id = admin.id
        sync_input.physical_purge_enabled = settings.sync_physical_purge_enabled
        sync_input.derived_access_reconcile_enabled = resolve_effective_config(
            db, settings
        ).sync_reconcile_enabled

        mode = MODE_DRY_RUN if payload.dry_run else MODE_LIVE
        result = run_full_sync(db, sync_input, mode=mode, source=SOURCE_MANUAL, lock_token=lock_token)
    finally:
        client.close()
        release_sync_lock(db, token=lock_token)

    sanitized_error = sanitize_bamboo_error(result.sanitized_error or "", api_key=settings.bamboo_api_key)

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="sync_run.trigger",
        correlation_id=result.correlation_id,
        target_type="sync_run",
        target_id=str(result.id) if result.id else result.correlation_id,
        details={"mode": mode, "status": result.status},
    )

    return SyncRunOut(
        id=result.id or uuid.uuid4(),
        correlation_id=result.correlation_id,
        status=result.status,
        mode=result.mode,
        source=result.source,
        started_at=result.started_at,
        completed_at=result.completed_at,
        step_results=result.step_results or {},
        # v2.30.0: display-safe summary; the redacted detail is fine here -
        # this route already requires sync.run.
        sanitized_error=summarize_sync_error(sanitized_error) or "",
        error_summary=summarize_sync_error(sanitized_error),
        error_detail=redact_sync_error(sanitized_error),
    )


@router.get("/sync-status", response_model=SyncStatusOut)
def get_sync_status(
    admin: User = Depends(require_permission("sync.view")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SyncStatusOut:
    """
    Data Synchronisation overview (v2.29.0, CP-01): effective automatic
    schedule, next fixed run (derived from the same cron settings the
    scheduler uses - never from in-process APScheduler state, which a given
    gunicorn worker may not hold), and the latest run summaries. Same
    permission as the run history; read-only, so (like every read-only admin
    route) it is not blocked by View-As. DB-only - never calls BambooHR.
    """
    return SyncStatusOut(**compute_sync_status(db, settings))


@router.get("/sync-runs", response_model=list[SyncRunOut])
def list_sync_runs(
    response: Response,
    admin: User = Depends(require_permission("sync.view")),
    db: Session = Depends(get_db),
    limit: int = 50,
    status_filter: str | None = Query(default=None, alias="status", description="Exact run status"),
    mode: str | None = Query(default=None, description="Exact mode (LIVE/DRY_RUN)"),
    source: str | None = Query(default=None, description="Exact source (manual/scheduled)"),
    cursor: str | None = Query(
        default=None,
        description="Opaque keyset cursor from a previous page's X-Next-Cursor header; "
        "returns the next page after that row (started_at DESC, id DESC).",
    ),
) -> list[SyncRunOut]:
    keyset = decode_cursor(cursor)
    page_limit = clamp_keyset_limit(limit) if cursor is not None else min(limit, 200)
    query = db.query(SyncRun)
    if status_filter:
        query = query.filter(SyncRun.status == status_filter)
    if mode:
        query = query.filter(SyncRun.mode == mode)
    if source:
        query = query.filter(SyncRun.source == source)
    if keyset is not None:
        query = query.filter(keyset_predicate(SyncRun.started_at, SyncRun.id, keyset))
    rows = (
        query.order_by(SyncRun.started_at.desc(), SyncRun.id.desc()).limit(page_limit + 1).all()
    )
    has_more = len(rows) > page_limit
    rows = rows[:page_limit]
    if has_more and rows:
        set_next_cursor_header(response, encode_cursor(rows[-1].started_at, rows[-1].id))
    # v2.30.0: viewers get a display-safe summary only; a redacted detail is
    # added for operators who may run syncs (sync.run). Stored rows untouched.
    show_detail = compute_permissions(db, admin).has(PERM_SYNC_RUN)
    return [
        SyncRunOut(
            id=r.id,
            correlation_id=r.correlation_id,
            status=r.status,
            mode=r.mode,
            source=r.source,
            started_at=r.started_at,
            completed_at=r.completed_at,
            step_results=r.step_results,
            sanitized_error=summarize_sync_error(r.sanitized_error) or "",
            error_summary=summarize_sync_error(r.sanitized_error),
            error_detail=redact_sync_error(r.sanitized_error) if show_detail else None,
        )
        for r in rows
    ]
