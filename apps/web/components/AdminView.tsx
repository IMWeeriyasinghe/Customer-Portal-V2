"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import {
  api,
  ApiError,
  type AdminClient,
  type AdminEmployee,
  type AdminUser,
  type AdminUserDetail,
  type AuditEvent,
  type Me,
  type PortalAnnouncementAdmin,
  type Preassignment,
  type Relationship,
  type SyncRun,
  type ViewAsSession,
} from "@/lib/api";
import { config } from "@/lib/config";
import {
  AccessIcon,
  AuditIcon,
  ContentIcon,
  OverviewIcon,
  SyncIcon,
  TeamAssignmentsIcon,
} from "./adminIcons";
import { AuthErrorState } from "./AuthErrorState";
import { AuthenticatedImage } from "./ui/AuthenticatedImage";
import { Combobox } from "./ui/Combobox";
import { SourceBadge } from "./ui/Badge";

/**
 * Admin information architecture (UAT remediation round 2, item 7):
 * every section keeps its existing id/form/state and stays mounted at
 * all times (never unmounted, so no in-progress edit is ever lost
 * switching categories) - only the ACTIVE category's sections are
 * visible (`hidden` attribute, which also removes a hidden section from
 * the accessibility tree and tab order for free, satisfying "hidden
 * categories are not keyboard-focusable" without extra plumbing).
 * Capability-to-category mapping (every existing capability accounted
 * for, none dropped):
 *   Overview            - new, thin: identity/status summary only
 *   Access & Relationships - admin-users, admin-relationships
 *   Team Assignments    - admin-team, admin-bp, admin-preassignments
 *   Dashboard Content   - admin-announcements
 *   Data Synchronization - admin-sync
 *   Audit & Diagnostics - admin-viewas, admin-audit
 */
const ADMIN_CATEGORIES = [
  { id: "overview", label: "Overview", description: "A quick status summary of this portal." },
  {
    id: "access",
    label: "Access & Relationships",
    description: "Manage portal users and their client relationships (Client User, Client Manager, Diji CS).",
  },
  {
    id: "team",
    label: "Team Assignments",
    description: "Team-scoped manager assignments, Diji BP assignments, and portal preassignments.",
  },
  {
    id: "content",
    label: "Dashboard Content",
    description: "Manage the Dashboard hero carousel and news feed, including images and attachments.",
  },
  {
    id: "sync",
    label: "Data Synchronization",
    description: "Trigger and review BambooHR synchronization runs.",
  },
  {
    id: "audit",
    label: "Audit & Diagnostics",
    description: "Audited view-as sessions and the portal's audit event history.",
  },
] as const;

type AdminCategoryId = (typeof ADMIN_CATEGORIES)[number]["id"];

const ADMIN_CATEGORY_ICONS: Record<AdminCategoryId, (props: { className?: string }) => React.JSX.Element> = {
  overview: OverviewIcon,
  access: AccessIcon,
  team: TeamAssignmentsIcon,
  content: ContentIcon,
  sync: SyncIcon,
  audit: AuditIcon,
};

const SECTION_CATEGORY: Record<string, AdminCategoryId> = {
  "admin-users": "access",
  "admin-relationships": "access",
  "admin-team": "team",
  "admin-bp": "team",
  "admin-preassignments": "team",
  "admin-announcements": "content",
  "admin-viewas": "audit",
  "admin-sync": "sync",
  "admin-audit": "audit",
};

const ASSIGNMENT_TYPES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS"];
const MANAGER_SCOPES = ["CLIENT_WIDE", "TEAM_SCOPED"];
// DIJI_BP intentionally excluded - a preassignment can only carry a
// client_id_hint, but a Diji BP relationship targets an employee, so it
// could never actually activate on first login (see admin.py's
// _VALID_PREASSIGNMENT_ROLES for the full explanation). Use the
// Employee Support Relationships (BP assignment) form for an
// already-provisioned user instead.
const PREASSIGNMENT_ROLES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS"];

