"use client";

import { Fragment, useEffect, useMemo, useState } from "react";

import {
  api,
  type AuthHeaders,
  type EffectiveAccess,
  type PermissionCatalogue,
  type PermissionCatalogueEntry,
} from "@/lib/api";
import { ApiError } from "@/lib/api";

import { ErrorState } from "../ui/EmptyState";
import { SkeletonBlock } from "../ui/Skeleton";

type UserOption = {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  roles?: string[];
  direct_permission_keys?: string[];
};

/**
 * "Effective access" inspector - the admin UI for the per-user additive
 * entitlement layer (Phase 5b redesign). Grantable Management capabilities
 * are grouped by the Management area they unlock; each row shows a
 * plain-English name, the raw permission key, the SOURCE (inherited via a
 * role / a direct grant with who-granted-it-when-why / protected), and -
 * before a grant is committed - an inline reason field plus a preview of
 * what the user will be able to do. Self-escalation and protected-owner
 * safeguards remain API-enforced; the UI never hides a control in place of
 * the backend check.
 */

// Management area a permission key belongs to + what that area unlocks.
const AREA_META: { prefixes: string[]; label: string; unlocks: string }[] = [
  { prefixes: ["access.", "derived_access."], label: "Access & Relationships", unlocks: "manage portal users, client relationships and derived access" },
  { prefixes: ["team_assignments."], label: "Team Assignments", unlocks: "curate team-scoped manager rosters" },
  { prefixes: ["dashboard_content."], label: "Dashboard Content", unlocks: "edit the Dashboard hero carousel and news feed" },
  { prefixes: ["sync."], label: "Data Synchronization", unlocks: "trigger and review BambooHR synchronization runs" },
  { prefixes: ["impersonation."], label: "Impersonation", unlocks: "view the portal as another user (read-only, audited)" },
  { prefixes: ["operational_audit.", "security_audit."], label: "Audit Log", unlocks: "read the portal's audit history" },
  { prefixes: ["portal_invitations."], label: "Portal Invitations", unlocks: "invite people to the portal and track rollout" },
  { prefixes: ["data_explorer."], label: "Data Explorer", unlocks: "browse the platform's underlying tables (read-only)" },
];

function areaFor(key: string): { label: string; unlocks: string } {
  const m = AREA_META.find((a) => a.prefixes.some((p) => key.startsWith(p)));
  return m ?? { label: "Other", unlocks: "additional Management capabilities" };
}

function fmtDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

