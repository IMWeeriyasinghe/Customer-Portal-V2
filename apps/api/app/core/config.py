"""
Typed application settings.

Fail-closed rule (FLOW.md §9): in any environment other than "dev", startup
must fail if required Entra/production configuration is missing. Local dev
and test are the only environments allowed to run with placeholder/absent
Entra settings (e.g. against a SQLite database with auth disabled for fast
iteration) — see Settings.validate_for_environment().
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["dev", "test", "uat", "prod", "azure-dev"]

# Environment values that mean "running on Azure App Service against a real
# Azure SQL database", as opposed to a developer's own machine. Any value in
# this set rejects a sqlite DATABASE_URL outright at startup (see
# validate_for_environment) - the Azure App Service's own ENVIRONMENT app
# setting must be one of these, "azure-dev" for the dev App Service.
AZURE_HOSTED_ENVIRONMENTS = frozenset({"azure-dev", "uat", "prod"})

ContentStorageBackend = Literal["local", "azure"]

# apps/api directory (parent of app/core/) — used to make the default
# SQLite path independent of the process's current working directory, so
# `alembic upgrade head`, `uvicorn app.main:app`, and scripts run from the
# repo root all resolve to the exact same dev database file.
_API_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_SQLITE_URL = f"sqlite:///{(_API_ROOT / 'dev.db').as_posix()}"

# Repo root holds the single source of truth for the product's semantic
# version (`VERSION`, e.g. "2.1.0"). It is committed and bumped with code
# changes - never hand-set per environment. A deploy may override it via
# the APP_VERSION env var, but the file is the authoritative default so
# every build of a given commit reports the same version.
_REPO_ROOT = _API_ROOT.parent


def _read_version_file() -> str:
    try:
        return (_REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip() or "0.0.0"
    except OSError:
        return "0.0.0"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Environment = "dev"

    # Database
    database_url: str = _DEFAULT_SQLITE_URL

    # Entra ID
    entra_tenant_id: str = ""
    entra_api_audience: str = ""
    # Additional accepted "aud" values, comma-separated. Real Microsoft v2
    # access tokens for an API registered with an Application ID URI
    # commonly carry the bare client-id GUID as "aud" rather than the
    # api://<guid> URI a caller requests as its scope prefix — both are
    # legitimate, Microsoft-documented token shapes for the same API, so
    # both must be accepted explicitly (never by weakening validation to
    # "any audience", only by explicitly listing the accepted set).
    entra_accepted_audiences: str = ""
    entra_allowed_issuers: str = ""  # comma-separated
    entra_frontend_client_id: str = ""
    # Delegated scope the SPA must have requested and the API must find in
    # the access token's "scp" claim (e.g. "access_as_user"). Empty disables
    # the check — every real deployment should set this.
    entra_required_scope: str = "access_as_user"

    # CORS
    allowed_origins: str = "http://localhost:3000"

    # BambooHR (Gate 3)
    bamboo_company_domain: str = ""
    bamboo_api_key: str = ""

    # Feature flags
    #
    # Per-user additive entitlement layer (user_permission_grants). When True
    # (the default, everywhere), compute_permissions() folds a user's active
    # direct grants into their effective permission set - purely additive to
    # role-derived capability, never a per-user deny. Set False to disable the
    # whole layer with one setting and no redeploy: every existing grant row is
    # then ignored (rows remain, harmless), effective permissions fall back to
    # exactly role + baseline, and the admin grant/revoke endpoints 409.
    entitlements_enabled: bool = True
    # Application-session auditing (user_sessions + audit_events.app_session_id).
    # When True (the default), an authenticated request establishes/refreshes a
    # coarse session row and an auth.session_started audit event once per
    # application session. Best-effort and fully wrapped - a session-write
    # failure never breaks the request. Set False to disable the whole layer.
    session_audit_enabled: bool = True
    # Process-local throttle (seconds) for the per-request application-session
    # establish/touch in app/api/deps.py::_track_session. Within this window a
    # repeat authenticated request for the same (user, session key) skips the
    # establish/touch SELECTs entirely - the touch is itself 10-minute
    # throttled and no new session row can appear for an unchanged key, so the
    # Management screen's ~10-request fan-out stops re-running it each time.
    # 0 disables the throttle (every request runs establish/touch, the old
    # behaviour). Default matches SESSION_TOUCH_INTERVAL.
    session_track_request_throttle_seconds: int = 600
    # Global idle application-session sweep on the scheduler (every 30 min):
    # closes user_sessions rows idle past SESSION_MAX_IDLE. Replaces the lazy
    # per-request sweep get_current_user used to run. OFF by default so test /
    # local behaviour is unchanged (a Settings() built without this stays
    # exactly as before); set SESSION_IDLE_SWEEP_ENABLED=true in the deployed
    # environments. Only takes effect where the scheduler is already running
    # (BAMBOO_SYNC_SCHEDULER_ENABLED or AUDIT_RETENTION_JOB_ENABLED).
    session_idle_sweep_enabled: bool = False
    # Global expired View-As session sweep on the scheduler (every 30 min):
    # closes view_as_sessions rows whose expires_at has passed but were
    # never explicitly exited (closed tab, cleared storage, different
    # device) - previously these lingered forever and could wrongly block
    # a Portal Administrator's next "Start view-as" with a false "already
    # active" 409 (2.3.2 fix). OFF by default, same safe-rollout convention
    # as SESSION_IDLE_SWEEP_ENABLED above; set VIEW_AS_SWEEP_ENABLED=true in
    # the deployed environments. Only takes effect where the scheduler is
    # already running (BAMBOO_SYNC_SCHEDULER_ENABLED or
    # AUDIT_RETENTION_JOB_ENABLED) - same as the idle sweep. Independent of
    # start_view_as's own inline expired-session close (app/services/
    # view_as_lifecycle.py), which already prevents the false block
    # regardless of this setting; the sweep is a proactive complement, not
    # a prerequisite for the fix.
    view_as_sweep_enabled: bool = False
    # Process-local TTL (seconds) for GET /admin/overview-summary. The summary
    # is ~20-30 sequential COUNT/GROUP BY queries; within this window an
    # identical request (same effective permission set + View-As target) is
    # served from a small in-process cache. A caller that needs the current
    # value after a mutation passes ?fresh=1 (the Management console does this
    # on its post-mutation refresh). 0 disables the cache.
    overview_summary_cache_seconds: int = 15
    # Audit retention archive+purge job (app/services/audit_retention.py).
    # OFF by default everywhere. A physical audit-row delete only happens when
    # this AND audit_retention_config.cold_enabled are both on, and only after
    # the archive step verifies (row count + checksum). A dry run works
    # regardless. Wired to the scheduler but inert until enabled.
    audit_retention_job_enabled: bool = False
    # Directory for the local-file cold-store adapter (the mock/local adapter -
    # a real Azure Blob container is blocked pending approval). Empty => the
    # live job refuses; a dry run still works.
    audit_archive_local_dir: str = ""

    # --- Portal Invitations (2.3.0) ---
    # Which MailTransport actually sends. "null" (default everywhere) logs +
    # writes to a dev_outbox file and sends NOTHING. "graph" uses Microsoft
    # Graph Mail.Send via the API managed identity + a shared mailbox - it
    # stays inert until IT completes the prerequisites (mailbox + Graph
    # app permission + admin consent) and this is set.
    mail_transport: str = "null"
    # Even the graph transport refuses any recipient not on this
    # comma-separated allowlist (emails or @domains) unless
    # mail_allowlist_disabled is true - so no environment can accidentally
    # email the ~345 guests. The first and only permitted live recipient is
    # the explicitly allowlisted Gmail test address.
    mail_allowlist: str = ""
    mail_allowlist_disabled: bool = False
    # The shared mailbox the graph transport draft-then-sends from
    # (proposed customerportal@dijitalteam.com, pending IT).
    mail_shared_mailbox: str = ""
    # "From" display name supplied on invitation and mail-delivery-test
    # emails (MAIL_FROM_NAME) - the single agreed identity across Dev/UAT/
    # Prod is "Diji App Notifications" for appassistant@dijitalteam.com.
    # Microsoft 365 / Exchange Online overrides this with the shared
    # mailbox's own Entra/Exchange directory displayName at delivery for
    # this mailbox - confirmed live (docs/releases/ENVIRONMENT_RELEASES.md, the
    # 2026-09-11/12 entry) - so the mailbox's own displayName must be kept
    # in sync with this setting; see docs and the sender-name test.
    mail_from_name: str = "Dijital Team Customer Portal"
    # Server-side invitation delivery policy (never taken from a request):
    #   "internal_allowlist" - Dev/UAT: only send to recipients explicitly
    #       enabled on the effective allowlist. UAT additionally requires the
    #       recipient's parsed domain to equal dijitalteam.com.
    #   "production"        - Prod: send to any eligible portal recipient
    #       (internal or external); allowlist/domain are not a gate, but
    #       authz + confirmation + eligibility + audit + idempotency still are.
    # Fail closed: an empty or unrecognised value BLOCKS every send.
    mail_invitation_policy: str = ""
    # Directory the null transport writes its dev_outbox_*.json files to.
    mail_dev_outbox_dir: str = ""
    # The ONE public portal origin an invitation email links to - used
    # verbatim for both the CTA button href and the visible fallback
    # hyperlink. Set explicitly per deployed environment:
    #   azure-dev : https://customerportal-dev.dijitalteam.com
    #   uat       : https://customerportal-uat.dijitalteam.com
    #   prod      : https://customerportal.dijitalteam.com
    # It is NEVER derived from the request Host / Origin / X-Forwarded-Host
    # headers, and NEVER from ALLOWED_ORIGINS (deriving it from the first
    # allowed origin is how a raw *.azurewebsites.net link used to leak into
    # the email). Local dev / test fall back to http://localhost:3000; a
    # deployed environment must set it explicitly. An unset or invalid value
    # makes the invitation send path (and the preview) fail closed
    # (app/api/v1/invitations.py) - an email with a wrong link is never sent.
    portal_public_url: str = ""
    # Refuse a resend while status is submitted/first_login_completed and
    # sent_at is within this many hours, unless a Portal Administrator
    # passes force=true.
    invitation_resend_cooldown_hours: float = 24.0
    # Hard cap on one bulk send.
    invitation_send_batch_max: int = 25

    # --- Entra directory match (2.13.0) ---
    # Off by default everywhere, same fail-safe-default philosophy as
    # bamboo_sync_scheduler_enabled below - an environment opts in
    # explicitly once the managed identity's Graph User.Read.All
    # application permission has been admin-consented (see
    # app/integrations/graph/directory_client.py). The manual "Refresh
    # directory" admin action always works regardless of this flag; this
    # only gates the unattended scheduled tick (app/services/scheduler.py).
    entra_directory_sync_enabled: bool = False

    # --- Mail delivery test (2.3.1) ---
    # A Portal Administrator-only diagnostic that sends a fixed, non-
    # invitation email to an arbitrary address to verify the configured mail
    # channel actually works - deliberately separate from the invitation
    # eligibility pipeline (no Eligible Recipients row, no Entra guest, no
    # portal invitation is ever created by this path). Off by default; each
    # environment opts in explicitly.
    mail_delivery_test_enabled: bool = False
    # "internal_allowlist" (Dev/UAT: reuses the same effective allowlist as
    # invitations) or "admin_any_recipient" (Prod: any recipient, subject to
    # the confirmation dialog). Fail closed: empty/unrecognised blocks every
    # request, same philosophy as mail_invitation_policy.
    mail_delivery_test_policy: str = ""
    # Per-administrator cooldown and rolling caps - independent of the
    # invitation resend cooldown.
    mail_delivery_test_cooldown_seconds: int = 60
    mail_delivery_test_hourly_limit: int = 5
    mail_delivery_test_daily_limit: int = 20

    enable_bamboo_sync_writes: bool = False
    # Off by default everywhere (local dev, test, and a freshly-provisioned
    # environment) - an environment opts in explicitly once BambooHR sync
    # has been verified working there, same fail-safe-default philosophy
    # as enable_bamboo_sync_writes above. When on, still only ever performs
    # a LIVE write if enable_bamboo_sync_writes is ALSO true - otherwise
    # each scheduled tick runs a harmless dry run (see app/services/
    # scheduler.py).
    bamboo_sync_scheduler_enabled: bool = False
    # LEGACY / IGNORED - never read by the scheduler (the schedule has been a
    # fixed-clock CronTrigger since the restart-triggered-write fix). Kept
    # only so an environment still carrying BAMBOO_SYNC_INTERVAL_HOURS does
    # not fail validation. Use the two cron settings below instead.
    bamboo_sync_interval_hours: float = 6.0
    # Fixed wall-clock schedule (UTC) for the scheduled BambooHR sync (v2.28.0,
    # CP-01). APScheduler CronTrigger field syntax. Defaults preserve the
    # existing 00:00/06:00/12:00/18:00 UTC schedule; Production sets
    # HOUR="*" MINUTE="0,30". An invalid value logs a warning and falls back
    # to these defaults - it never stops the application.
    bamboo_sync_cron_hour: str = "0,6,12,18"
    bamboo_sync_cron_minute: str = "0"

    # --- Back of House exclusion (v2.28.0, CP-02) ---
    # Off by default. Enabled per environment only after the Department
    # backfill has been validated (see docs/plans/CP_PRIORITY_REQUIREMENTS_INVESTIGATION.md).
    # When on, employees whose BambooHR Department is "Dijital Team" - and any
    # employee whose Department has not yet been synced (NULL) - are hidden
    # from everyone without employees.back_of_house.view.
    back_of_house_exclusion_enabled: bool = False

    # --- Team Member Leave Approval (v2.28.0, CP-03) ---
    # Four independent controls, all off by default in every environment.
    # UI flag gates the Leave Approvals endpoints + tab; notifications flag
    # gates both queueing AND delivery of approval emails; write-back flag
    # gates every real BambooHR approval/denial POST.
    leave_approval_ui_enabled: bool = False
    leave_approval_notifications_enabled: bool = False
    bamboo_leave_writeback_enabled: bool = False
    # Shared-tenant safety: comma-separated BambooHR time-off request ids.
    # When ENVIRONMENT != prod, write-back is refused for every request NOT
    # in this list (an empty list therefore refuses all non-prod writes).
    # In prod a non-empty list also restricts writes to those ids.
    bamboo_leave_writeback_test_request_ids: str = ""
    # v2.29.0 approval provenance. Off by default: when on, the post-sync
    # leave approval step reads BambooHR's GET /meta/users (read-only, cached
    # for BAMBOO_USER_DIRECTORY_TTL_MINUTES) so an externally observed
    # decision can be classified "bamboohr" with a resolvable approver. Off,
    # every decision the portal did not verifiably make stays "unverified".
    bamboo_user_directory_enabled: bool = False
    bamboo_user_directory_ttl_minutes: int = 360
    # The BambooHR USER id the portal's API key acts as. A change last made by
    # this id is the integration itself, never classified as a BambooHR human.
    bamboo_integration_user_id: str = ""
    # v2.29.0 DEV acceptance testing: synthetic "[Synthetic]" client,
    # employees and SYN- requests handled ONLY by a simulated BambooHR client.
    # Hard-refused in uat/prod regardless of this value
    # (see app/services/leave_approval_synthetic.py).
    leave_approval_synthetic_data_enabled: bool = False

    # Derived-access (automatic Business Partner / Client Manager) kill
    # switches - all three default OFF in every environment. They are
    # independent and are NEVER inherited from enable_bamboo_sync_writes or
    # each other. Enablement sequence (see docs/architecture/DERIVED_ACCESS_IMPLEMENTATION.md):
    #   1. deploy with all three false (no behavioural change)
    #   2. run an explicit dry run (always available to an admin, no writes)
    #   3. DERIVED_ACCESS_SYNC_RECONCILE_ENABLED  -> one controlled full materialisation
    #   4. DERIVED_ACCESS_READ_ENABLED            -> scope() starts honouring grants
    #   5. DERIVED_ACCESS_LOGIN_RECONCILE_ENABLED -> per-login narrow reconcile
    #
    # When derived_access_read_enabled is False, compute_scope() ignores
    # every derived grant (direct/admin/pre-assignment access is unchanged)
    # and /api/v1/me never claims derived BP/CM access.
    derived_access_read_enabled: bool = False
    # When False, authentication / provisioning never runs reconcile_user()
    # - no derived grant is created, reactivated, verified or revoked on a
    # login or any ordinary authenticated request. Pre-assignment
    # conversion is separate and continues per its own approved behaviour.
    derived_access_login_reconcile_enabled: bool = False
    # When False, a scheduled or manually-triggered LIVE sync skips the
    # materialised derived-access reconciliation stage entirely
    # (step_results["derived_access"]["status"] == "disabled"); ordinary
    # employee/client/assignment/leave sync is unaffected. An explicit
    # admin dry-run diagnostic path stays available regardless.
    derived_access_sync_reconcile_enabled: bool = False
    # Break-glass kill switch, independent of everything else in this
    # section. When True, derived Business Partner / Client Manager access
    # is fully OFF (read, sync-reconcile, login-reconcile) regardless of
    # the three flags above AND regardless of the database-backed
    # operational config (app/services/derived_access_config.py) - a
    # database row can never re-enable derived access while this is set.
    # Intended for an emergency where a fast, source-controlled-only
    # rollback is needed without depending on database access at all.
    derived_access_emergency_disable: bool = False

    # Calendar: public-holiday ICS feed. Legacy proxied this exact feed
    # (https://www.officeholidays.com/ics/sri-lanka) through a Power
    # Automate URL with a hardcoded live SAS signature - a secret shipped
    # to every browser (docs/qa/CALENDAR_PARITY.md). V2 fetches the same
    # public feed directly, server-side; no secret is involved (plain
    # unauthenticated GET), and the URL lives in settings only so it can
    # be swapped/disabled without a code change.
    public_holiday_ics_url: str = "https://www.officeholidays.com/ics/sri-lanka"

    # Local-development Content Management image storage (Gate 5 UAT
    # remediation). Never stores raw image blobs in SQL - files live on
    # disk, only a served URL is persisted on the announcement row.
    # Production is expected to swap this for Azure Blob Storage (see
    # docs/releases/DELIVERY_STATUS.md for the documented env-var/container design);
    # this setting is the local-dev/UAT stand-in only.
    announcement_media_dir: str = str(_API_ROOT / "data" / "media" / "announcements")
    announcement_media_max_bytes: int = 5 * 1024 * 1024
    announcement_attachment_max_bytes: int = 10 * 1024 * 1024

    # Content storage backend selection (see app/services/content_storage.py).
    # "local" (default) preserves today's on-disk behavior for local dev/UAT.
    # "azure" serves the same MEDIA_URL_PREFIX-based URLs but backs them with
    # Azure Blob Storage, authenticated via the App Service's system-assigned
    # managed identity (DefaultAzureCredential) - never an account key or
    # connection string. account_name/container_name are required whenever
    # the backend is "azure" (enforced in validate_for_environment below).
    content_storage_backend: ContentStorageBackend = "local"
    azure_storage_account_name: str = ""
    azure_storage_container_name: str = ""

    # Client Services brochures/documents (v2.16.0). A SEPARATE private store
    # from the announcement media above, so GET /dashboard/media/{filename}
    # (any authenticated user) can never reach a client's document: azure
    # backend -> its own container in the same storage account; local
    # backend -> its own directory. Only the authorization-checked
    # /client-documents endpoints read from it.
    client_documents_enabled: bool = True
    client_documents_container_name: str = "portal-client-documents"
    client_documents_dir: str = str(_API_ROOT / "data" / "client-documents")
    client_document_max_bytes: int = 20 * 1024 * 1024

    # Merchandise catalogue (v2.20.0). Two MORE private stores, separate from
    # the announcement media and the client documents, so each has its own
    # access policy and lifecycle: product photographs / size guides
    # (Management-uploaded, shown to eligible customers) and customer branding
    # artwork (confidential to the requesting client and Dijital staff). Only
    # the authorization-checked merchandise endpoints read from them.
    merchandise_images_container_name: str = "portal-merchandise-images"
    merchandise_images_dir: str = str(_API_ROOT / "data" / "merchandise-images")
    merchandise_image_max_bytes: int = 5 * 1024 * 1024
    merchandise_image_max_dimension: int = 6000
    merchandise_artwork_container_name: str = "portal-merchandise-artwork"
    merchandise_artwork_dir: str = str(_API_ROOT / "data" / "merchandise-artwork")
    merchandise_artwork_max_bytes: int = 10 * 1024 * 1024
    # Unattached artwork (uploaded, request never submitted) older than this
    # is removed by the scheduler's cleanup sweep.
    merchandise_artwork_orphan_hours: int = 24

    # Merchandise requests -> HubSpot tickets (v2.17.0). Server-side only; the
    # token never reaches a browser, a log line or an API response.
    #   HUBSPOT_TRANSPORT=null    -> requests are recorded (RECORDED_ONLY), no
    #                               HTTP call is ever made. The default, and
    #                               the only value Dev may use unless
    #                               HUBSPOT_ALLOW_IN_DEV is explicitly true.
    #   HUBSPOT_TRANSPORT=hubspot -> POST /crm/v3/objects/tickets with the
    #                               pipeline/stage below (fails closed at
    #                               startup if any of them is missing).
    merchandise_requests_enabled: bool = True
    merchandise_disabled_items: str = ""
    merchandise_max_requests_per_user_per_hour: int = 10
    hubspot_transport: Literal["null", "hubspot"] = "null"
    hubspot_allow_in_dev: bool = False
    # Marks every ticket "[TEST - CUSTOMER PORTAL V2]" with an
    # integration-validation banner. Required outside prod: the HubSpot
    # credential is shared with a Production integration, so a DEV/UAT ticket
    # must never be mistakable for a real customer request (v2.20.1).
    hubspot_test_tickets: bool = False
    hubspot_api_base_url: str = "https://api.hubapi.com"
    hubspot_access_token: SecretStr = SecretStr("")
    hubspot_ticket_pipeline_id: str = ""
    hubspot_ticket_stage_id: str = ""
    hubspot_ticket_owner_id: str = ""
    # v2.21.0: when set, the Management HubSpot check confirms the credential
    # belongs to this portal (guards against a wrong-account key).
    hubspot_expected_portal_id: str = ""
    # v2.21.0: best-effort Contact/Company association after a ticket is
    # created (exact single matches only; nothing is ever created).
    hubspot_link_records: bool = True
    hubspot_link_timeout_seconds: float = 5.0
    # v2.21.0: comma-separated requester emails allowed to create LIVE tickets.
    # Outside prod it is required whenever HUBSPOT_TRANSPORT=hubspot, so a
    # controlled test can never be triggered by an unrelated user: anyone not
    # listed is recorded only, exactly as with HUBSPOT_TRANSPORT=null. Refused
    # in prod. Empty = no restriction (only reachable in prod or with null).
    hubspot_live_requesters: str = ""
    # Custom single-line-text ticket property holding the portal reference
    # (MR-XXXXXXXX), used to reconcile an ambiguous outcome. Blank -> fall
    # back to searching the subject, where the reference is also embedded.
    hubspot_request_reference_property: str = "portal_request_reference"
    hubspot_timeout_seconds: float = 10.0
    # A PENDING request older than this is no longer "in progress" - its
    # outcome is unknown and it is treated as UNCERTAIN (never blind-retried).
    merchandise_inflight_seconds: int = 60
    # v2.25.0: read-only HubSpot fulfilment sync. Independent of
    # HUBSPOT_TRANSPORT - disabling ticket creation does not disable sync, and
    # vice versa. Must default False so DEV never syncs without explicit opt-in.
    hubspot_sync_enabled: bool = False
    # Base URL of this portal (used in HubSpot ticket admin links and customer emails).
    # e.g. "https://customerportal.dijitalteam.com". Empty on local dev is fine.
    portal_base_url: str = ""

    # Whether a verified-complete sync automatically physically purges
    # confirmed-inactive (Inactive/Terminated) employee projections and
    # their dependent portal-cached records - the documented, approved
    # production behavior (see docs/releases/DELIVERY_STATUS.md). An operational
    # off-switch, not a "this feature doesn't really exist yet" flag.
    sync_physical_purge_enabled: bool = True

    # --- Build / version metadata (docs: deployment versioning) ----------
    # app_version defaults to the committed repo-root VERSION file so every
    # build of a commit reports the same semantic version; a deploy may
    # still override it via APP_VERSION. git_sha / build_id / build_time
    # are injected by the build/deploy pipeline (empty on a plain local
    # run). environment is the existing `environment` setting. None of
    # these are secret - they are exposed by GET /api/v1/version and shown
    # in the UI footer.
    app_version: str = _read_version_file()
    git_sha: str = ""
    build_id: str = ""
    build_time: str = ""
    # The deployment/release date shown in the UI footer, e.g. "2026-09-22".
    # Supplied by the release pipeline at deploy time (RELEASE_DATE) -
    # deliberately never computed from the browser's current date.
    release_date: str = ""

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def mail_allowlist_list(self) -> list[str]:
        return [e.strip().lower() for e in self.mail_allowlist.split(",") if e.strip()]

    @property
    def entra_allowed_issuers_list(self) -> list[str]:
        return [i.strip() for i in self.entra_allowed_issuers.split(",") if i.strip()]

    @property
    def entra_accepted_audiences_list(self) -> list[str]:
        """The full accepted-audience set: entra_api_audience plus any entra_accepted_audiences entries."""
        values = [self.entra_api_audience] if self.entra_api_audience else []
        values += [a.strip() for a in self.entra_accepted_audiences.split(",") if a.strip()]
        # De-duplicate while preserving order (a short, human-reviewable list).
        seen: set[str] = set()
        deduped = []
        for value in values:
            if value not in seen:
                seen.add(value)
                deduped.append(value)
        return deduped

    @model_validator(mode="after")
    def validate_for_environment(self) -> "Settings":
        deployed = self.environment in ("uat", "prod", *AZURE_HOSTED_ENVIRONMENTS)

        # The one public portal URL for invitation-email links. Normalise it
        # here; never derive it from request headers or ALLOWED_ORIGINS. Local
        # dev / test fall back to the local web origin; a deployed environment
        # that leaves it unset gets "" and the send/preview paths fail closed
        # (app/api/v1/invitations.py) rather than emailing a wrong link.
        self.portal_public_url = self.portal_public_url.strip().rstrip("/")
        if not self.portal_public_url and not deployed:
            self.portal_public_url = "http://localhost:3000"

        if deployed:
            missing = []
            if not self.entra_tenant_id:
                missing.append("ENTRA_TENANT_ID")
            if not self.entra_api_audience:
                missing.append("ENTRA_API_AUDIENCE")
            if not self.entra_allowed_issuers:
                missing.append("ENTRA_ALLOWED_ISSUERS")
            if self.database_url.startswith("sqlite"):
                missing.append(
                    "DATABASE_URL (sqlite is not permitted outside dev/test - "
                    f"environment '{self.environment}' requires an Azure SQL DATABASE_URL)"
                )
            if missing:
                raise ValueError(
                    f"Missing required production configuration for environment "
                    f"'{self.environment}': {', '.join(missing)}"
                )
        # Independent of environment: whichever content storage backend is
        # selected must be fully configured, or fail loudly at startup
        # rather than raising an opaque error on the first upload request.
        if self.content_storage_backend == "azure":
            missing_storage = []
            if not self.azure_storage_account_name:
                missing_storage.append("AZURE_STORAGE_ACCOUNT_NAME")
            if not self.azure_storage_container_name:
                missing_storage.append("AZURE_STORAGE_CONTAINER_NAME")
            if missing_storage:
                raise ValueError(
                    "CONTENT_STORAGE_BACKEND=azure requires: " + ", ".join(missing_storage)
                )
            if self.client_documents_enabled and (
                not self.client_documents_container_name
                or self.client_documents_container_name == self.azure_storage_container_name
            ):
                # Sharing the announcement container would let the
                # any-authenticated-user media proxy serve client documents.
                raise ValueError(
                    "CLIENT_DOCUMENTS_CONTAINER_NAME must be set and must differ from "
                    "AZURE_STORAGE_CONTAINER_NAME"
                )
            merch = [self.merchandise_images_container_name, self.merchandise_artwork_container_name]
            others = {self.azure_storage_container_name, self.client_documents_container_name}
            if self.merchandise_requests_enabled and (
                not all(merch) or len(set(merch)) != 2 or set(merch) & others
            ):
                # Each store's authorization model is different; sharing a
                # container would let one endpoint serve another's objects.
                raise ValueError(
                    "MERCHANDISE_IMAGES_CONTAINER_NAME and MERCHANDISE_ARTWORK_CONTAINER_NAME must be set, "
                    "differ from each other and from the announcement and client-document containers"
                )
        if self.hubspot_transport == "hubspot":
            missing_hubspot = [
                name
                for name, value in (
                    ("HUBSPOT_ACCESS_TOKEN", self.hubspot_access_token.get_secret_value()),
                    ("HUBSPOT_TICKET_PIPELINE_ID", self.hubspot_ticket_pipeline_id),
                    ("HUBSPOT_TICKET_STAGE_ID", self.hubspot_ticket_stage_id),
                )
                if not value
            ]
            if missing_hubspot:
                raise ValueError("HUBSPOT_TRANSPORT=hubspot requires: " + ", ".join(missing_hubspot))
            if self.environment in ("dev", "azure-dev", "test") and not self.hubspot_allow_in_dev:
                # Dev must never create real tickets by accident.
                raise ValueError(
                    "HUBSPOT_TRANSPORT=hubspot is refused in a dev/test environment "
                    "unless HUBSPOT_ALLOW_IN_DEV=true is set explicitly"
                )
            if self.environment != "prod" and not self.hubspot_test_tickets:
                raise ValueError(
                    "HUBSPOT_TRANSPORT=hubspot outside prod requires HUBSPOT_TEST_TICKETS=true "
                    "so tickets are marked as integration tests"
                )
            if self.environment != "prod" and not self.hubspot_live_requester_emails:
                raise ValueError(
                    "HUBSPOT_TRANSPORT=hubspot outside prod requires HUBSPOT_LIVE_REQUESTERS "
                    "(the named test requesters) so no other user can create a live ticket"
                )
        if self.environment == "prod" and self.hubspot_live_requester_emails:
            raise ValueError("HUBSPOT_LIVE_REQUESTERS is a test-only control and is refused in prod")
        return self

    @property
    def hubspot_live_requester_emails(self) -> frozenset[str]:
        return frozenset(e.strip().lower() for e in self.hubspot_live_requesters.split(",") if e.strip())

    def hubspot_requester_allowed(self, email: str | None) -> bool:
        """False only when a live-requester allowlist applies and `email` is not on it."""
        allowed = self.hubspot_live_requester_emails
        return not allowed or (email or "").strip().lower() in allowed


@lru_cache
def get_settings() -> Settings:
    return Settings()