export function AdminView() {
  const { headers, loading: authLoading, mode, selectDevIdentity, viewAsKey, setViewAsKey } = useAuthContext();
  const [me, setMe] = useState<Me | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [clients, setClients] = useState<AdminClient[]>([]);
  const [employees, setEmployees] = useState<AdminEmployee[]>([]);
  const [relationships, setRelationships] = useState<Relationship[]>([]);
  const [preassignments, setPreassignments] = useState<Preassignment[]>([]);
  const [announcements, setAnnouncements] = useState<PortalAnnouncementAdmin[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [syncRuns, setSyncRuns] = useState<SyncRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // Relationship grant form
  const [grantUserId, setGrantUserId] = useState("");
  const [grantClientId, setGrantClientId] = useState("");
  const [grantType, setGrantType] = useState(ASSIGNMENT_TYPES[0]);
  const [grantManagerScope, setGrantManagerScope] = useState(MANAGER_SCOPES[0]);

  // Team member form
  const [teamAssignmentId, setTeamAssignmentId] = useState("");
  const [teamEmployeeId, setTeamEmployeeId] = useState("");

  // BP assignment form
  const [bpUserId, setBpUserId] = useState("");
  const [bpEmployeeId, setBpEmployeeId] = useState("");

  // Preassignment form
  const [preEmail, setPreEmail] = useState("");
  const [preRole, setPreRole] = useState(PREASSIGNMENT_ROLES[0]);
  const [preClientId, setPreClientId] = useState("");

  // Announcement form
  const [annEditingId, setAnnEditingId] = useState<string | null>(null);
  const [annTitle, setAnnTitle] = useState("");
  const [annSubtitle, setAnnSubtitle] = useState("");
  const [annCtaLabel, setAnnCtaLabel] = useState("");
  const [annCtaUrl, setAnnCtaUrl] = useState("");
  const [annImageUrl, setAnnImageUrl] = useState("");
  const [annAltText, setAnnAltText] = useState("");
  const [annArea, setAnnArea] = useState("News");
  const [annSortOrder, setAnnSortOrder] = useState(0);
  const [annStartDate, setAnnStartDate] = useState("");
  const [annEndDate, setAnnEndDate] = useState("");
  const [annUploading, setAnnUploading] = useState(false);
  const [annAttachmentName, setAnnAttachmentName] = useState("");
  const [annAttachmentMime, setAnnAttachmentMime] = useState("");
  const [annAttachmentUrl, setAnnAttachmentUrl] = useState("");
  const [annAttachmentUploading, setAnnAttachmentUploading] = useState(false);
  const [annDownloading, setAnnDownloading] = useState(false);
  // Tracks an image/attachment url uploaded THIS session that hasn't
  // been saved yet - only these get eagerly cleaned up on remove/
  // replace/reset. An already-persisted value (loaded via Edit) is left
  // alone here; the save endpoint's own diff-based lifecycle cleanup
  // handles that case when the form is actually submitted.
  const [annStagedImageUrl, setAnnStagedImageUrl] = useState<string | null>(null);
  const [annStagedAttachmentUrl, setAnnStagedAttachmentUrl] = useState<string | null>(null);

  // View-as form
  const [viewAsUserId, setViewAsUserId] = useState("");
  const [viewAsReason, setViewAsReason] = useState("");
  const [activeViewAsSession, setActiveViewAsSession] = useState<ViewAsSession | null>(null);

  // Recovers the active session's display metadata after a refresh (the
  // raw key already survived in sessionStorage - this just re-fetches
  // the target name/expiry for the form to show, UAT Round 3 §6).
  useEffect(() => {
    if (!headers || !viewAsKey) {
      setActiveViewAsSession(null);
      return;
    }
    let cancelled = false;
    api
      .getActiveViewAs(headers)
      .then((session) => {
        if (!cancelled) setActiveViewAsSession(session);
      })
      .catch(() => {
        if (!cancelled) setActiveViewAsSession(null);
      });
    return () => {
      cancelled = true;
    };
  }, [headers, viewAsKey]);

  // User search / detail
  const [userSearch, setUserSearch] = useState("");
  const [expandedUserId, setExpandedUserId] = useState<string | null>(null);
  const [userDetail, setUserDetail] = useState<AdminUserDetail | null>(null);
  const [userDetailLoading, setUserDetailLoading] = useState(false);

  // Manual sync trigger
  const [syncDryRun, setSyncDryRun] = useState(true);
  const [syncRunning, setSyncRunning] = useState(false);
  const [lastSyncResult, setLastSyncResult] = useState<SyncRun | null>(null);

  // Admin category tabs (UAT remediation round 2, item 7): only the
  // active category's sections are visible at once - see ADMIN_CATEGORIES
  // above for the full rationale and capability mapping. Sections
  // themselves stay mounted (hidden, not removed) so no form loses
  // in-progress state when switching categories.
  const [activeCategory, setActiveCategory] = useState<AdminCategoryId>("overview");
  const tabRefs = useRef<Record<AdminCategoryId, HTMLButtonElement | null>>(
    {} as Record<AdminCategoryId, HTMLButtonElement | null>
  );

  function focusTab(index: number) {
    const wrapped = (index + ADMIN_CATEGORIES.length) % ADMIN_CATEGORIES.length;
    const id = ADMIN_CATEGORIES[wrapped].id;
    setActiveCategory(id);
    tabRefs.current[id]?.focus();
  }

  function onTabKeyDown(e: React.KeyboardEvent, index: number) {
    if (e.key === "ArrowRight" || e.key === "ArrowDown") {
      e.preventDefault();
      focusTab(index + 1);
    } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
      e.preventDefault();
      focusTab(index - 1);
    } else if (e.key === "Home") {
      e.preventDefault();
      focusTab(0);
    } else if (e.key === "End") {
      e.preventDefault();
      focusTab(ADMIN_CATEGORIES.length - 1);
    }
  }

  function refresh() {
    if (!headers) return;
    setLoading(true);
    // getMe() first, on its own: every other call below is admin-only and
    // 403s for a non-admin, and Promise.all rejects on the FIRST
    // rejection - fetching them all together would surface a raw 403
    // error message instead of the clean "Access denied" screen below.
    api
      .getMe(headers)
      .then((meResult) => {
        setMe(meResult);
        if (!meResult.is_portal_admin) {
          setError(null);
          return null;
        }
        return Promise.all([
          api.listAdminUsers(headers),
          api.listAdminClients(headers),
          api.listAdminEmployees(headers),
          api.listRelationships(headers),
          api.listPreassignments(headers),
          api.listAnnouncementsAdmin(headers),
          api.listAuditEvents(headers),
          api.listSyncRuns(headers),
        ]);
      })
      .then((rest) => {
        if (!rest) return;
        const [u, c, emp, r, pre, ann, a, s] = rest;
        setUsers(u);
        setClients(c);
        setEmployees(emp);
        setRelationships(r);
        setPreassignments(pre);
        setAnnouncements(ann);
        setAuditEvents(a);
        setSyncRuns(s);
        setError(null);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(err);
        } else {
          setError(err instanceof ApiError ? err.message : "Could not load admin data");
        }
      })
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    if (!authLoading) refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [headers, authLoading]);

  async function runAction(action: () => Promise<unknown>) {
    setActionError(null);
    try {
      await action();
      refresh();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Action failed");
    }
  }

  /** Safe confirmation prompt before a destructive/consequential action - never fires the action silently. */
  function confirmedAction(message: string, action: () => Promise<unknown>) {
    if (!window.confirm(message)) return;
    runAction(action);
  }

  /** Best-effort cleanup of a THIS-SESSION staged (not-yet-saved) upload
   *  - never called for a value that was already persisted (loaded via
   *  Edit) or after a failed save, only on an explicit remove/replace/
   *  reset/cancel. A no-op server-side for anything it didn't itself
   *  issue, so this can never affect an external https:// URL. */
  function cleanupStagedUpload(url: string | null) {
    if (!url) return;
    api.deleteStagedAnnouncementMedia(headers, url).catch(() => {
      // Best-effort only - a hard browser crash mid-session can still
      // leave an orphan; see docs/DELIVERY_STATUS.md for the documented
      // age-based follow-up. Never surfaced as a user-facing error.
    });
  }

  /** Clears every form field, without touching any staged upload - used
   *  after a successful save (the staged file is now persisted, cleaning
   *  it up here would delete what the announcement now references). */
  function clearAnnouncementFormFields() {
    setAnnEditingId(null);
    setAnnTitle("");
    setAnnSubtitle("");
    setAnnCtaLabel("");
    setAnnCtaUrl("");
    setAnnImageUrl("");
    setAnnAltText("");
    setAnnArea("News");
    setAnnSortOrder(0);
    setAnnStartDate("");
    setAnnEndDate("");
    setAnnAttachmentUrl("");
    setAnnAttachmentName("");
    setAnnAttachmentMime("");
    setAnnStagedImageUrl(null);
    setAnnStagedAttachmentUrl(null);
  }

  /** Full reset/cancel - also cleans up any this-session staged upload
   *  that was never saved. */
  function resetAnnouncementForm() {
    cleanupStagedUpload(annStagedImageUrl);
    cleanupStagedUpload(annStagedAttachmentUrl);
    clearAnnouncementFormFields();
  }

  function beginEditAnnouncement(a: PortalAnnouncementAdmin) {
    // Every ann* input is a controlled component seeded from useState("")
    // - it must never receive undefined here, even though the TS type
    // promises these fields are always strings. That promise is only a
    // compile-time contract, not a runtime guarantee about what the API
    // actually returns (e.g. an older row from before a field existed),
    // so every field is defensively coalesced, matching the pattern
    // start_date/end_date already used.
    cleanupStagedUpload(annStagedImageUrl);
    cleanupStagedUpload(annStagedAttachmentUrl);
    setAnnEditingId(a.id);
    setAnnTitle(a.title ?? "");
    setAnnSubtitle(a.subtitle ?? "");
    setAnnCtaLabel(a.cta_label ?? "");
    setAnnCtaUrl(a.cta_url ?? "");
    setAnnImageUrl(a.image_url ?? "");
    setAnnAltText(a.alt_text ?? "");
    setAnnArea(a.display_area ?? "News");
    setAnnSortOrder(a.sort_order ?? 0);
    setAnnStartDate(a.start_date ?? "");
    setAnnEndDate(a.end_date ?? "");
    setAnnAttachmentUrl(a.attachment_url ?? "");
    setAnnAttachmentName(a.attachment_name ?? "");
    setAnnAttachmentMime(a.attachment_mime ?? "");
    // Loaded from a persisted row - not staged this session.
    setAnnStagedImageUrl(null);
    setAnnStagedAttachmentUrl(null);
  }

  function toggleUserExpand(userId: string) {
    if (expandedUserId === userId) {
      setExpandedUserId(null);
      setUserDetail(null);
      return;
    }
    setExpandedUserId(userId);
    setUserDetail(null);
    setUserDetailLoading(true);
    api
      .getAdminUserDetail(headers, userId)
      .then(setUserDetail)
      .catch((err) => setActionError(err instanceof ApiError ? err.message : "Could not load user detail"))
      .finally(() => setUserDetailLoading(false));
  }

  function runSync() {
    setActionError(null);
    setSyncRunning(true);
    setLastSyncResult(null);
    api
      .triggerSync(headers, syncDryRun)
      .then((result) => {
        setLastSyncResult(result);
        refresh();
      })
      .catch((err) => setActionError(err instanceof ApiError ? err.message : "Sync failed"))
      .finally(() => setSyncRunning(false));
  }

  const filteredUsers = userSearch.trim()
    ? users.filter((u) => `${u.email} ${u.display_name}`.toLowerCase().includes(userSearch.trim().toLowerCase()))
    : users;

  const teamScopedRelationships = relationships.filter(
    (r) => r.assignment_type === "CLIENT_MANAGER" && r.manager_scope === "TEAM_SCOPED" && r.status === "ACTIVE"
  );

  if (authLoading || loading) {
    return <div className="mx-auto max-w-6xl px-6 py-10 text-sm text-slate-500">Loading admin console…</div>;
  }

  if (authError) {
    return (
      <AuthErrorState
        errorCode={authError.errorCode}
        message={authError.message}
        mode={mode}
        onSignOutDev={mode === "dev" ? () => selectDevIdentity(null) : undefined}
      />
    );
  }

  if (error) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-10">
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
      </div>
    );
  }

  if (me && !me.is_portal_admin) {
    return (
      <div className="mx-auto max-w-md px-6 py-16 text-center">
        <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Access denied
        </h1>
        <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          The admin console requires the Portal Admin role.
        </p>
      </div>
    );
  }

  const pendingPreassignmentCount = preassignments.filter((p) => p.status === "PENDING").length;

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Admin
      </h1>

      <div
        role="tablist"
        aria-label="Admin categories"
        className="sticky -mx-4 mt-4 overflow-x-auto border-b bg-[var(--dt-surface-50)] px-4 py-2 sm:-mx-6 sm:px-6"
        style={{
          top: "var(--dt-header-height)",
          zIndex: "var(--dt-z-nav)",
          borderColor: "var(--dt-border-base)",
        }}
      >
        <div className="flex gap-1 whitespace-nowrap">
          {ADMIN_CATEGORIES.map((c, index) => {
            const active = activeCategory === c.id;
            const Icon = ADMIN_CATEGORY_ICONS[c.id];
            const badgeCount = c.id === "team" ? pendingPreassignmentCount : null;
            return (
              <button
                key={c.id}
                type="button"
                id={`admin-tab-${c.id}`}
                role="tab"
                aria-selected={active}
                aria-controls={`admin-panel-${c.id}`}
                title={c.description}
                tabIndex={active ? 0 : -1}
                ref={(el) => {
                  tabRefs.current[c.id] = el;
                }}
                onClick={() => setActiveCategory(c.id)}
                onKeyDown={(e) => onTabKeyDown(e, index)}
                className="flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-2"
                style={
                  active
                    ? {
                        background: "var(--dt-pill-active-bg)",
                        borderColor: "var(--dt-pill-active-border)",
                        color: "var(--dt-pill-active-text)",
                        border: "1px solid",
                      }
                    : { color: "var(--dt-text-secondary)", border: "1px solid transparent" }
                }
              >
                <Icon />
                {c.label}
                {!!badgeCount && (
                  <span
                    className="ml-0.5 inline-flex min-w-[1.25rem] items-center justify-center rounded-full px-1.5 text-xs font-semibold"
                    style={
                      active
                        ? { background: "rgba(255,255,255,0.35)", color: "var(--dt-pill-active-text)" }
                        : { background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)" }
                    }
                  >
                    {badgeCount}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      <p className="mt-3 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        {ADMIN_CATEGORIES.find((c) => c.id === activeCategory)?.description}
      </p>

      <div className="mt-4 space-y-10">
        {actionError && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{actionError}</div>
        )}

        {/* ---------------- Overview ---------------- */}
        <section
          id="admin-overview"
          hidden={activeCategory !== "overview"}
          role="tabpanel"
          aria-labelledby="admin-tab-overview"
        >
          <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Overview
          </h2>
          <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="dt-card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Signed in as
              </p>
              <p className="mt-1 font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {me?.display_name || me?.email}
              </p>
              <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                Portal Admin
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveCategory("sync")}
              className="dt-card p-4 text-left"
            >
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Last sync
              </p>
              <p className="mt-1 font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {syncRuns[0] ? `${syncRuns[0].status} (${syncRuns[0].mode})` : "No sync runs yet"}
              </p>
              <p className="text-xs underline" style={{ color: "var(--dt-text-muted)" }}>
                View Data Synchronization →
              </p>
            </button>
            <button
              type="button"
              onClick={() => setActiveCategory("team")}
              className="dt-card p-4 text-left"
            >
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Pending preassignments
              </p>
              <p className="mt-1 font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {preassignments.filter((p) => p.status === "PENDING").length}
              </p>
              <p className="text-xs underline" style={{ color: "var(--dt-text-muted)" }}>
                View Team Assignments →
              </p>
            </button>
          </div>
        </section>

        {/* ---------------- Users ---------------- */}
        <section
          id="admin-users"
          hidden={activeCategory !== SECTION_CATEGORY["admin-users"]}
          role="tabpanel"
          aria-labelledby="admin-tab-access"
        >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Users
        </h2>

        <input
          type="search"
          value={userSearch}
          onChange={(e) => setUserSearch(e.target.value)}
          placeholder="Search by email or name…"
          aria-label="Search users"
          className="mt-3 w-72 rounded-md border px-2 py-1 text-sm"
          style={{ borderColor: "var(--dt-border-medium)" }}
        />

        <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
          <table className="w-full text-left text-sm">
            <thead style={{ background: "var(--dt-surface-50)" }}>
              <tr>
                {["Email", "Name", "Portal Admin", "Active", ""].map((h) => (
                  <th key={h} className="px-4 py-2 whitespace-nowrap">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filteredUsers.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-4 text-center text-slate-500">
                    No users match.
                  </td>
                </tr>
              ) : (
                filteredUsers.map((u) => (
                  <Fragment key={u.id}>
                    <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                      <td className="px-4 py-2">
                        <button type="button" onClick={() => toggleUserExpand(u.id)} className="underline">
                          {u.email}
                        </button>
                      </td>
                      <td className="px-4 py-2">{u.display_name || "—"}</td>
                      <td className="px-4 py-2">{u.is_portal_admin ? "Yes" : "No"}</td>
                      <td className="px-4 py-2">{u.is_active ? "Active" : "Deactivated"}</td>
                      <td className="px-4 py-2">
                        <button
                          type="button"
                          onClick={() =>
                            confirmedAction(
                              u.is_active
                                ? `Deactivate ${u.email}? They will immediately lose the ability to sign in.`
                                : `Reactivate ${u.email}?`,
                              () => api.patchUserActive(headers, u.id, !u.is_active)
                            )
                          }
                          className={u.is_active ? "text-red-700 underline" : "text-emerald-700 underline"}
                        >
                          {u.is_active ? "Deactivate" : "Activate"}
                        </button>
                      </td>
                    </tr>
                    {expandedUserId === u.id && (
                      <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                        <td colSpan={5} className="px-4 py-3" style={{ background: "var(--dt-surface-50)" }}>
                          {userDetailLoading && <div className="text-sm text-slate-500">Loading…</div>}
                          {userDetail && userDetail.id === u.id && (
                            <div className="space-y-2 text-sm">
                              <div>
                                <span className="text-slate-500">Entra object id: </span>
                                <span className="font-mono text-xs">{userDetail.entra_object_id}</span>
                              </div>
                              <div>
                                <span className="text-slate-500">Client relationships: </span>
                                {userDetail.relationships.length === 0 ? (
                                  "None"
                                ) : (
                                  <ul className="mt-1 list-inside list-disc">
                                    {userDetail.relationships.map((r) => (
                                      <li key={r.id} className="flex flex-wrap items-center gap-1.5">
                                        {r.client_name} — {r.assignment_type}
                                        {r.manager_scope ? ` (${r.manager_scope})` : ""} —{" "}
                                        {r.status === "REVOKED" && r.revoked_at
                                          ? `REVOKED ${new Date(r.revoked_at).toLocaleDateString()}`
                                          : r.status}
                                        <SourceBadge source={r.source} />
                                      </li>
                                    ))}
                                  </ul>
                                )}
                              </div>
                              <div>
                                <span className="text-slate-500">Diji BP assignments: </span>
                                {userDetail.bp_assignments.length === 0 ? (
                                  "None"
                                ) : (
                                  <ul className="mt-1 list-inside list-disc">
                                    {userDetail.bp_assignments.map((bp) => (
                                      <li key={bp.id} className="flex flex-wrap items-center gap-1.5">
                                        {bp.employee_display_name} — {bp.status}
                                        <SourceBadge source={bp.source} />
                                      </li>
                                    ))}
                                  </ul>
                                )}
                              </div>
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* ---------------- Relationships ---------------- */}
      <section
        id="admin-relationships"
        hidden={activeCategory !== SECTION_CATEGORY["admin-relationships"]}
        role="tabpanel"
        aria-labelledby="admin-tab-access"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Relationships (Client User / Client Manager / Diji CS)
        </h2>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!grantUserId || !grantClientId) return;
            runAction(() =>
              api.grantRelationship(headers, {
                user_id: grantUserId,
                client_id: grantClientId,
                assignment_type: grantType,
                manager_scope: grantType === "CLIENT_MANAGER" ? grantManagerScope : null,
              })
            );
          }}
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="User">
            <Combobox
              label="Grant relationship: user"
              value={grantUserId}
              onChange={setGrantUserId}
              options={[{ value: "", label: "Select…" }, ...users.map((u) => ({ value: u.id, label: u.email }))]}
              placeholder="Select…"
            />
          </Field>
          <Field label="Client">
            <Combobox
              label="Grant relationship: client"
              value={grantClientId}
              onChange={setGrantClientId}
              options={[{ value: "", label: "Select…" }, ...clients.map((c) => ({ value: c.id, label: c.name }))]}
              placeholder="Select…"
            />
          </Field>
          <Field label="Type">
            <select value={grantType} onChange={(e) => setGrantType(e.target.value)} className={selectCls}>
              {ASSIGNMENT_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </Field>
          {grantType === "CLIENT_MANAGER" && (
            <Field label="Manager scope">
              <select value={grantManagerScope} onChange={(e) => setGrantManagerScope(e.target.value)} className={selectCls}>
                {MANAGER_SCOPES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <button type="submit" disabled={!grantUserId || !grantClientId} className={primaryBtnCls}>
            Grant
          </button>
        </form>

        <Table
          headers={["User", "Client", "Type", "Scope", "Source", "Status", ""]}
          rows={relationships.map((r) => [
            r.user_email,
            r.client_name,
            r.assignment_type,
            r.manager_scope ?? "—",
            <SourceBadge key="source" source={r.source} />,
            r.status === "REVOKED" && r.revoked_at
              ? `REVOKED ${new Date(r.revoked_at).toLocaleDateString()}`
              : r.status,
            r.status === "ACTIVE" ? (
              <button
                key="revoke"
                type="button"
                onClick={() =>
                  confirmedAction(
                    `Revoke ${r.user_email}'s ${r.assignment_type} relationship with ${r.client_name}?`,
                    () => api.revokeRelationship(headers, r.id)
                  )
                }
                className="text-red-700 underline"
              >
                Revoke
              </button>
            ) : null,
          ])}
          emptyMessage="No relationships yet."
        />
      </section>

      {/* ---------------- Team members (TEAM_SCOPED managers) ---------------- */}
      <section
        id="admin-team"
        hidden={activeCategory !== SECTION_CATEGORY["admin-team"]}
        role="tabpanel"
        aria-labelledby="admin-tab-team"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Team-member assignment (team-scoped managers)
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Adding a member outside the manager&apos;s own client is rejected server-side (same-client validation).
        </p>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!teamAssignmentId || !teamEmployeeId) return;
            runAction(() => api.addTeamMember(headers, teamAssignmentId, teamEmployeeId));
          }}
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="Team-scoped manager relationship">
            <Combobox
              label="Team assignment: team-scoped manager relationship"
              value={teamAssignmentId}
              onChange={setTeamAssignmentId}
              options={[
                { value: "", label: "Select…" },
                ...teamScopedRelationships.map((r) => ({ value: r.id, label: `${r.user_email} — ${r.client_name}` })),
              ]}
              placeholder="Select…"
            />
          </Field>
          <Field label="Employee">
            <Combobox
              label="Team assignment: employee"
              value={teamEmployeeId}
              onChange={setTeamEmployeeId}
              options={[
                { value: "", label: "Select…" },
                ...employees.map((emp) => ({
                  value: emp.id,
                  label: `${emp.display_name}${emp.employee_number ? ` #${emp.employee_number}` : ""} (${emp.client_name ?? "no client"})`,
                })),
              ]}
              placeholder="Select…"
            />
          </Field>
          <button type="submit" disabled={!teamAssignmentId || !teamEmployeeId} className={primaryBtnCls}>
            Add to team
          </button>
        </form>
      </section>

      {/* ---------------- Diji BP assignments ---------------- */}
      <section
        id="admin-bp"
        hidden={activeCategory !== SECTION_CATEGORY["admin-bp"]}
        role="tabpanel"
        aria-labelledby="admin-tab-team"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Diji BP employee assignments
        </h2>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!bpUserId || !bpEmployeeId) return;
            runAction(() => api.grantBpAssignment(headers, bpUserId, bpEmployeeId));
          }}
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="Diji BP user">
            <Combobox
              label="BP assignment: user"
              value={bpUserId}
              onChange={setBpUserId}
              options={[{ value: "", label: "Select…" }, ...users.map((u) => ({ value: u.id, label: u.email }))]}
              placeholder="Select…"
            />
          </Field>
          <Field label="Employee">
            <Combobox
              label="BP assignment: employee"
              value={bpEmployeeId}
              onChange={setBpEmployeeId}
              options={[
                { value: "", label: "Select…" },
                ...employees.map((emp) => ({
                  value: emp.id,
                  label: emp.employee_number ? `${emp.display_name} #${emp.employee_number}` : emp.display_name,
                })),
              ]}
              placeholder="Select…"
            />
          </Field>
          <button type="submit" disabled={!bpUserId || !bpEmployeeId} className={primaryBtnCls}>
            Assign BP
          </button>
        </form>
      </section>

      {/* ---------------- Portal preassignments ---------------- */}
      <section
        id="admin-preassignments"
        hidden={activeCategory !== SECTION_CATEGORY["admin-preassignments"]}
        role="tabpanel"
        aria-labelledby="admin-tab-team"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Portal preassignments
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Approved access intent for a person who hasn&apos;t signed in yet — activated automatically on their first Entra login.
        </p>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!preEmail) return;
            runAction(() =>
              api.createPreassignment(headers, {
                email: preEmail,
                intended_role: preRole,
                client_id_hint: preClientId || null,
              })
            ).then(() => setPreEmail(""));
          }}
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="Email">
            <input
              type="email"
              value={preEmail}
              onChange={(e) => setPreEmail(e.target.value)}
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
              placeholder="new.hire@example.com"
            />
          </Field>
          <Field label="Intended role">
            <select value={preRole} onChange={(e) => setPreRole(e.target.value)} className={selectCls}>
              {PREASSIGNMENT_ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Client hint (optional)">
            <Combobox
              label="Preassignment: client hint"
              value={preClientId}
              onChange={setPreClientId}
              options={[{ value: "", label: "None" }, ...clients.map((c) => ({ value: c.id, label: c.name }))]}
              placeholder="None"
            />
          </Field>
          <button type="submit" disabled={!preEmail} className={primaryBtnCls}>
            Create
          </button>
        </form>

        <Table
          headers={["Email", "Intended role", "Status", ""]}
          rows={preassignments.map((p) => [
            p.email,
            p.intended_role,
            p.status,
            p.status === "PENDING" ? (
              <div key="actions" className="flex gap-2">
                <button
                  type="button"
                  onClick={() => runAction(() => api.patchPreassignment(headers, p.id, "APPROVED"))}
                  className="text-emerald-700 underline"
                >
                  Approve
                </button>
                <button
                  type="button"
                  onClick={() =>
                    confirmedAction(`Reject the preassignment for ${p.email}?`, () =>
                      api.patchPreassignment(headers, p.id, "REJECTED")
                    )
                  }
                  className="text-red-700 underline"
                >
                  Reject
                </button>
              </div>
            ) : null,
          ])}
          emptyMessage="No preassignments yet."
        />
      </section>

      {/* ---------------- Announcements ---------------- */}
      <section
        id="admin-announcements"
        hidden={activeCategory !== SECTION_CATEGORY["admin-announcements"]}
        role="tabpanel"
        aria-labelledby="admin-tab-content"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Dashboard content management
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Manage the hero carousel and news feed shown on the Dashboard. Scheduling uses start/end date; a live
          preview of how each card renders is shown below the table.
        </p>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!annTitle) return;
            const body = {
              title: annTitle,
              subtitle: annSubtitle,
              cta_label: annCtaLabel,
              cta_url: annCtaUrl,
              image_url: annImageUrl,
              alt_text: annAltText,
              attachment_url: annAttachmentUrl,
              attachment_name: annAttachmentName,
              attachment_mime: annAttachmentMime,
              display_area: annArea,
              sort_order: annSortOrder,
              start_date: annStartDate || null,
              end_date: annEndDate || null,
            };
            const action = annEditingId
              ? () => api.updateAnnouncement(headers, annEditingId, body)
              : () => api.createAnnouncement(headers, { ...body, is_active: true });
            // A successful save means any staged upload is now persisted -
            // clear the form WITHOUT cleaning up staged files (that would
            // delete the file the announcement now references). A failed
            // save leaves the staged file and the form exactly as-is so
            // the admin can fix the error and retry.
            runAction(action).then(() => clearAnnouncementFormFields());
          }}
          data-testid="announcement-form"
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="Title">
            <input
              value={annTitle}
              onChange={(e) => setAnnTitle(e.target.value)}
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </Field>
          <Field label="Subtitle">
            <input
              value={annSubtitle}
              onChange={(e) => setAnnSubtitle(e.target.value)}
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </Field>
          <Field label="CTA label">
            <input
              value={annCtaLabel}
              onChange={(e) => setAnnCtaLabel(e.target.value)}
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </Field>
          <Field label="CTA URL">
            <input
              value={annCtaUrl}
              onChange={(e) => setAnnCtaUrl(e.target.value)}
              placeholder="https://…"
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </Field>
          <Field label="Image">
            <div className="flex items-start gap-2">
              {annImageUrl && (
                <div className="flex flex-col items-center gap-1">
                  <AuthenticatedImage
                    src={annImageUrl}
                    alt="Preview"
                    className="h-12 w-12 rounded object-cover"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      // Only eagerly delete if this was uploaded THIS
                      // session and never saved - an already-persisted
                      // image is left alone here; the save endpoint's
                      // own diff cleanup handles it once actually saved.
                      if (annStagedImageUrl === annImageUrl) {
                        cleanupStagedUpload(annStagedImageUrl);
                        setAnnStagedImageUrl(null);
                      }
                      setAnnImageUrl("");
                    }}
                    className="text-xs text-red-700 underline"
                  >
                    Remove
                  </button>
                </div>
              )}
              <div className="flex flex-col gap-1">
                <input
                  value={annImageUrl}
                  onChange={(e) => setAnnImageUrl(e.target.value)}
                  placeholder="https://… or upload"
                  className="w-40 rounded-md border px-2 py-1 text-sm"
                  style={{ borderColor: "var(--dt-border-medium)" }}
                />
                <label className="cursor-pointer rounded-md border px-2 py-1 text-center text-xs font-medium" style={{ borderColor: "var(--dt-border-medium)" }}>
                  {annUploading ? "Uploading…" : "Upload image"}
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/gif,image/webp"
                    className="hidden"
                    disabled={annUploading}
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      e.target.value = "";
                      if (!file) return;
                      setAnnUploading(true);
                      setActionError(null);
                      try {
                        const { url } = await api.uploadAnnouncementMedia(headers, file);
                        // Replacing an already-staged (not-yet-saved)
                        // upload cleans up the one it's replacing.
                        if (annStagedImageUrl) cleanupStagedUpload(annStagedImageUrl);
                        setAnnStagedImageUrl(url);
                        setAnnImageUrl(url);
                      } catch (err) {
                        setActionError(err instanceof ApiError ? err.message : "Image upload failed");
                      } finally {
                        setAnnUploading(false);
                      }
                    }}
                  />
                </label>
              </div>
            </div>
          </Field>
          <Field label="Image alt text">
            <input
              value={annAltText}
              onChange={(e) => setAnnAltText(e.target.value)}
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </Field>
          <Field label="Attachment (PDF)">
            <div className="flex flex-col gap-1">
              {annAttachmentUrl && (
                <div className="flex items-center gap-2 text-xs">
                  <span className="truncate" style={{ maxWidth: "8rem" }}>
                    {annAttachmentName || "attachment.pdf"}
                  </span>
                  {annEditingId && (
                    <button
                      type="button"
                      disabled={annDownloading}
                      onClick={async () => {
                        setAnnDownloading(true);
                        setActionError(null);
                        try {
                          const res = await fetch(
                            `${config.apiBaseUrl}/api/v1/dashboard/announcements/${annEditingId}/attachment`,
                            { headers: headers ?? undefined }
                          );
                          if (!res.ok) throw new Error(`Download failed (${res.status})`);
                          const blob = await res.blob();
                          const objectUrl = URL.createObjectURL(blob);
                          const a = document.createElement("a");
                          a.href = objectUrl;
                          a.download = annAttachmentName || "attachment.pdf";
                          document.body.appendChild(a);
                          a.click();
                          a.remove();
                          URL.revokeObjectURL(objectUrl);
                        } catch (err) {
                          setActionError(err instanceof Error ? err.message : "Attachment download failed");
                        } finally {
                          setAnnDownloading(false);
                        }
                      }}
                      className="text-blue-700 underline"
                    >
                      {annDownloading ? "Downloading…" : "Download"}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      if (annStagedAttachmentUrl === annAttachmentUrl) {
                        cleanupStagedUpload(annStagedAttachmentUrl);
                        setAnnStagedAttachmentUrl(null);
                      }
                      setAnnAttachmentUrl("");
                      setAnnAttachmentName("");
                      setAnnAttachmentMime("");
                    }}
                    className="text-red-700 underline"
                  >
                    Remove
                  </button>
                </div>
              )}
              <label className="cursor-pointer rounded-md border px-2 py-1 text-center text-xs font-medium" style={{ borderColor: "var(--dt-border-medium)" }}>
                {annAttachmentUploading ? "Uploading…" : "Upload PDF"}
                <input
                  type="file"
                  accept="application/pdf"
                  className="hidden"
                  disabled={annAttachmentUploading}
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file) return;
                    setAnnAttachmentUploading(true);
                    setActionError(null);
                    try {
                      const result = await api.uploadAnnouncementAttachment(headers, file);
                      if (annStagedAttachmentUrl) cleanupStagedUpload(annStagedAttachmentUrl);
                      setAnnStagedAttachmentUrl(result.url);
                      setAnnAttachmentUrl(result.url);
                      setAnnAttachmentName(result.name);
                      setAnnAttachmentMime(result.mime);
                    } catch (err) {
                      setActionError(err instanceof ApiError ? err.message : "Attachment upload failed");
                    } finally {
                      setAnnAttachmentUploading(false);
                    }
                  }}
                />
              </label>
            </div>
          </Field>
          <Field label="Area">
            <select value={annArea} onChange={(e) => setAnnArea(e.target.value)} className={selectCls}>
              <option value="Hero">Hero</option>
              <option value="News">News</option>
            </select>
          </Field>
          <Field label="Sort order">
            <input
              type="number"
              value={annSortOrder}
              onChange={(e) => setAnnSortOrder(Number(e.target.value))}
              className="w-16 rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </Field>
          <Field label="Start date">
            <input
              type="date"
              value={annStartDate}
              onChange={(e) => setAnnStartDate(e.target.value)}
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </Field>
          <Field label="End date">
            <input
              type="date"
              value={annEndDate}
              onChange={(e) => setAnnEndDate(e.target.value)}
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </Field>
          <button type="submit" disabled={!annTitle} className={primaryBtnCls}>
            {annEditingId ? "Save changes" : "Create"}
          </button>
          {annEditingId && (
            <button type="button" onClick={resetAnnouncementForm} className="text-sm underline" style={{ color: "var(--dt-text-secondary)" }}>
              Cancel edit
            </button>
          )}
        </form>

        <Table
          headers={["Title", "Area", "Status", ""]}
          rows={announcements.map((a) => [
            a.title,
            a.display_area,
            <span key="status" className={announcementStatusBadgeCls(announcementStatus(a))}>
              {announcementStatus(a)}
            </span>,
            <div key="actions" className="flex flex-wrap gap-2">
              <button type="button" onClick={() => beginEditAnnouncement(a)} className="text-blue-700 underline">
                Edit
              </button>
              <button
                type="button"
                onClick={() => runAction(() => api.updateAnnouncement(headers, a.id, { is_active: !a.is_active }))}
                className="text-blue-700 underline"
              >
                {a.is_active ? "Deactivate" : "Activate"}
              </button>
              <button
                type="button"
                onClick={() =>
                  confirmedAction(`Delete the announcement "${a.title}"? This cannot be undone.`, () =>
                    api.deleteAnnouncement(headers, a.id)
                  )
                }
                className="text-red-700 underline"
              >
                Delete
              </button>
            </div>,
          ])}
          emptyMessage="No announcements yet."
        />
      </section>

      {/* ---------------- Audited view-as ---------------- */}
      <section
        id="admin-viewas"
        hidden={activeCategory !== SECTION_CATEGORY["admin-viewas"]}
        role="tabpanel"
        aria-labelledby="admin-tab-audit"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Audited view-as
        </h2>

        {activeViewAsSession ? (
          <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm">
            <span>
              Viewing as <strong>{activeViewAsSession.target_display_name || activeViewAsSession.target_email}</strong> (
              {activeViewAsSession.target_email}) — expires{" "}
              {new Date(activeViewAsSession.expires_at).toLocaleTimeString(undefined, {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </span>
            <button
              type="button"
              onClick={() =>
                runAction(() => api.endViewAs(headers, activeViewAsSession.id)).then(() => {
                  setViewAsKey(null);
                  setActiveViewAsSession(null);
                })
              }
              className="text-red-700 underline"
            >
              End view-as
            </button>
          </div>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!viewAsUserId || !viewAsReason.trim()) return;
              runAction(async () => {
                const session = await api.startViewAs(headers, viewAsUserId, viewAsReason.trim());
                if (session.session_key) setViewAsKey(session.session_key);
                setActiveViewAsSession(session);
                setViewAsReason("");
              });
            }}
            className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
            style={{ borderColor: "var(--dt-border-base)" }}
          >
            <Field label="Target user">
              <Combobox
                label="View-As: target user"
                value={viewAsUserId}
                onChange={setViewAsUserId}
                options={[{ value: "", label: "Select…" }, ...users.map((u) => ({ value: u.id, label: u.email }))]}
                placeholder="Select…"
              />
            </Field>
            <Field label="Reason (mandatory)">
              <input
                value={viewAsReason}
                onChange={(e) => setViewAsReason(e.target.value)}
                className="w-64 rounded-md border px-2 py-1 text-sm"
                style={{ borderColor: "var(--dt-border-medium)" }}
                placeholder="e.g. support ticket #123"
              />
            </Field>
            <button type="submit" disabled={!viewAsUserId || !viewAsReason.trim()} className={primaryBtnCls}>
              Start view-as
            </button>
          </form>
        )}
      </section>

      {/* ---------------- Sync runs ---------------- */}
      <section
        id="admin-sync"
        hidden={activeCategory !== SECTION_CATEGORY["admin-sync"]}
        role="tabpanel"
        aria-labelledby="admin-tab-sync"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          BambooHR synchronization
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Read-only against BambooHR. Dry run reports counts without writing. A live run is idempotent - re-running
          it never creates duplicates.
        </p>

        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border p-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={syncDryRun} onChange={(e) => setSyncDryRun(e.target.checked)} />
            Dry run (no writes)
          </label>
          <button
            type="button"
            disabled={syncRunning}
            onClick={() => {
              const message = syncDryRun
                ? "Run a read-only BambooHR dry-run sync now?"
                : "Run a LIVE BambooHR sync now? This will create/update records in the portal database.";
              if (window.confirm(message)) runSync();
            }}
            className={primaryBtnCls}
          >
            {syncRunning ? "Running…" : "Run sync now"}
          </button>
        </div>

        {lastSyncResult && (
          <div
            className="mt-3 rounded-lg border p-4 text-sm"
            style={{
              borderColor: lastSyncResult.status === "SUCCESS" ? "var(--dt-border-base)" : "#fca5a5",
              background: lastSyncResult.status === "SUCCESS" ? "var(--dt-surface-50)" : "#fef2f2",
            }}
          >
            <div className="font-medium">
              {lastSyncResult.mode} sync {lastSyncResult.status === "SUCCESS" ? "succeeded" : "failed"}
            </div>
            {lastSyncResult.status !== "SUCCESS" && lastSyncResult.sanitized_error && (
              <div className="mt-1 text-red-800">{lastSyncResult.sanitized_error}</div>
            )}
            {Object.keys(lastSyncResult.step_results ?? {}).length > 0 && (
              <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-3">
                {Object.entries(lastSyncResult.step_results).map(([stage, counts]) => (
                  <div key={stage}>
                    <dt className="text-xs text-slate-500">{stage}</dt>
                    <dd className="font-mono text-xs">{JSON.stringify(counts)}</dd>
                  </div>
                ))}
              </dl>
            )}
          </div>
        )}

        <Table
          headers={["Started", "Mode", "Status", "Correlation ID"]}
          rows={syncRuns.map((run) => [
            new Date(run.started_at).toLocaleString(),
            run.mode,
            run.status,
            <span key="corr" className="font-mono text-xs">
              {run.correlation_id}
            </span>,
          ])}
          emptyMessage="No sync runs yet."
        />
      </section>

      {/* ---------------- Audit history ---------------- */}
      <section
        id="admin-audit"
        hidden={activeCategory !== SECTION_CATEGORY["admin-audit"]}
        role="tabpanel"
        aria-labelledby="admin-tab-audit"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Audit history
        </h2>
        <Table
          headers={["When", "Action", "Target"]}
          rows={auditEvents.map((e) => [
            new Date(e.created_at).toLocaleString(),
            e.action,
            `${e.target_type}:${e.target_id}`,
          ])}
          emptyMessage="No audit events yet."
        />
        </section>
      </div>
    </div>
  );
}