export function EffectiveAccessPanel({
  headers,
  users,
  canManage,
}: {
  headers: AuthHeaders;
  users: UserOption[];
  canManage: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [catalogue, setCatalogue] = useState<PermissionCatalogue | null>(null);
  const [catalogueError, setCatalogueError] = useState<string | null>(null);
  const [selectedUserId, setSelectedUserId] = useState("");
  const [filter, setFilter] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [permFilter, setPermFilter] = useState("");
  const [directOnly, setDirectOnly] = useState(false);
  const [access, setAccess] = useState<EffectiveAccess | null>(null);
  const [accessLoading, setAccessLoading] = useState(false);
  const [accessError, setAccessError] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [succeededKey, setSucceededKey] = useState<string | null>(null);
  const [rowError, setRowError] = useState<{ key: string; message: string } | null>(null);
  // The key currently showing its inline reason field (grant) or confirm
  // buttons (revoke) - replaces window.prompt / window.confirm.
  const [pendingGrantKey, setPendingGrantKey] = useState<string | null>(null);
  const [pendingRevokeKey, setPendingRevokeKey] = useState<string | null>(null);
  const [reasonDraft, setReasonDraft] = useState("");

  useEffect(() => {
    if (!open || catalogue || !headers) return;
    let cancelled = false;
    api
      .getPermissionCatalogue(headers)
      .then((c) => {
        if (!cancelled) setCatalogue(c);
      })
      .catch((e) => {
        if (!cancelled) setCatalogueError(e instanceof ApiError ? e.message : "Could not load the permission catalogue");
      });
    return () => {
      cancelled = true;
    };
  }, [open, catalogue, headers]);

  useEffect(() => {
    if (!selectedUserId || !headers) {
      setAccess(null);
      return;
    }
    let cancelled = false;
    setAccessLoading(true);
    setAccessError(null);
    setRowError(null);
    setPendingGrantKey(null);
    setPendingRevokeKey(null);
    api
      .getEffectiveAccess(headers, selectedUserId)
      .then((a) => {
        if (!cancelled) setAccess(a);
      })
      .catch((e) => {
        if (!cancelled) setAccessError(e instanceof ApiError ? e.message : "Could not load this user's access");
      })
      .finally(() => {
        if (!cancelled) setAccessLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedUserId, headers]);

  const activeUsers = useMemo(() => users.filter((u) => u.is_active), [users]);

  const filteredUsers = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return activeUsers
      .filter((u) => !q || u.email.toLowerCase().includes(q) || u.display_name.toLowerCase().includes(q))
      .filter((u) => !roleFilter || (u.roles ?? []).includes(roleFilter))
      .filter((u) => !directOnly || (u.direct_permission_keys ?? []).length > 0)
      .filter(
        (u) =>
          !permFilter ||
          (u.direct_permission_keys ?? []).includes(permFilter) ||
          (u.roles ?? []).some((r) =>
            (catalogue?.permissions ?? []).some((p) => p.key === permFilter && p.granted_by_roles.includes(r)),
          ),
      );
  }, [activeUsers, filter, roleFilter, directOnly, permFilter, catalogue]);

  const shownUsers = filteredUsers.slice(0, 50);

  const grantable = useMemo(
    () => (catalogue ? catalogue.permissions.filter((p) => p.directly_grantable) : []),
    [catalogue],
  );

  // Group grantable capabilities by Management area for the card layout.
  const groups = useMemo(() => {
    const byArea = new Map<string, { unlocks: string; entries: PermissionCatalogueEntry[] }>();
    for (const entry of grantable) {
      const { label, unlocks } = areaFor(entry.key);
      if (!byArea.has(label)) byArea.set(label, { unlocks, entries: [] });
      byArea.get(label)!.entries.push(entry);
    }
    return [...byArea.entries()].map(([label, v]) => ({ label, ...v }));
  }, [grantable]);

  async function refreshAccess() {
    if (!selectedUserId || !headers) return;
    try {
      setAccess(await api.getEffectiveAccess(headers, selectedUserId));
    } catch {
      /* keep the prior view; the row error already surfaced */
    }
  }

  async function doGrant(entry: PermissionCatalogueEntry, reason: string) {
    if (!headers || !access) return;
    setBusyKey(entry.key);
    setRowError(null);
    setPendingGrantKey(null);
    try {
      const updated = await api.grantUserPermission(headers, access.user_id, entry.key, reason.trim());
      setAccess(updated);
      setSucceededKey(entry.key);
      setTimeout(() => setSucceededKey((k) => (k === entry.key ? null : k)), 2000);
    } catch (e) {
      setRowError({ key: entry.key, message: e instanceof ApiError ? e.message : "Grant failed" });
      void refreshAccess();
    } finally {
      setBusyKey(null);
      setReasonDraft("");
    }
  }

  async function doRevoke(entry: PermissionCatalogueEntry) {
    if (!headers || !access) return;
    setBusyKey(entry.key);
    setRowError(null);
    setPendingRevokeKey(null);
    try {
      const updated = await api.revokeUserPermission(headers, access.user_id, entry.key);
      setAccess(updated);
      setSucceededKey(entry.key);
      setTimeout(() => setSucceededKey((k) => (k === entry.key ? null : k)), 2000);
    } catch (e) {
      setRowError({ key: entry.key, message: e instanceof ApiError ? e.message : "Revoke failed" });
      void refreshAccess();
    } finally {
      setBusyKey(null);
    }
  }

  if (!canManage) return null;

  return (
    <div className="dt-card mt-6 p-4">
      <button
        type="button"
        className="flex w-full items-center justify-between text-left"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="text-sm font-semibold">Effective access (per-user permissions)</span>
        <span aria-hidden className="text-xs text-[var(--dt-text-secondary)]">
          {open ? "Hide" : "Show"}
        </span>
      </button>

      {open && (
        <div className="mt-4">
          <p className="mb-3 text-xs text-[var(--dt-text-secondary)]">
            Roles set the default capabilities. Here you can grant one additional Management capability to an
            individual user (additive only - never removes a role-inherited capability). Self-escalation and the
            protected Portal Administrator are enforced by the API.
          </p>

          {catalogueError && <ErrorState message={catalogueError} />}

          <label className="mb-1 block text-xs font-medium" htmlFor="eap-user-filter">
            Find a user
          </label>
          <input
            id="eap-user-filter"
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Search by name or email"
            className="mb-2 h-9 w-full max-w-md rounded-md border px-3 text-sm"
          />
          <div className="mb-2 flex flex-wrap items-center gap-3 text-xs">
            <label className="flex items-center gap-1">
              Role
              <select
                value={roleFilter}
                onChange={(e) => setRoleFilter(e.target.value)}
                className="h-8 rounded-md border px-2"
                aria-label="Filter users by role"
              >
                <option value="">Any</option>
                {Object.entries(catalogue?.roles ?? {}).map(([key, name]) => (
                  <option key={key} value={key}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-1">
              Effective permission
              <select
                value={permFilter}
                onChange={(e) => setPermFilter(e.target.value)}
                className="h-8 rounded-md border px-2"
                aria-label="Filter users by effective permission"
              >
                <option value="">Any</option>
                {(catalogue?.permissions ?? [])
                  .filter((p) => p.directly_grantable)
                  .map((p) => (
                    <option key={p.key} value={p.key}>
                      {p.key}
                    </option>
                  ))}
              </select>
            </label>
            <label className="flex items-center gap-1">
              <input
                type="checkbox"
                checked={directOnly}
                onChange={(e) => setDirectOnly(e.target.checked)}
                aria-label="Only users with a direct grant"
              />
              Has a direct grant
            </label>
          </div>
          <p className="mb-1 text-[11px] text-[var(--dt-text-secondary)]">
            Showing {shownUsers.length} of {filteredUsers.length}
            {filteredUsers.length > shownUsers.length ? " (refine the search to narrow this list)" : ""}
          </p>
          <div className="mb-4 max-h-40 overflow-y-auto rounded-md border">
            {shownUsers.length === 0 ? (
              <p className="p-2 text-xs text-[var(--dt-text-secondary)]">No matching active users.</p>
            ) : (
              shownUsers.map((u) => (
                <button
                  type="button"
                  key={u.id}
                  onClick={() => setSelectedUserId(u.id)}
                  className={`block w-full px-3 py-1.5 text-left text-sm hover:bg-[var(--dt-surface-2)] ${
                    u.id === selectedUserId ? "bg-[var(--dt-surface-2)] font-medium" : ""
                  }`}
                >
                  {u.display_name}{" "}
                  <span className="text-xs text-[var(--dt-text-secondary)]">{u.email}</span>
                </button>
              ))
            )}
          </div>

          {accessLoading && <SkeletonBlock className="h-40" />}
          {accessError && <ErrorState message={accessError} onRetry={() => setSelectedUserId(selectedUserId)} />}

          {access && !accessLoading && (
            <div>
              <div className="mb-3 text-sm">
                <span className="font-semibold">{access.display_name}</span>{" "}
                <span className="text-xs text-[var(--dt-text-secondary)]">{access.email}</span>
                <div className="mt-1 text-xs text-[var(--dt-text-secondary)]">
                  Roles: {access.roles.length ? access.roles.join(", ") : "none"}
                  {access.is_portal_admin ? " · Portal Administrator (holds every capability, protected)" : ""}
                </div>
              </div>

              <div className="space-y-4">
                {groups.map((group) => (
                  <div key={group.label}>
                    <div className="mb-1.5">
                      <div className="text-xs font-semibold uppercase tracking-wide text-[var(--dt-text-secondary)]">
                        {group.label}
                      </div>
                      <div className="text-[11px] text-[var(--dt-text-secondary)]">Unlocks: {group.unlocks}</div>
                    </div>
                    <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                      {group.entries.map((entry) => {
                        const inheritedVia = entry.granted_by_roles.filter((r) => access.roles.includes(r));
                        const isProtected = access.is_portal_admin;
                        const isInherited = inheritedVia.length > 0 || isProtected;
                        const directRow = access.direct_grants.find(
                          (g) => g.permission_key === entry.key && g.revoked_at == null,
                        );
                        const effective = access.effective_permissions.includes(entry.key);
                        const busy = busyKey === entry.key;
                        const showGrantForm = pendingGrantKey === entry.key;
                        const showRevokeConfirm = pendingRevokeKey === entry.key;
                        return (
                          <div key={entry.key} className="rounded-md border p-3">
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="text-sm font-medium">{entry.description || entry.key}</div>
                                <div className="font-mono text-[11px] text-[var(--dt-text-secondary)]">{entry.key}</div>
                              </div>
                              <label className="flex shrink-0 items-center gap-1 text-xs">
                                <input
                                  type="checkbox"
                                  checked={effective}
                                  disabled={isInherited || busy}
                                  onChange={() => {
                                    setRowError(null);
                                    if (directRow) {
                                      setPendingRevokeKey(entry.key);
                                      setPendingGrantKey(null);
                                    } else {
                                      setPendingGrantKey(entry.key);
                                      setPendingRevokeKey(null);
                                      setReasonDraft("");
                                    }
                                  }}
                                  aria-label={`${effective ? "Remove" : "Grant"} ${entry.key}`}
                                />
                                {busy ? "…" : succeededKey === entry.key ? "Saved" : effective ? "On" : "Off"}
                              </label>
                            </div>

                            <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                              {isProtected ? (
                                <span className="rounded bg-[var(--dt-surface-2)] px-1.5 py-0.5" title="Protected Portal Administrator - the API is the guard">
                                  Protected · via Portal Administrator
                                </span>
                              ) : inheritedVia.length > 0 ? (
                                <span className="rounded bg-[var(--dt-surface-2)] px-1.5 py-0.5">
                                  Inherited via {inheritedVia.join(", ")}
                                </span>
                              ) : null}
                              {directRow && (
                                <span className="rounded bg-[color:var(--dt-brand-orange)]/12 px-1.5 py-0.5 text-[var(--dt-brand-orange)]">
                                  Direct grant
                                </span>
                              )}
                            </div>

                            {directRow && (
                              <div className="mt-1 text-[11px] text-[var(--dt-text-secondary)]">
                                Granted{directRow.granted_by_label ? ` by ${directRow.granted_by_label}` : ""} on{" "}
                                {fmtDate(directRow.granted_at)}
                                {directRow.reason ? (
                                  <>
                                    {" "}
                                    — <span>Reason: {directRow.reason}</span>
                                  </>
                                ) : null}
                              </div>
                            )}

                            {showGrantForm && !isInherited && (
                              <div className="mt-2 rounded border border-dashed p-2">
                                <p className="text-[11px] text-[var(--dt-text-secondary)]">
                                  After this change, {access.display_name} will be able to {areaFor(entry.key).unlocks}.
                                </p>
                                <input
                                  type="text"
                                  autoFocus
                                  value={reasonDraft}
                                  onChange={(e) => setReasonDraft(e.target.value)}
                                  placeholder="Reason (required)"
                                  aria-label={`Reason for granting ${entry.key}`}
                                  className="mt-1 h-8 w-full rounded border px-2 text-xs"
                                />
                                <div className="mt-1.5 flex gap-2">
                                  <button
                                    type="button"
                                    disabled={!reasonDraft.trim() || busy}
                                    onClick={() => doGrant(entry, reasonDraft)}
                                    className="rounded bg-[var(--dt-brand-orange)] px-2 py-0.5 text-[11px] font-medium text-white disabled:opacity-50"
                                  >
                                    Grant
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setPendingGrantKey(null);
                                      setReasonDraft("");
                                    }}
                                    className="rounded border px-2 py-0.5 text-[11px]"
                                  >
                                    Cancel
                                  </button>
                                </div>
                              </div>
                            )}

                            {showRevokeConfirm && directRow && (
                              <div className="mt-2 rounded border border-dashed p-2 text-[11px]">
                                <p className="text-[var(--dt-text-secondary)]">
                                  Remove this direct grant? {access.display_name} keeps any role-inherited access.
                                </p>
                                <div className="mt-1.5 flex gap-2">
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => doRevoke(entry)}
                                    className="rounded bg-[var(--dt-brand-red,#bf1e2e)] px-2 py-0.5 font-medium text-white disabled:opacity-50"
                                  >
                                    Remove grant
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setPendingRevokeKey(null)}
                                    className="rounded border px-2 py-0.5"
                                  >
                                    Keep it
                                  </button>
                                </div>
                              </div>
                            )}

                            {rowError?.key === entry.key && (
                              <div className="mt-1 text-[11px] text-[var(--dt-danger,#bf1e2e)]">
                                {rowError.message}{" "}
                                <button
                                  type="button"
                                  className="underline"
                                  onClick={() =>
                                    directRow ? doRevoke(entry) : reasonDraft.trim() && doGrant(entry, reasonDraft)
                                  }
                                >
                                  Retry
                                </button>
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>

              {access.direct_grants.some((g) => g.revoked_at != null) && (
                <details className="mt-3 text-xs">
                  <summary className="cursor-pointer text-[var(--dt-text-secondary)]">Revoked direct grants</summary>
                  <ul className="mt-1 space-y-0.5">
                    {access.direct_grants
                      .filter((g) => g.revoked_at != null)
                      .map((g) => (
                        <Fragment key={g.permission_key}>
                          <li>
                            {g.permission_key} — revoked
                            {g.revoked_by_label ? ` by ${g.revoked_by_label}` : ""}
                          </li>
                        </Fragment>
                      ))}
                  </ul>
                </details>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
