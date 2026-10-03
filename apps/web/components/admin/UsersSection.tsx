"use client";

import { Fragment, useCallback, useRef, useState } from "react";

import {
  api,
  ApiError,
  hasAnyPermission,
  PERMISSIONS,
  roleLabel,
  type AdminUser,
  type AdminUserDetail,
  type AuthHeaders,
  type Me,
} from "@/lib/api";
import { useAccessReconcile } from "@/lib/useAccessReconcile";
import { useMutation } from "@/lib/useMutation";
import { InlineLoader } from "./InlineLoader";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { Avatar } from "../ui/Avatar";
import { SourceBadge } from "../ui/Badge";
import { Pagination } from "../ui/Pagination";
import {
  AccessBasisChips,
  ACCESS_BASIS_LABELS,
  ASSIGNABLE_ROLE_KEYS,
  ByRoleView,
  neutralOutlineBtnCls,
  RoleBadges,
  selectCls,
  SortableTh,
  USERS_PAGE_SIZE,
  userRowActionBtnCls,
  userRowActionsCls,
  UserRoleEditor,
} from "./adminShared";

const ROLE_FILTER_OPTIONS = [
  "portal_administrator",
  "portal_operations_manager",
  "portal_content_editor",
  "org_wide_viewer",
];

const ACCESS_BASIS_FILTER_OPTIONS = Object.keys(ACCESS_BASIS_LABELS).filter((k) => k !== "baseline");

/**
 * The Access & Relationships > Users sub-section (Phase 3c decomposition,
 * Phase 4 server-driven table). The By-User table is a full server-driven
 * table (search / column sort / role + active + direct-grant + access-basis
 * filters / offset pagination, all reflected to the URL). The `users` array
 * from AdminView is still the source for By-Role, Effective Access and the
 * inline role editor's peer list, so a row mutation updates BOTH the server
 * table's local row and that shared list.
 */