const selectCls = "rounded-md border px-2 py-1 text-sm";
const primaryBtnCls =
  "rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-40 bg-[var(--dt-brand-red)]";

/**
 * Derived display status (Scheduled/Live/Expired/Inactive) - never
 * stored, computed from is_active + start/end date vs today, so there's
 * no second source of truth that could drift from the actual scheduling
 * fields (matches the Dashboard's own eligibility rule in
 * app/repositories/announcements.py). No separate "Draft" state exists -
 * the model has no draft/published/archived field (a deliberate scope
 * decision to avoid a redundant second status alongside is_active/dates,
 * see docs/DELIVERY_STATUS.md); an admin creates an announcement already
 * either active or inactive.
 */
function announcementStatus(a: PortalAnnouncementAdmin): "Scheduled" | "Live" | "Expired" | "Inactive" {
  if (!a.is_active) return "Inactive";
  const today = new Date().toISOString().slice(0, 10);
  if (a.start_date && a.start_date > today) return "Scheduled";
  if (a.end_date && a.end_date < today) return "Expired";
  return "Live";
}

function announcementStatusBadgeCls(status: ReturnType<typeof announcementStatus>): string {
  const base = "inline-block rounded-full px-2 py-0.5 text-xs font-medium";
  switch (status) {
    case "Live":
      return `${base} bg-green-100 text-green-800`;
    case "Scheduled":
      return `${base} bg-blue-100 text-blue-800`;
    case "Expired":
      return `${base} bg-slate-200 text-slate-600`;
    case "Inactive":
      return `${base} bg-amber-100 text-amber-800`;
    default:
      return `${base} bg-slate-100 text-slate-500`;
  }
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <label className="block text-xs text-slate-500">{label}</label>
      {children}
    </div>
  );
}

function Table({
  headers,
  rows,
  emptyMessage,
}: {
  headers: string[];
  rows: React.ReactNode[][];
  emptyMessage: string;
}) {
  return (
    <div className="mt-4 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
      <table className="w-full text-left text-sm">
        <thead style={{ background: "var(--dt-surface-50)" }}>
          <tr>
            {headers.map((h, i) => (
              <th key={i} className="px-4 py-2 whitespace-nowrap">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={headers.length} className="px-4 py-4 text-center text-slate-500">
                {emptyMessage}
              </td>
            </tr>
          ) : (
            rows.map((cells, ri) => (
              <tr key={ri} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                {cells.map((cell, ci) => (
                  <td key={ci} className="px-4 py-2">
                    {cell}
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}
