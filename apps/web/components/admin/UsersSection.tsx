"use client";

import { Fragment, useEffect, useState } from "react";

import {
  api,
  ApiError,
  type AdminUser,
  type AdminUserDetail,
  type AuthHeaders,
  type Me,
} from "@/lib/api";
import { useMutation } from "@/lib/useMutation";

import { Avatar } from "../ui/Avatar";
import { SourceBadge } from "../ui/Badge";
import { Pagination } from "../ui/Pagination";
import { EffectiveAccessPanel } from "./EffectiveAccessPanel";
import {
  ByRoleView,
  destructiveOutlineBtnCls,
  neutralOutlineBtnCls,
  RoleBadges,
  rowPrimaryBtnCls,
  USERS_PAGE_SIZE,
  UserRoleEditor,
} from "./adminShared";

/**
 * The Access & Relationships > Users sub-section, extracted from
 * AdminView (Phase 3c decomposition). The `users` array itself is owned
 * by AdminView because several sibling sections (Relationships, Team
 * Assignments, the pickers, the last-admin guard) read the same list;
 * everything that is Users-only - the search box, pagination, the
 * expand/detail panel, the inline role editor, and their per-row
 * mutation state - lives here.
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
  const [userSearch, setUserSearch] = useState("");
  const [expandedUserId, setExpandedUserId] = useState<string | null>(null);
  const [userDetail, setUserDetail] = useState<AdminUserDetail | null>(null);
  const [userDetailLoading, setUserDetailLoading] = useState(false);
  // Which user's inline function-role editor is open (one at a time).
  const [editingRolesUserId, setEditingRolesUserId] = useState<string | null>(null);
  // By User (default, user-first) vs By Role (role-first, "who has this role")
  // - both views read the same already-fetched `users` array, no extra request.
  const [usersSubView, setUsersSubView] = useState<"byUser" | "byRole">("byUser");
  const [userPage, setUserPage] = useState(1);

  // Only a Portal Administrator may grant/revoke function roles - the
  // backend enforces this independently (403 otherwise).
  const canManageFunctionRoles = me?.roles?.includes("portal_administrator") ?? false;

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

  /** Runs a derived-access admin action, then refreshes the open user detail. */
  async function runDerivedAction(userId: string, action: () => Promise<unknown>) {
    onError(null);
    try {
      await action();
      reloadUserDetail(userId);
    } catch (err) {
      onError(err instanceof ApiError ? err.message : "Action failed");
    }
  }

  /*
   * Any change to what the Users list is filtered by returns to page 1 -
   * otherwise a search typed while on page 3 would show page 3 of the new
   * (usually much shorter) result set, which reads as "no results".
   */
  useEffect(() => {
    setUserPage(1);
  }, [userSearch, usersSubView]);

  const filteredUsers = userSearch.trim()
    ? users.filter((u) => `${u.email} ${u.display_name}`.toLowerCase().includes(userSearch.trim().toLowerCase()))
    : users;

  /*
   * Client-side pagination over the already-fetched GET /admin/users
   * response, matching the Data Explorer's own 25-row page size.
   *
   * Deliberately NOT server-side: /admin/users returns the portal's full
   * user list in one payload that this page already needs in memory for
   * several other things on the same screen (the Relationships and
   * Impersonation pickers, the By Role view, and activeAdminCount's
   * last-admin guard all read `users`, not a page of it).
   */
  const totalUserPages = Math.max(1, Math.ceil(filteredUsers.length / USERS_PAGE_SIZE));
  const usersPage = Math.min(userPage, totalUserPages);
  const pagedUsers = filteredUsers.slice((usersPage - 1) * USERS_PAGE_SIZE, usersPage * USERS_PAGE_SIZE);

  return (
    <section id="admin-users" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-access">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Users
      </h2>
      {canManageFunctionRoles && (
        <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Each user&rsquo;s function roles are shown in the Assigned roles column. Use{" "}
          <span className="font-medium">Manage roles</span> to grant or revoke them; every change is audited.
        </p>
      )}

      <div role="tablist" aria-label="Users view" className="mt-3 inline-flex gap-1 rounded-md border p-0.5" style={{ borderColor: "var(--dt-border-base)" }}>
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
            className="rounded px-3 py-1 text-sm font-medium"
            style={
              usersSubView === key
                ? {
                    background: "var(--dt-pill-active-bg)",
                    borderColor: "var(--dt-pill-active-border)",
                    color: "var(--dt-pill-active-text)",
                  }
                : { color: "var(--dt-text-secondary)" }
            }
          >
            {label}
          </button>
        ))}
      </div>

      <div hidden={usersSubView !== "byUser"}>
        <input
          type="search"
          value={userSearch}
          onChange={(e) => setUserSearch(e.target.value)}
          placeholder="Search by email or name…"
          aria-label="Search users"
          className="mt-3 w-72 dt-control"
        />

        <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {filteredUsers.length} user{filteredUsers.length === 1 ? "" : "s"}
          {userSearch.trim() ? ` matching “${userSearch.trim()}”` : ""}
          {totalUserPages > 1 ? ` · page ${usersPage} of ${totalUserPages}` : ""}
        </p>

        <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
          <table className="w-full text-left text-sm">
            <thead style={{ background: "var(--dt-surface-50)" }}>
              <tr>
                {["", "Email", "Name", "Assigned roles", "Active", ""].map((h, i) => (
                  <th key={h || `blank-${i}`} className="px-4 py-2 whitespace-nowrap">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filteredUsers.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-4 text-center text-slate-500">
                    No users match.
                  </td>
                </tr>
              ) : (
                pagedUsers.map((u) => (
                  <Fragment key={u.id}>
                    <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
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
                      <td className="px-4 py-2">{u.is_active ? "Active" : "Deactivated"}</td>
                      <td className="px-4 py-2">
                        <div className="flex flex-wrap items-center gap-2">
                          {u.is_protected ? (
                            <span className="text-xs text-slate-400">Access protected</span>
                          ) : (
                            <>
                              {canManageFunctionRoles && (
                                <button
                                  type="button"
                                  aria-expanded={editingRolesUserId === u.id}
                                  onClick={() =>
                                    setEditingRolesUserId((cur) => (cur === u.id ? null : u.id))
                                  }
                                  className={rowPrimaryBtnCls}
                                >
                                  {editingRolesUserId === u.id ? "Close roles" : "Manage roles"}
                                </button>
                              )}
                              <button
                                type="button"
                                disabled={userMut.isPendingId(u.id)}
                                onClick={() => {
                                  if (
                                    !window.confirm(
                                      u.is_active
                                        ? `Deactivate ${u.email}? They will immediately lose the ability to sign in.`
                                        : `Reactivate ${u.email}?`,
                                    )
                                  )
                                    return;
                                  userMut.run(
                                    u.id,
                                    () => api.patchUserActive(headers, u.id, !u.is_active),
                                    {
                                      onSuccess: (updated) => {
                                        setUsers((prev) =>
                                          prev.map((x) => (x.id === updated.id ? updated : x)),
                                        );
                                        bumpOverview();
                                      },
                                    },
                                  );
                                }}
                                className={u.is_active ? destructiveOutlineBtnCls : neutralOutlineBtnCls}
                              >
                                {userMut.isPendingId(u.id)
                                  ? u.is_active
                                    ? "Deactivating…"
                                    : "Activating…"
                                  : u.is_active
                                    ? "Deactivate"
                                    : "Activate"}
                              </button>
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
                                    onClick={() =>
                                      userMut.run(
                                        u.id,
                                        () => api.patchUserActive(headers, u.id, !u.is_active),
                                        {
                                          onSuccess: (updated) => {
                                            setUsers((prev) =>
                                              prev.map((x) => (x.id === updated.id ? updated : x)),
                                            );
                                            bumpOverview();
                                          },
                                        },
                                      )
                                    }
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
                        <td colSpan={6} className="px-4 py-3" style={{ background: "var(--dt-surface-50)" }}>
                          <UserRoleEditor
                            user={u}
                            allUsers={users}
                            currentUserId={me?.user_id}
                            headers={headers}
                            onClose={() => setEditingRolesUserId(null)}
                            onChanged={(roles) => {
                              const rolesList = [...roles];
                              setUsers((prev) =>
                                prev.map((x) =>
                                  x.id === u.id
                                    ? {
                                        ...x,
                                        roles: rolesList,
                                        is_portal_admin: roles.has("portal_administrator"),
                                      }
                                    : x,
                                ),
                              );
                              bumpOverview();
                              // If the admin edited their own roles, refresh
                              // /me so the nav + Overview reflect the change
                              // without a full-page reload.
                              if (me?.user_id === u.id) refetchMe();
                            }}
                          />
                        </td>
                      </tr>
                    )}
                    {expandedUserId === u.id && (
                      <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                        <td colSpan={6} className="px-4 py-3" style={{ background: "var(--dt-surface-50)" }}>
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

        {/* Shared pager (same component as Assigned Team, Leave, the Data
            Explorer and Audit history); it renders nothing at one page. */}
        <div className="mt-3">
          <Pagination page={usersPage} totalPages={totalUserPages} onChange={setUserPage} />
        </div>
      </div>

      {usersSubView === "byRole" && (
        <ByRoleView users={users} canManage={canManageFunctionRoles} onManageAccess={manageRolesFor} />
      )}

      <EffectiveAccessPanel headers={headers} users={users} canManage={canManageFunctionRoles} />
    </section>
  );
}
