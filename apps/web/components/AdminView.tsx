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
} from "@/lib/api";
import { AuthErrorState } from "./AuthErrorState";

const ADMIN_SECTIONS = [
  { id: "admin-users", label: "Users" },
  { id: "admin-relationships", label: "Relationships" },
  { id: "admin-team", label: "Team assignments" },
  { id: "admin-bp", label: "Diji BP assignments" },
  { id: "admin-preassignments", label: "Preassignments" },
  { id: "admin-announcements", label: "Announcements" },
  { id: "admin-viewas", label: "View-as" },
  { id: "admin-sync", label: "Synchronization" },
  { id: "admin-audit", label: "Audit history" },
];

const ASSIGNMENT_TYPES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS"];
const MANAGER_SCOPES = ["CLIENT_WIDE", "TEAM_SCOPED"];
const PREASSIGNMENT_ROLES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS", "DIJI_BP"];

export function AdminView() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();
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
  const [annTitle, setAnnTitle] = useState("");
  const [annSubtitle, setAnnSubtitle] = useState("");
  const [annArea, setAnnArea] = useState("News");

  // View-as form
  const [viewAsUserId, setViewAsUserId] = useState("");
  const [viewAsReason, setViewAsReason] = useState("");
  const [activeViewAsSessionId, setActiveViewAsSessionId] = useState<string | null>(null);

  // User search / detail
  const [userSearch, setUserSearch] = useState("");
  const [expandedUserId, setExpandedUserId] = useState<string | null>(null);
  const [userDetail, setUserDetail] = useState<AdminUserDetail | null>(null);
  const [userDetailLoading, setUserDetailLoading] = useState(false);

  // Manual sync trigger
  const [syncDryRun, setSyncDryRun] = useState(true);
  const [syncRunning, setSyncRunning] = useState(false);
  const [lastSyncResult, setLastSyncResult] = useState<SyncRun | null>(null);

  // Section-nav scroll-spy (docs/CORE_UI_PARITY.md "Application shell" - Admin
  // navigation). Sections stay permanently mounted (anchor-scroll, not
  // panel-switching) so no form ever loses in-progress state when the user
  // jumps between sections.
  const [activeSection, setActiveSection] = useState(ADMIN_SECTIONS[0].id);
  const sectionElementsRef = useRef<Record<string, HTMLElement | null>>({});

  useEffect(() => {
    const elements = ADMIN_SECTIONS.map((s) => sectionElementsRef.current[s.id]).filter(
      (el): el is HTMLElement => el != null
    );
    if (elements.length === 0) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible.length > 0) {
          setActiveSection(visible[0].target.id);
        }
      },
      { rootMargin: "-112px 0px -70% 0px", threshold: 0 }
    );
    elements.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, [loading]);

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

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Admin
      </h1>

      <nav
        aria-label="Admin sections"
        className="sticky top-14 z-30 -mx-4 mt-4 overflow-x-auto border-b bg-[var(--dt-surface-50)] px-4 py-2 sm:-mx-6 sm:px-6"
        style={{ borderColor: "var(--dt-border-base)" }}
      >
        <div className="flex gap-1 whitespace-nowrap">
          {ADMIN_SECTIONS.map((s) => {
            const active = activeSection === s.id;
            return (
              <a
                key={s.id}
                href={`#${s.id}`}
                aria-current={active ? "page" : undefined}
                className="rounded-full px-3 py-1.5 text-sm font-medium transition-colors"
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
                {s.label}
              </a>
            );
          })}
        </div>
      </nav>

      <div className="mt-6 space-y-10">
        {actionError && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{actionError}</div>
        )}

        {/* ---------------- Users ---------------- */}
        <section
          id="admin-users"
          ref={(el) => {
            sectionElementsRef.current["admin-users"] = el;
          }}
          className="scroll-mt-28"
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
                                      <li key={r.id}>
                                        {r.client_name} — {r.assignment_type}
                                        {r.manager_scope ? ` (${r.manager_scope})` : ""} —{" "}
                                        {r.status === "REVOKED" && r.revoked_at
                                          ? `REVOKED ${new Date(r.revoked_at).toLocaleDateString()}`
                                          : r.status}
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
                                      <li key={bp.id}>
                                        {bp.employee_display_name} — {bp.status}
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
        ref={(el) => {
          sectionElementsRef.current["admin-relationships"] = el;
        }}
        className="scroll-mt-28"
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
            <select value={grantUserId} onChange={(e) => setGrantUserId(e.target.value)} className={selectCls}>
              <option value="">Select…</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.email}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Client">
            <select value={grantClientId} onChange={(e) => setGrantClientId(e.target.value)} className={selectCls}>
              <option value="">Select…</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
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
          headers={["User", "Client", "Type", "Scope", "Status", ""]}
          rows={relationships.map((r) => [
            r.user_email,
            r.client_name,
            r.assignment_type,
            r.manager_scope ?? "—",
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
        ref={(el) => {
          sectionElementsRef.current["admin-team"] = el;
        }}
        className="scroll-mt-28"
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
            <select value={teamAssignmentId} onChange={(e) => setTeamAssignmentId(e.target.value)} className={selectCls}>
              <option value="">Select…</option>
              {teamScopedRelationships.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.user_email} — {r.client_name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Employee">
            <select value={teamEmployeeId} onChange={(e) => setTeamEmployeeId(e.target.value)} className={selectCls}>
              <option value="">Select…</option>
              {employees.map((emp) => (
                <option key={emp.id} value={emp.id}>
                  {emp.display_name} ({emp.client_name ?? "no client"})
                </option>
              ))}
            </select>
          </Field>
          <button type="submit" disabled={!teamAssignmentId || !teamEmployeeId} className={primaryBtnCls}>
            Add to team
          </button>
        </form>
      </section>

      {/* ---------------- Diji BP assignments ---------------- */}
      <section
        id="admin-bp"
        ref={(el) => {
          sectionElementsRef.current["admin-bp"] = el;
        }}
        className="scroll-mt-28"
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
            <select value={bpUserId} onChange={(e) => setBpUserId(e.target.value)} className={selectCls}>
              <option value="">Select…</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.email}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Employee">
            <select value={bpEmployeeId} onChange={(e) => setBpEmployeeId(e.target.value)} className={selectCls}>
              <option value="">Select…</option>
              {employees.map((emp) => (
                <option key={emp.id} value={emp.id}>
                  {emp.display_name}
                </option>
              ))}
            </select>
          </Field>
          <button type="submit" disabled={!bpUserId || !bpEmployeeId} className={primaryBtnCls}>
            Assign BP
          </button>
        </form>
      </section>

      {/* ---------------- Portal preassignments ---------------- */}
      <section
        id="admin-preassignments"
        ref={(el) => {
          sectionElementsRef.current["admin-preassignments"] = el;
        }}
        className="scroll-mt-28"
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
            <select value={preClientId} onChange={(e) => setPreClientId(e.target.value)} className={selectCls}>
              <option value="">None</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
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
        ref={(el) => {
          sectionElementsRef.current["admin-announcements"] = el;
        }}
        className="scroll-mt-28"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Dashboard announcements
        </h2>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!annTitle) return;
            runAction(() =>
              api.createAnnouncement(headers, { title: annTitle, subtitle: annSubtitle, display_area: annArea, is_active: true })
            ).then(() => {
              setAnnTitle("");
              setAnnSubtitle("");
            });
          }}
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
          <Field label="Area">
            <select value={annArea} onChange={(e) => setAnnArea(e.target.value)} className={selectCls}>
              <option value="Hero">Hero</option>
              <option value="News">News</option>
            </select>
          </Field>
          <button type="submit" disabled={!annTitle} className={primaryBtnCls}>
            Create
          </button>
        </form>

        <Table
          headers={["Title", "Area", "Active", ""]}
          rows={announcements.map((a) => [
            a.title,
            a.display_area,
            a.is_active ? "Yes" : "No",
            <div key="actions" className="flex gap-2">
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
        ref={(el) => {
          sectionElementsRef.current["admin-viewas"] = el;
        }}
        className="scroll-mt-28"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Audited view-as
        </h2>

        {activeViewAsSessionId ? (
          <div className="mt-3 flex items-center gap-3 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm">
            <span>View-as session active.</span>
            <button
              type="button"
              onClick={() =>
                runAction(() => api.endViewAs(headers, activeViewAsSessionId)).then(() => setActiveViewAsSessionId(null))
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
                setActiveViewAsSessionId(session.id);
                setViewAsReason("");
              });
            }}
            className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
            style={{ borderColor: "var(--dt-border-base)" }}
          >
            <Field label="Target user">
              <select value={viewAsUserId} onChange={(e) => setViewAsUserId(e.target.value)} className={selectCls}>
                <option value="">Select…</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.email}
                  </option>
                ))}
              </select>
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
        ref={(el) => {
          sectionElementsRef.current["admin-sync"] = el;
        }}
        className="scroll-mt-28"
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
        ref={(el) => {
          sectionElementsRef.current["admin-audit"] = el;
        }}
        className="scroll-mt-28"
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