export function UsersSection({
  hidden,
  headers,
  me,
  users,
  setUsers,
  bumpOverview,
  refetchMe,
  onError,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  me: Me | null;
  users: AdminUser[];
  setUsers: React.Dispatch<React.SetStateAction<AdminUser[]>>;
  bumpOverview: () => void;
  refetchMe: () => void;
  onError: (message: string | null) => void;
}) {
  const userMut = useMutation();
  const [roleSavingUserId, setRoleSavingUserId] = useState<string | null>(null);
  const [expandedUserId, setExpandedUserId] = useState<string | null>(null);
  const [userDetail, setUserDetail] = useState<AdminUserDetail | null>(null);
  const [userDetailLoading, setUserDetailLoading] = useState(false);
  const [editingRolesUserId, setEditingRolesUserId] = useState<string | null>(null);
  const [usersSubView, setUsersSubView] = useState<"byUser" | "byRole">("byUser");

  const canManageFunctionRoles = me?.roles?.includes("portal_administrator") ?? false;
  // Deactivate/reactivate is gated on the narrower access_users.manage
  // permission (v2.5.0) - promote-to-admin and role grant/revoke stay
  // exclusively role-gated above (canManageFunctionRoles), unchanged: an
  // access_users.manage-only holder must never see either control.
  const canManage = hasAnyPermission(me, [PERMISSIONS.accessManage, PERMISSIONS.accessUsersManage]);

  const fetcher = useCallback(
    (q: ServerTableQuery) =>
      api.listAdminUsersPaged(headers, {
        q: q.q || undefined,
        page: q.page,
        pageSize: q.pageSize,
        sort: q.sort,
        dir: q.dir,
        role: q.filters.role || undefined,
        active: q.filters.active ? q.filters.active === "true" : undefined,
        hasDirectGrant: q.filters.has_direct_grant
          ? q.filters.has_direct_grant === "true"
          : undefined,
        accessBasis: q.filters.access_basis ? [q.filters.access_basis] : undefined,
      }),
    [headers],
  );

  const table = useServerTable<AdminUser>({
    urlKey: "users",
    fetcher,
    enabled: !hidden,
    defaultPageSize: USERS_PAGE_SIZE,
    defaultSort: { col: "email", dir: "asc" },
    filterKeys: ["role", "active", "has_direct_grant", "access_basis"],
    getRowKey: (u) => u.id,
  });

  /** Jumps from the By Role view to a specific user's editor in By User. */
  function manageRolesFor(userId: string) {
    setUsersSubView("byUser");
    setEditingRolesUserId(userId);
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
    reloadUserDetail(userId);
  }

  function reloadUserDetail(userId: string) {
    setUserDetailLoading(true);
    api
      .getAdminUserDetail(headers, userId)
      .then(setUserDetail)
      .catch((err) => onError(err instanceof ApiError ? err.message : "Could not load user detail"))
      .finally(() => setUserDetailLoading(false));
  }

  async function runDerivedAction(userId: string, action: () => Promise<unknown>) {
    onError(null);
    try {
      await action();
      reloadUserDetail(userId);
    } catch (err) {
      onError(err instanceof ApiError ? err.message : "Action failed");
    }
  }

  /**
   * Applies an updated user to BOTH the server-table row and the shared list.
   * Uses `setAuthoritativeRow` so a list fetch that is already in flight (or a
   * later one) cannot repaint this row with a stale snapshot until the overlay
   * is cleared / expires.
   */
  const applyUser = useCallback(
    (updated: AdminUser) => {
      table.setAuthoritativeRow(updated.id, updated);
      setUsers((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      bumpOverview();
    },
    [table, setUsers, bumpOverview],
  );

  // Bounded, row-scoped reconciliation after a role save (Issue 1). On a
  // confirmed match it re-asserts the row and releases the overlay; on timeout
  // it keeps the best-known state and surfaces a "Retry refresh" affordance.
  const reconcile = useAccessReconcile({
    headers,
    assignableRoleKeys: ASSIGNABLE_ROLE_KEYS,
    onConfirmed: (fresh) => {
      applyUser(fresh);
      table.clearAuthoritativeRow(fresh.id);
    },
  });
  // Remember what each in-flight reconcile is expecting, so "Retry refresh" can
  // re-run it and re-arm the overlay with the current best-known row.
  const expectedRef = useRef<Map<string, string[]>>(new Map());
  const retryReconcile = useCallback(
    (userId: string) => {
      const expected = expectedRef.current.get(userId) ?? [];
      const best = table.rows.find((r) => r.id === userId);
      if (best) table.setAuthoritativeRow(userId, best);
      reconcile.start(userId, expected);
    },
    [table, reconcile],
  );

  const toggleActive = (u: AdminUser) => {
    if (
      !window.confirm(
        u.is_active
          ? `Deactivate ${u.email}? They will immediately lose the ability to sign in.`
          : `Reactivate ${u.email}?`,
      )
    )
      return;
    userMut.run(u.id, () => api.patchUserActive(headers, u.id, !u.is_active), {
      onSuccess: applyUser,
    });
  };

  const anyFilterActive =
    Boolean(table.q) ||
    Object.values(table.filters).some(Boolean) ||
    table.sort !== "email" ||
    table.dir !== "asc";

  return (
    <section id="admin-users" className="scroll-mt-36" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-access">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--dt-brand-red, #c92a2a)" }}>Identity and roles</p>
          <h2 className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>Users</h2>
        </div>
        <span className="rounded-full border px-3 py-1.5 text-xs font-semibold" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}>
          {table.totalCount ?? "—"} portal account{table.totalCount === 1 ? "" : "s"}
        </span>
      </div>
      {canManageFunctionRoles && (
        <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Each user&rsquo;s function roles are shown in the Assigned roles column. Use{" "}
          <span className="font-medium">Manage roles</span> to grant or revoke them; every change is audited.
        </p>
      )}

      <div role="tablist" aria-label="Users view" className="mt-4 inline-flex gap-1 rounded-xl border bg-orange-50/60 p-1 shadow-sm" style={{ borderColor: "#f4c7ad" }}>
        {(
          [
            ["byUser", "By User"],
            ["byRole", "By Role"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={usersSubView === key}
            onClick={() => setUsersSubView(key)}
            className="cursor-pointer rounded-lg border px-4 py-2 text-sm font-semibold transition-colors"
            style={
              usersSubView === key
                ? {
                    background: "white",
                    borderColor: "#f05a28",
                    color: "var(--dt-pill-active-text)",
                    boxShadow: "0 1px 3px rgb(15 23 42 / 0.08)",
                  }
                : { color: "var(--dt-text-secondary)", borderColor: "transparent" }
            }
          >
            {label}
          </button>
        ))}
      </div>

      <div hidden={usersSubView !== "byUser"}>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <input
            type="search"
            value={table.q}
            onChange={(e) => table.setQ(e.target.value)}
            placeholder="Search by email or name…"
            aria-label="Search users"
            className="w-72 dt-control"
          />
          <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Role
            <select
              value={table.filters.role ?? ""}
              onChange={(e) => table.setFilter("role", e.target.value)}
              className={`${selectCls} mt-0.5 block`}
            >
              <option value="">Any</option>
              {ROLE_FILTER_OPTIONS.map((r) => (
                <option key={r} value={r}>
                  {roleLabel(r)}
                </option>
              ))}
            </select>
          </label>
          <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Status
            <select
              value={table.filters.active ?? ""}
              onChange={(e) => table.setFilter("active", e.target.value)}
              className={`${selectCls} mt-0.5 block`}
            >
              <option value="">Any</option>
              <option value="true">Active</option>
              <option value="false">Deactivated</option>
            </select>
          </label>
          <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Access basis
            <select
              value={table.filters.access_basis ?? ""}
              onChange={(e) => table.setFilter("access_basis", e.target.value)}
              className={`${selectCls} mt-0.5 block`}
            >
              <option value="">Any</option>
              {ACCESS_BASIS_FILTER_OPTIONS.map((t) => (
                <option key={t} value={t}>
                  {ACCESS_BASIS_LABELS[t].label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
            <input
              type="checkbox"
              checked={table.filters.has_direct_grant === "true"}
              onChange={(e) => table.setFilter("has_direct_grant", e.target.checked ? "true" : "")}
            />
            Direct grant only
          </label>
          {anyFilterActive && (
            <button type="button" onClick={table.clearFilters} className={neutralOutlineBtnCls}>
              Clear
            </button>
          )}
        </div>

        <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {table.totalCount ?? "…"} user{table.totalCount === 1 ? "" : "s"}
          {table.q ? ` matching “${table.q}”` : ""}
          {table.totalPages > 1 ? ` · page ${table.page} of ${table.totalPages}` : ""}
          {table.loading ? " · loading…" : ""}
        </p>

        {table.error != null && (
          <div className="mt-2 rounded-md border border-red-200 bg-red-50 p-2 text-sm text-red-800">
            {table.error instanceof ApiError ? table.error.message : "Could not load users"}{" "}
            <button type="button" className="underline" onClick={table.reload}>
              Retry
            </button>
          </div>
        )}

        <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
          <table className="w-full text-left text-sm">
            <thead style={{ background: "var(--dt-surface-50)" }}>
              <tr>
                <th className="px-4 py-2 whitespace-nowrap" />
                <SortableTh col="email" label="Email" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
                <SortableTh col="display_name" label="Name" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
                <th className="px-4 py-2 whitespace-nowrap">Assigned roles</th>
                <th className="px-4 py-2 whitespace-nowrap">Access basis</th>
                <SortableTh col="is_active" label="Active" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
                <th className="px-4 py-2 whitespace-nowrap" />
              </tr>
            </thead>
            <tbody>
              {table.rows.length === 0 && !table.loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-4 text-center text-slate-500">
                    No users match.
                  </td>
                </tr>
              ) : (
                table.rows.map((u) => (
                  <Fragment key={u.id}>
                    <tr aria-busy={roleSavingUserId === u.id || userMut.isPendingId(u.id)} className="border-t" style={{ borderColor: roleSavingUserId === u.id || userMut.isPendingId(u.id) ? "var(--dt-brand-orange-happy, #fcb040)" : "var(--dt-border-base)", background: roleSavingUserId === u.id || userMut.isPendingId(u.id) ? "rgba(252,176,64,.06)" : undefined }}>
                      <td className="py-2 pl-4 pr-0">
                        <Avatar
                          name={u.display_name || u.email}
                          colorKey={u.email}
                          photoUrl={u.avatarUrl ?? null}
                          size="sm"
                        />
                      </td>
                      <td className="px-4 py-2">
                        <button type="button" onClick={() => toggleUserExpand(u.id)} className="underline">
                          {u.email}
                        </button>
                      </td>
                      <td className="px-4 py-2">{u.display_name || "—"}</td>
                      <td className="px-4 py-2">
                        <RoleBadges roles={u.roles ?? []} />
                        {u.is_protected && (
                          <span
                            className="ml-2 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium"
                            style={{ background: "var(--dt-surface-100)", color: "var(--dt-text-muted)" }}
                            title="Protected Portal Administrator — cannot be demoted, deactivated or deleted"
                          >
                            <span aria-hidden="true">🔒</span> Protected Portal Administrator
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-2">
                        <AccessBasisChips basis={u.access_basis} />
                      </td>
                      <td className="px-4 py-2">{u.is_active ? "Active" : "Deactivated"}</td>
                      <td className="px-4 py-2">
                        <div className="flex flex-wrap items-center gap-2">
                          {(roleSavingUserId === u.id || userMut.isPendingId(u.id)) && <InlineLoader label="Updating access…" size="xs" />}
                          {reconcile.isReconciling(u.id) && (
                            <InlineLoader label="Refreshing access…" size="xs" tone="quiet" />
                          )}
                          {reconcile.timedOutId === u.id && (
                            <span className="text-xs" style={{ color: "var(--dt-text-muted)" }} role="status">
                              Couldn&rsquo;t confirm the update.{" "}
                              <button
                                type="button"
                                className="underline"
                                onClick={() => retryReconcile(u.id)}
                              >
                                Retry refresh
                              </button>
                            </span>
                          )}
                          {u.is_protected ? (
                            <span className="text-xs text-slate-400">Access protected</span>
                          ) : (
                            <>
                              <div className={userRowActionsCls}>
                                {canManageFunctionRoles && (
                                  <button
                                    type="button"
                                    aria-expanded={editingRolesUserId === u.id}
                                    onClick={() =>
                                      setEditingRolesUserId((cur) => (cur === u.id ? null : u.id))
                                    }
                                    className={`dt-btn-branded ${userRowActionBtnCls}`}
                                  >
                                    {editingRolesUserId === u.id ? "Close roles" : "Manage roles"}
                                  </button>
                                )}
                                {canManage && (
                                  <button
                                    type="button"
                                    disabled={userMut.isPendingId(u.id)}
                                    onClick={() => toggleActive(u)}
                                    className={`${userRowActionBtnCls} border ${
                                      u.is_active
                                        ? "border-red-300 text-red-700 hover:bg-red-50"
                                        : "border-slate-300 text-slate-700 hover:bg-slate-50"
                                    }`}
                                  >
                                    {userMut.isPendingId(u.id)
                                      ? u.is_active
                                        ? "Deactivating…"
                                        : "Activating…"
                                      : u.is_active
                                        ? "Deactivate"
                                        : "Activate"}
                                  </button>
                                )}
                              </div>
                              {userMut.error?.id === u.id && (
                                <span
                                  className="text-xs"
                                  style={{ color: "var(--dt-brand-red)" }}
                                  role="alert"
                                >
                                  {userMut.error.message}{" "}
                                  <button
                                    type="button"
                                    className="underline"
                                    onClick={() => toggleActive(u)}
                                  >
                                    Retry
                                  </button>
                                </span>
                              )}
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                    {editingRolesUserId === u.id && canManageFunctionRoles && !u.is_protected && (
                      <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                        <td colSpan={7} className="px-4 py-3" style={{ background: "var(--dt-surface-50)" }}>
                          <UserRoleEditor
                            user={u}
                            allUsers={users}
                            currentUserId={me?.user_id}
                            headers={headers}
                            onClose={() => setEditingRolesUserId(null)}
                            onChanged={(authUser, expectedAssignableRoles) => {
                              // Apply the authoritative row (roles + fresh
                              // access_basis + flags), then run a bounded
                              // reconcile against the submitted assignable set.
                              applyUser(authUser);
                              expectedRef.current.set(u.id, expectedAssignableRoles);
                              reconcile.start(u.id, expectedAssignableRoles);
                              // If the admin edited their own roles, refresh
                              // /me so the nav + Overview reflect the change
                              // without a full-page reload.
                              if (me?.user_id === u.id) refetchMe();
                            }}
                            onSavingChange={(saving) => setRoleSavingUserId(saving ? u.id : null)}
                          />
                        </td>
                      </tr>
                    )}
                    {expandedUserId === u.id && (
                      <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                        <td colSpan={7} className="px-4 py-3" style={{ background: "var(--dt-surface-50)" }}>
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

                              {/* Derived access (auto Business Partner / Client Manager) */}
                              <div>
                                <div className="flex items-center gap-2">
                                  <span className="text-slate-500">Derived access (BambooHR): </span>
                                  <button
                                    type="button"
                                    className="rounded border px-2 py-0.5 text-xs underline"
                                    style={{ borderColor: "var(--dt-border-base)" }}
                                    onClick={() =>
                                      runDerivedAction(userDetail.id, () =>
                                        api.reconcileUserDerivedAccess(headers, userDetail.id)
                                      )
                                    }
                                  >
                                    Reconcile now
                                  </button>
                                </div>
                                {userDetail.derived_grants.length === 0 ? (
                                  <span className="text-slate-500">None</span>
                                ) : (
                                  <ul className="mt-1 list-inside list-disc">
                                    {userDetail.derived_grants.map((g) => {
                                      const label =
                                        g.kind === "BUSINESS_PARTNER"
                                          ? `Business Partner → ${g.employee_display_name ?? "employee"}`
                                          : `Client Manager → ${g.client_name ?? "client"} (${
                                              g.manager_scope ?? "TEAM_SCOPED"
                                            })`;
                                      const activeSuppression = userDetail.suppressions.find(
                                        (s) => s.suppression_key === g.source_key && s.is_active
                                      );
                                      return (
                                        <li key={g.id} className="flex flex-wrap items-center gap-1.5">
                                          {label} — {g.status}
                                          {g.applied ? (
                                            <span className="text-xs font-medium" style={{ color: "var(--dt-success, #15803d)" }}>
                                              applied
                                            </span>
                                          ) : (
                                            <span className="text-xs text-amber-600">
                                              not applied{g.not_applied_reason ? `: ${g.not_applied_reason}` : ""}
                                            </span>
                                          )}
                                          <span className="text-xs text-slate-400">
                                            verified {new Date(g.last_verified_at).toLocaleDateString()}
                                          </span>
                                          {activeSuppression ? (
                                            <button
                                              type="button"
                                              className="rounded border px-2 py-0.5 text-xs underline"
                                              style={{ borderColor: "var(--dt-border-base)" }}
                                              onClick={() =>
                                                runDerivedAction(userDetail.id, () =>
                                                  api.liftDerivedAccessSuppression(headers, activeSuppression.id)
                                                )
                                              }
                                            >
                                              Lift suppression
                                            </button>
                                          ) : (
                                            <button
                                              type="button"
                                              className="rounded border px-2 py-0.5 text-xs underline"
                                              style={{ borderColor: "var(--dt-border-base)" }}
                                              onClick={() => {
                                                const reason = window.prompt(
                                                  "Reason for suppressing this derived access (required):"
                                                );
                                                if (!reason || !reason.trim()) return;
                                                runDerivedAction(userDetail.id, () =>
                                                  api.suppressDerivedAccess(headers, {
                                                    source_key: g.source_key,
                                                    reason: reason.trim(),
                                                  })
                                                );
                                              }}
                                            >
                                              Suppress
                                            </button>
                                          )}
                                        </li>
                                      );
                                    })}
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

        <div className="mt-3">
          <Pagination page={table.page} totalPages={table.totalPages} onChange={table.setPage} />
        </div>
      </div>

      {usersSubView === "byRole" && (
        <ByRoleView users={users} canManage={canManageFunctionRoles} onManageAccess={manageRolesFor} />
      )}

    </section>
  );
}
