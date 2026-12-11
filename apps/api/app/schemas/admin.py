import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator

from app.services.html_sanitize import sanitize_rich_text

# Only these URL schemes are ever accepted for an announcement's cta_url/
# image_url - rejects javascript:, data:, vbscript: and any other scheme
# that could turn a link/image field into script execution.
_ALLOWED_URL_SCHEMES = ("https://", "http://")


def _validate_optional_url(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    if not v.startswith(_ALLOWED_URL_SCHEMES) and not v.startswith("/"):
        raise ValueError("must be an http(s) URL or a site-relative path")
    return v


def _sanitize_rich_text_field(value: str) -> str:
    """title / subtitle accept limited inline HTML (see app/services/html_sanitize.py) -
    anything else is stripped here on write."""
    return sanitize_rich_text(value)


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    is_portal_admin: bool
    is_active: bool
    # Permanently protected system owner - cannot be demoted, deactivated
    # or deleted, and this flag cannot be cleared by another admin.
    is_protected: bool = False
    # Active assignable function-role keys this user currently holds
    # (org_wide_viewer / portal_content_editor / portal_operations_manager /
    # portal_administrator). Mirrors PermissionSet.roles and MeOut.roles:
    # "portal_administrator" is always included while the legacy
    # is_portal_admin flag is set - even without a stored user_roles row -
    # so the two admin signals never appear to disagree during the
    # compatibility window. Sorted, for stable diffable responses. Populated
    # in a single batched query by the list/detail endpoints (never N+1).
    roles: list[str] = []
    # Active direct per-user permission grants (user_permission_grants), keys
    # only - lets the admin UI filter "users with a direct grant" and by an
    # effective permission without an N+1. Empty for most users.
    direct_permission_keys: list[str] = []
    # "Access basis" chips (plan §10.1) - WHY this user has portal access:
    # always "baseline", plus "role:<key>", "portal_admin_flag",
    # "direct_grant", "portal_relationship", "client_manager", "derived_cm",
    # "derived_bp", "org_wide", "derived_suppressed", "quarantined". Batched,
    # never N+1. Sorted for stable diffs.
    access_basis: list[str] = []


class AdminUserRelationshipOut(BaseModel):
    id: uuid.UUID
    client_id: uuid.UUID
    client_name: str
    assignment_type: str
    manager_scope: str | None
    status: str
    revoked_at: datetime | None
    # Role/relationship/source separation (docs/architecture/ROLE_RELATIONSHIP_ARCHITECTURE.md).
    # "PORTAL" for every row today (BambooHR sync never writes this table).
    source: str = "PORTAL"


class DerivedAccessGrantOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    kind: str  # BUSINESS_PARTNER | CLIENT_MANAGER
    client_id: uuid.UUID | None
    client_name: str | None
    employee_id: uuid.UUID | None
    employee_display_name: str | None
    manager_scope: str | None
    status: str  # ACTIVE | REVOKED
    source: str  # BAMBOOHR_REPORTS_TO | BAMBOOHR_CLIENT_DETAILS
    source_key: str
    first_derived_at: datetime
    last_verified_at: datetime
    revoked_at: datetime | None
    # True when an active suppression currently blocks this grant.
    suppressed: bool = False
    # True only when this grant is currently contributing to effective
    # scope (ACTIVE, not suppressed, identity not quarantined, and
    # DERIVED_ACCESS_READ_ENABLED). When false, not_applied_reason says why.
    applied: bool = False
    not_applied_reason: str | None = None


class DerivedAccessSuppressionOut(BaseModel):
    id: uuid.UUID
    suppression_key: str
    kind: str
    user_id: uuid.UUID | None
    client_id: uuid.UUID | None
    employee_id: uuid.UUID | None
    is_active: bool
    reason: str
    suppressed_by_label: str
    suppressed_at: datetime
    expires_at: datetime | None
    lifted_at: datetime | None


class CreateSuppressionRequest(BaseModel):
    source_key: str
    reason: str
    expires_at: datetime | None = None


class PatchSuppressionRequest(BaseModel):
    is_active: bool  # only False (lift) is accepted


class ReconcileUserResultOut(BaseModel):
    user_id: uuid.UUID
    email_normalized: str
    status: str  # ok | skipped_blank_email | skipped_ambiguous_identity
    created: list[str]
    reactivated: list[str]
    verified: list[str]
    revoked: list[str]
    suppressed_skipped: list[str]


class AdminUserDetailOut(AdminUserOut):
    entra_object_id: str
    relationships: list[AdminUserRelationshipOut]
    derived_grants: list[DerivedAccessGrantOut] = []
    suppressions: list[DerivedAccessSuppressionOut] = []


class PatchUserActiveRequest(BaseModel):
    is_active: bool


class PatchUserPortalAdminRequest(BaseModel):
    is_portal_admin: bool


class AdminClientOut(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool
    is_internal_bench: bool = False
    classification: str = "external"


class ClientLookupOut(BaseModel):
    """
    Minimal client projection for pickers reachable by team_assignments.manage
    alone (e.g. the Preassignments Client field) - deliberately excludes
    is_internal_bench/classification, which are access.manage-only concerns.
    """

    id: uuid.UUID
    name: str
    is_active: bool


class UserLookupOut(BaseModel):
    """
    Minimal, active-only user projection for the Relationships grant form's
    User picker (v2.5.0) - reachable by access_relationships.view/.manage
    alone, deliberately excluding is_portal_admin/roles/access_basis, which
    are access_users.*-only concerns (the full GET /admin/users surface).
    """

    id: uuid.UUID
    email: str
    display_name: str


class AdminEmployeeOut(BaseModel):
    id: uuid.UUID
    # Resolved, preferred-aware presentation name (resolve_display_name).
    display_name: str
    # Raw underlying values, so the admin employee picker can match a
    # person by their legal name even when shown by their Preferred Name.
    first_name: str = ""
    last_name: str = ""
    preferred_name: str = ""
    # Business identifier (BambooHR "employeeNumber") - display this as
    # "Employee ID" in Admin UI. bamboo_employee_id below is a separate,
    # technical BambooHR record id and must be labelled "BambooHR ID"
    # wherever it's shown, never "Employee ID".
    employee_number: str = ""
    bamboo_employee_id: str
    job_title: str
    status: str
    client_id: uuid.UUID | None
    client_name: str | None
    is_internal_bench: bool = False
    classification: str = "external"
    # See app/services/employment_lifecycle.py - "ACTIVE" or
    # "FUTURE_STARTER" only.
    employment_lifecycle_state: str = "ACTIVE"
    hire_date: date | None = None


class RelationshipOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    user_email: str
    client_id: uuid.UUID
    client_name: str
    assignment_type: str
    manager_scope: str | None
    status: str
    revoked_at: datetime | None
    source: str = "PORTAL"


class GrantUserClientAssignmentRequest(BaseModel):
    user_id: uuid.UUID
    client_id: uuid.UUID
    assignment_type: str
    manager_scope: str | None = None


class UserClientAssignmentOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    client_id: uuid.UUID
    assignment_type: str
    manager_scope: str | None
    status: str
    source: str = "PORTAL"


class PatchUserClientAssignmentRequest(BaseModel):
    status: str  # only "REVOKED" is accepted today


class AddTeamMemberRequest(BaseModel):
    user_client_assignment_id: uuid.UUID
    employee_id: uuid.UUID


class ManagerEmployeeAssignmentOut(BaseModel):
    id: uuid.UUID
    user_client_assignment_id: uuid.UUID
    employee_id: uuid.UUID
    status: str
    source: str = "PORTAL"
    # Batched display labels - populated by the list endpoint (plan §10),
    # left None by the create/patch endpoints which the console splices
    # into a row it already has the labels for. Never an N+1.
    manager_email: str | None = None
    client_name: str | None = None
    employee_display_name: str | None = None
    revoked_at: datetime | None = None
    created_at: datetime | None = None


class HideTeamMemberRequest(BaseModel):
    employee_id: uuid.UUID
    reason: str | None = None


class RestoreTeamMemberRequest(BaseModel):
    employee_id: uuid.UUID


class EffectiveTeamMemberOut(BaseModel):
    """
    One row of a Team-scoped Client Manager's effective portal team
    (BambooHR Team Defaults with Portal Add/Hide Overrides, v2.7.0).
    `source_label` is the UI-facing summary; the individual booleans let a
    future view render something more granular without another round trip.
    """

    employee_id: uuid.UUID
    employee_display_name: str
    in_bamboo: bool
    portal_added: bool
    portal_added_assignment_id: uuid.UUID | None = None
    hidden: bool
    exclusion_id: uuid.UUID | None = None
    effective_visible: bool
    source_label: str
    # Mirrors staff.py/leave.py's own has_photo derivation (bool(photo_url))
    # so Effective Team's avatars (v2.9.0) reuse the exact same Assigned
    # Team / Microsoft Graph photo-proxy mechanism (GET /staff/{id}/photo)
    # rather than a second, inconsistent avatar system.
    has_photo: bool = False


class TeamMemberExclusionOut(BaseModel):
    id: uuid.UUID
    user_client_assignment_id: uuid.UUID
    employee_id: uuid.UUID
    employee_display_name: str | None = None
    status: str
    reason: str | None = None
    created_at: datetime
    restored_at: datetime | None = None


class PreassignmentTeamExclusionOut(BaseModel):
    """Pre-login mirror of TeamMemberExclusionOut, keyed to a PortalPreassignment (v2.10.0)."""

    id: uuid.UUID
    portal_preassignment_id: uuid.UUID
    employee_id: uuid.UUID
    employee_display_name: str | None = None
    status: str
    reason: str | None = None
    created_at: datetime
    restored_at: datetime | None = None


class AuditEventOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    actor_label: str
    action: str
    # Human-readable form of `action` (e.g. "Portal Admin Revoked" for
    # "user.portal_admin_revoked") - same humanization AuditTimelineEntryOut
    # already used, now also on the plain event list/Overview widget.
    action_label: str
    correlation_id: str
    target_type: str
    target_id: str
    # Human-readable form of (target_type, target_id) - e.g. "Aslam
    # Marikkar (aslam.marikkar@dijitalteam.com)" instead of the raw
    # "user:b1349cb7-...". None only when the event has no target at all.
    target_label: str | None = None
    details: dict
    created_at: datetime


class SyncRunOut(BaseModel):
    id: uuid.UUID
    correlation_id: str
    status: str
    mode: str
    source: str
    started_at: datetime
    completed_at: datetime | None
    step_results: dict
    # v2.30.0: a concise, display-safe summary (app/services/sync/
    # error_summary.py) - never the raw stored exception text. Kept under
    # this name for compatibility; ``error_summary`` carries the same value.
    sanitized_error: str
    error_summary: str | None = None
    # Redacted raw detail - populated ONLY for ``sync.run`` holders.
    error_detail: str | None = None


class SyncRunSummaryOut(BaseModel):
    id: str
    status: str
    mode: str
    source: str
    started_at: str | None
    completed_at: str | None
    duration_seconds: int | None
    error_preview: str | None = None


class SyncStatusOut(BaseModel):
    """
    GET /admin/sync-status (v2.29.0, CP-01) - the Data Synchronisation
    overview. Read-only and DB-only; see app/services/sync/schedule_status.py.
    All timestamps are UTC ISO-8601 ("...Z"); ``now`` is the server clock so
    the client can correct browser clock skew for its countdown.
    """

    now: str
    timezone: str
    scheduler_enabled: bool
    scheduler_status: str  # active | paused | not_configured
    bamboo_configured: bool
    scheduled_mode: str  # LIVE | DRY_RUN (what an automatic run would do)
    cron_hour: str
    cron_minute: str
    config_fallback: bool
    schedule_description: str
    effective_schedule_description: str
    # v2.30.0: cadence only ("Every 30 minutes") - effective config even when paused.
    refresh_frequency: str
    next_run_at: str | None
    previous_scheduled_at: str | None
    delayed: bool
    delayed_grace_minutes: int
    running: bool
    lock_held: bool
    lock_acquired_at: str | None
    lock_holder: str | None  # scheduled | manual | null
    current_run: SyncRunSummaryOut | None
    last_successful_refresh: SyncRunSummaryOut | None
    last_attempt: SyncRunSummaryOut | None
    last_dry_run: SyncRunSummaryOut | None
    last_failure: SyncRunSummaryOut | None
    last_completed: SyncRunSummaryOut | None
    last_duration_seconds: int | None
    last_outcome: str | None  # SUCCESS | FAILED | null
    state: str  # running | failed | delayed | paused | not_configured | ok


class AuditTimelineEntryOut(BaseModel):
    """
    Read-only, derived merge of real AuditEvent rows (manual admin
    actions, including manual sync triggers) and synthesized entries for
    scheduled SyncRun rows (which can never get a real AuditEvent row -
    actor_user_id is a NOT-NULL FK to users.id and a scheduled run has no
    human actor to attribute one to, fake/synthetic users are forbidden).
    Nothing here is persisted - see GET /admin/audit-timeline.
    """

    id: str  # e.g. f"audit:{audit_event.id}" or f"sync:{sync_run.id}"
    timestamp: datetime
    actor_type: str  # "user" | "system"
    actor_label: str
    action_label: str
    # Raw action key, e.g. "role.granted" - None only for a synthesized
    # scheduled-sync entry, which has no backing AuditEvent row at all.
    action: str | None = None
    # UI display category ("users_access" | "sync_operations" |
    # "dashboard_content") - a presentational grouping computed by
    # audit_action_category(), always present (synthesized entries are
    # always "sync_operations"). Independent of, and never a substitute
    # for, the operational_audit.view/security_audit.view permission gate.
    category: str = "users_access"
    source: str | None  # "scheduled" | "manual" | None (None for non-sync audit events)
    mode: str | None
    status: str | None
    run_id: uuid.UUID | None
    correlation_id: str | None
    target_type: str
    target_id: str
    # Human-readable form of (target_type, target_id) - see
    # AuditEventOut.target_label. None only when the entry has no target.
    target_label: str | None = None
    duration_seconds: float | None
    details: dict


class AuditTimelineOut(BaseModel):
    """Paginated, filtered response for GET /admin/audit-timeline - mirrors
    DataExplorerRowsOut's total/page/page_size shape."""

    entries: list[AuditTimelineEntryOut]
    total: int
    page: int
    page_size: int
    # Per-category row counts under the caller's permission filter and the
    # other active filters (actor/date/search), but ignoring the `category`
    # filter itself - drives the category tab badges without an N+1.
    category_counts: dict[str, int]
    # Keyset cursor for the next page - only set for the default
    # (timestamp, desc) sort when more rows remain; None otherwise.
    next_cursor: str | None = None


class CreatePreassignmentRequest(BaseModel):
    email: str
    intended_role: str  # CLIENT_USER | CLIENT_MANAGER | DIJI_CS | PORTAL_ADMIN
    client_id_hint: uuid.UUID | None = None
    # Only "ADD" is honoured this release (additive access). REPLACE /
    # RESTRICT are reserved and rejected by the endpoint.
    mode: str = "ADD"
    # Set true to deliberately reopen a CONVERTED row (otherwise a create
    # for an already-converted email is refused with 409).
    reopen: bool = False
    # Required (and ONLY meaningful) when intended_role == CLIENT_MANAGER -
    # CLIENT_WIDE | TEAM_SCOPED. Deliberately has no default: an admin must
    # choose explicitly (never silently defaulted to Client-wide). Must be
    # omitted/null for every other role.
    manager_scope: str | None = None
    # Required, non-empty when manager_scope == TEAM_SCOPED; must be empty
    # otherwise. Every id must be an active employee currently associated
    # with client_id_hint (enforced server-side in the repository layer).
    employee_ids: list[uuid.UUID] = Field(default_factory=list)


class PreassignmentTeamMemberOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    display_name: str
    status: str


class PreassignmentOut(BaseModel):
    id: uuid.UUID
    email: str
    intended_role: str
    client_id_hint: str | None
    client_name: str | None = None
    status: str
    mode: str = "ADD"
    manager_scope: str | None = None
    converted_at: datetime | None = None
    team_members: list[PreassignmentTeamMemberOut] = Field(default_factory=list)


class PatchPreassignmentRequest(BaseModel):
    status: str  # APPROVED | REJECTED | PENDING (PENDING = reopen a CONVERTED row)


class PatchPreassignmentTeamRequest(BaseModel):
    """
    Edits a PENDING/APPROVED Team-scoped pre-assignment's selected team
    before first-login conversion. Full-replace semantics (the endpoint
    diffs against the current ACTIVE set) - never accepted against a
    CONVERTED or REJECTED row.
    """

    manager_scope: str | None = None  # optional scope change, CLIENT_WIDE | TEAM_SCOPED
    employee_ids: list[uuid.UUID] = Field(default_factory=list)


class CreateAnnouncementRequest(BaseModel):
    title: str
    subtitle: str = ""
    cta_label: str = ""
    cta_url: str = ""
    image_url: str = ""
    alt_text: str = ""
    attachment_url: str = ""
    attachment_name: str = ""
    attachment_mime: str = ""
    display_area: str  # Hero | News
    sort_order: int = 0
    is_active: bool = True
    start_date: date | None = None
    end_date: date | None = None

    _validate_cta_url = field_validator("cta_url")(_validate_optional_url)
    _validate_image_url = field_validator("image_url")(_validate_optional_url)
    _validate_attachment_url = field_validator("attachment_url")(_validate_optional_url)
    _sanitize_title = field_validator("title")(_sanitize_rich_text_field)
    _sanitize_subtitle = field_validator("subtitle")(_sanitize_rich_text_field)


class UpdateAnnouncementRequest(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    cta_label: str | None = None
    cta_url: str | None = None
    image_url: str | None = None
    alt_text: str | None = None
    attachment_url: str | None = None
    attachment_name: str | None = None
    attachment_mime: str | None = None
    display_area: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("cta_url", "image_url", "attachment_url")
    @classmethod
    def _validate_url_when_present(cls, value: str | None) -> str | None:
        return None if value is None else _validate_optional_url(value)

    @field_validator("title", "subtitle")
    @classmethod
    def _sanitize_rich_text_when_present(cls, value: str | None) -> str | None:
        return None if value is None else sanitize_rich_text(value)


class AnnouncementAdminOut(BaseModel):
    id: uuid.UUID
    title: str
    subtitle: str
    cta_label: str
    cta_url: str
    image_url: str
    alt_text: str
    attachment_url: str
    attachment_name: str
    attachment_mime: str
    display_area: str
    sort_order: int
    is_active: bool
    start_date: date | None
    end_date: date | None
    # Last modification time (TimestampMixin.updated_at) - surfaced so the
    # Dashboard Content table can offer an "updated" sort column (plan §10).
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# Derived Access Control Centre (see docs/architecture/DERIVED_ACCESS_CONTROL_CENTRE.md)
# ---------------------------------------------------------------------------


class DerivedAccessStatusOut(BaseModel):
    # Plain-English status is the primary display; the rest is technical
    # detail for the "why"/audit panel.
    display_state: str  # Active | Paused | Reconciliation required | Error
    phase: str  # NEW | RECONCILED | ACTIVE | PAUSED (raw state machine)
    auto_maintenance_enabled: bool
    read_enabled: bool
    sync_reconcile_enabled: bool
    login_reconcile_enabled: bool
    config_source: str  # emergency_override | database | deployment_default
    emergency_disable_active: bool
    environment: str
    # True when the caller has an active View-As session - every mutating
    # action is blocked (require_no_active_view_as -> 403), so the can_*
    # flags below are all False and the UI greys the buttons out.
    view_as_active: bool = False
    # The exact phrase POST /activate requires in its body when the server
    # is Production; "" in every other environment. The UI reads this
    # rather than hard-coding the string, so the two can never drift.
    activation_confirmation_phrase: str = ""
    last_reconcile_at: datetime | None
    last_reconcile_actor_id: uuid.UUID | None
    last_reconcile_summary: dict = {}
    # Which guided-workflow actions are currently allowed, so the UI can
    # enable/disable buttons without re-deriving the rules (the backend
    # still enforces them).
    can_preview: bool
    can_reconcile: bool
    can_activate: bool
    can_pause: bool
    can_enable_auto_maintenance: bool
    can_emergency_rollback: bool


class DerivedAccessActionResultOut(BaseModel):
    ok: bool
    status: DerivedAccessStatusOut
    # Populated by preview / reconcile only.
    reconcile_result: dict | None = None
    message: str = ""


class DerivedAccessActivateRequest(BaseModel):
    # Required to equal ACTIVATE_CONFIRMATION_PHRASE when the server's
    # environment is Production; ignored elsewhere.
    confirmation: str = ""


class SetAutoMaintenanceRequest(BaseModel):
    enabled: bool


# --------------------------------------------------------------------------- #
# Management Overview summary (GET /admin/overview-summary)                    #
# --------------------------------------------------------------------------- #
# Server-composed, permission-scoped. Every optional block is present ONLY
# when the caller holds the permission that section requires - a block the
# caller may not see is None (never populated), so the payload itself never
# carries out-of-scope data. Replaces the old Overview pattern of deriving
# counts client-side from full /admin/{users,clients,employees,relationships,
# audit-events,sync-runs} lists fetched up front.


class OverviewStatusOut(BaseModel):
    environment: str
    version: str
    git_sha: str
    build_id: str
    migration: str | None


class OverviewAlertOut(BaseModel):
    level: str  # "info" | "warn" | "danger"
    code: str
    message: str
    # Management category id the CTA should open, or None for an
    # informational alert with no action (e.g. a deployment mismatch).
    cta_category: str | None = None


class OverviewRelationshipsByRole(BaseModel):
    client_user: int = 0
    client_manager_wide: int = 0
    client_manager_team: int = 0
    diji_cs: int = 0
    business_partner: int = 0


class OverviewAccessOut(BaseModel):
    active_users: int
    active_clients: int
    active_employees: int
    pending_preassignments: int
    relationships_by_role: OverviewRelationshipsByRole


class OverviewSyncOut(BaseModel):
    last_status: str | None = None
    last_mode: str | None = None
    last_started_at: datetime | None = None
    last_completed_at: datetime | None = None
    scheduler_enabled: bool = False
    consecutive_failures: int = 0
    # Selected top-level counts from the newest run's step_results, if any.
    last_run_counts: dict = {}


class OverviewDerivedAccessOut(BaseModel):
    phase: str
    display_state: str
    active_grants: int
    quarantined_users: int
    last_reconcile_at: datetime | None = None


class OverviewAuditEntryOut(BaseModel):
    id: str
    action: str | None
    action_label: str
    actor_label: str
    target_label: str | None
    # Display name of the role/permission a role/permission event concerned
    # (never PII - the audit `details` blob itself is not exposed here).
    subject_label: str | None = None
    created_at: datetime
    category: str


class OverviewContentOut(BaseModel):
    hero_count: int
    news_count: int
    expired_still_active: int
    # Distribution for the Overview widget's compact stacked bar.
    active: int = 0
    scheduled: int = 0
    expiring_soon: int = 0  # active, end_date within the next 7 days
    expired: int = 0  # same rows as expired_still_active (kept for the widget)
    inactive: int = 0
    needs_attention: int = 0  # expired-still-active + image-without-alt + CTA-url-without-scheme


class OverviewImpersonationOut(BaseModel):
    active_target_email: str | None = None
    active_expires_at: datetime | None = None


class OverviewInvitationsOut(BaseModel):
    """Present only for a caller with portal_invitations.manage."""

    total: int = 0
    ready_to_send: int = 0
    submitted: int = 0
    send_failed: int = 0
    entra_unmatched: int = 0
    logged_in: int = 0
    revoked: int = 0
    # send_failed + entra_unmatched - drives the tab badge, clears at 0.
    needs_attention: int = 0


class OverviewSummaryOut(BaseModel):
    status: OverviewStatusOut
    alerts: list[OverviewAlertOut] = []
    access: OverviewAccessOut | None = None
    sync: OverviewSyncOut | None = None
    derived_access: OverviewDerivedAccessOut | None = None
    audit_recent: list[OverviewAuditEntryOut] | None = None
    content: OverviewContentOut | None = None
    impersonation: OverviewImpersonationOut | None = None
    invitations: OverviewInvitationsOut | None = None
    # Present only for a caller with access.manage: how many portal users
    # currently hold at least one direct (per-user) permission grant.
    direct_grant_user_count: int | None = None


# --------------------------------------------------------------------------- #
# Per-user additive entitlements (Phase 5)                                     #
# --------------------------------------------------------------------------- #


class PermissionCatalogueEntryOut(BaseModel):
    key: str
    description: str
    # Assignable role keys whose default set includes this permission.
    granted_by_roles: list[str]
    # True when this key may be granted to an individual user via
    # POST /admin/users/{id}/permissions (i.e. it is a non-baseline
    # Management capability). The four baseline *.view keys are False.
    directly_grantable: bool
    # Held implicitly by every active user (dashboard/staff/leave/calendar .view).
    is_baseline: bool = False
    # Why directly_grantable is False: "baseline" | "legacy" |
    # "portal_administrator_only"; None when grantable.
    not_grantable_reason: str | None = None
    # Legacy keys only: the granular keys to grant instead.
    replaced_by: list[str] = []


class PermissionCatalogueOut(BaseModel):
    permissions: list[PermissionCatalogueEntryOut]
    roles: dict[str, str]  # role key -> display name


class DirectGrantOut(BaseModel):
    permission_key: str
    granted_by_label: str | None = None
    granted_at: datetime
    reason: str
    # revoked_at is None for an active grant; a revoked row is still returned
    # so the panel can show history.
    revoked_at: datetime | None = None
    revoked_by_label: str | None = None


class EffectiveAccessOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    is_portal_admin: bool
    roles: list[str]
    # Permissions the caller's roles grant (baseline excluded).
    role_permissions: list[str]
    # Active direct per-user grants (keys only - full rows in direct_grants).
    direct_permissions: list[str]
    direct_grants: list[DirectGrantOut]
    # The final union actually enforced (baseline + role + direct, or every
    # permission for an is_portal_admin holder).
    effective_permissions: list[str]


class GrantPermissionRequest(BaseModel):
    permission_key: str
    reason: str

    @field_validator("reason")
    @classmethod
    def _reason_required(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("reason is required for a direct permission grant")
        if len(v) > 512:
            raise ValueError("reason must be 512 characters or fewer")
        return v


# --------------------------------------------------------------------------- #
# Audit retention (Phase 7 - policy + hot-path only)                          #
# --------------------------------------------------------------------------- #

_MIN_HOT_DAYS = 30
_MAX_HOT_DAYS = 3650
_MIN_COLD_DAYS = 0
_MAX_COLD_DAYS = 7300


class AuditRetentionConfigOut(BaseModel):
    auth_hot_days: int
    admin_hot_days: int
    operational_hot_days: int
    auth_cold_days: int
    admin_cold_days: int
    operational_cold_days: int
    cold_enabled: bool
    archive_destination: str
    # Deployment state of the archive+purge job (read-only, from Settings).
    job_enabled: bool
    archive_adapter_configured: bool
    last_archived_at: datetime | None = None
    last_purged_at: datetime | None = None
    updated_by_label: str | None = None
    updated_at: datetime | None = None
    last_reviewed_at: datetime | None = None


class UpdateAuditRetentionConfigRequest(BaseModel):
    auth_hot_days: int | None = None
    admin_hot_days: int | None = None
    operational_hot_days: int | None = None
    auth_cold_days: int | None = None
    admin_cold_days: int | None = None
    operational_cold_days: int | None = None
    cold_enabled: bool | None = None
    archive_destination: str | None = None

    @field_validator("auth_hot_days", "admin_hot_days", "operational_hot_days")
    @classmethod
    def _hot_days_range(cls, v: int | None) -> int | None:
        if v is None:
            return v
        if not (_MIN_HOT_DAYS <= v <= _MAX_HOT_DAYS):
            raise ValueError(f"hot-window days must be between {_MIN_HOT_DAYS} and {_MAX_HOT_DAYS}")
        return v

    @field_validator("auth_cold_days", "admin_cold_days", "operational_cold_days")
    @classmethod
    def _cold_days_range(cls, v: int | None) -> int | None:
        if v is None:
            return v
        if not (_MIN_COLD_DAYS <= v <= _MAX_COLD_DAYS):
            raise ValueError(f"cold-window days must be between {_MIN_COLD_DAYS} and {_MAX_COLD_DAYS}")
        return v

    @field_validator("archive_destination")
    @classmethod
    def _dest_len(cls, v: str | None) -> str | None:
        if v is not None and len(v) > 256:
            raise ValueError("archive_destination must be 256 characters or fewer")
        return v


class AuditHoldOut(BaseModel):
    id: uuid.UUID
    scope_kind: str
    scope_value: str
    reason: str
    placed_by_label: str | None = None
    placed_at: datetime
    released_by_label: str | None = None
    released_at: datetime | None = None
    active: bool


class CreateAuditHoldRequest(BaseModel):
    scope_kind: str
    scope_value: str = ""
    reason: str

    @field_validator("reason")
    @classmethod
    def _reason_required(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("reason is required to place an audit hold")
        return v


class RetentionJobRunRequest(BaseModel):
    dry_run: bool = True
    batch_limit: int = 500

    @field_validator("batch_limit")
    @classmethod
    def _limit_range(cls, v: int) -> int:
        if not (1 <= v <= 5000):
            raise ValueError("batch_limit must be between 1 and 5000")
        return v
