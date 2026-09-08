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
 * entitlement layer (Phase 5). One card per Management capability, each
 * showing: inherited-from-role (locked, "via <role>"), a direct grant
 * (who / when / why), and the effective state as a real toggle. Turning a
 * not-inherited capability on prompts for a reason and calls
 * POST /admin/users/{id}/permissions; turning off a direct grant calls
 * DELETE. Fully self-contained - fetches its own catalogue + effective
 * access; the only thing it needs from the page is auth headers and the
 * already-loaded user list.
 */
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
  const [rowError, setRowError] = useState<{ key: string; message: string } | null>(null);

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

  const filteredUsers = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return users
      .filter((u) => u.is_active)
      .filter((u) => !q || u.email.toLowerCase().includes(q) || u.display_name.toLowerCase().includes(q))
      .filter((u) => !roleFilter || (u.roles ?? []).includes(roleFilter))
      .filter((u) => !directOnly || (u.direct_permission_keys ?? []).length > 0)
      .filter(
        (u) =>
          !permFilter ||
          (u.direct_permission_keys ?? []).includes(permFilter) ||
          (u.roles ?? []).some((r) => (catalogue?.permissions ?? []).some(
            (p) => p.key === permFilter && p.granted_by_roles.includes(r),
          )),
      )
      .slice(0, 50);
  }, [users, filter, roleFilter, directOnly, permFilter, catalogue]);

  const grantable = useMemo(
    () => (catalogue ? catalogue.permissions.filter((p) => p.directly_grantable) : []),
    [catalogue],
  );

  async function refreshAccess() {
    if (!selectedUserId || !headers) return;
    try {
      setAccess(await api.getEffectiveAccess(headers, selectedUserId));
    } catch {
      /* keep the prior view; the row error already surfaced */
    }
  }

  async function onGrant(entry: PermissionCatalogueEntry) {
    if (!headers || !access) return;
    const reason = window.prompt(
      `Reason for granting "${entry.key}" directly to ${access.display_name}:`,
      "",
    );
    if (reason == null || !reason.trim()) return;
    setBusyKey(entry.key);
    setRowError(null);
    try {
      const updated = await api.grantUserPermission(headers, access.user_id, entry.key, reason.trim());
      setAccess(updated);
    } catch (e) {
      setRowError({ key: entry.key, message: e instanceof ApiError ? e.message : "Grant failed" });
      void refreshAccess();
    } finally {
      setBusyKey(null);
    }
  }

  async function onRevoke(entry: PermissionCatalogueEntry) {
    if (!headers || !access) return;
    if (!window.confirm(`Remove the direct "${entry.key}" grant from ${access.display_name}?`)) return;
    setBusyKey(entry.key);
    setRowError(null);
    try {
      const updated = await api.revokeUserPermission(headers, access.user_id, entry.key);
      setAccess(updated);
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
            individual user (additive only - never removes a role-inherited capability).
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
                  <option key={key} value={key}>{name}</option>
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
                    <option key={p.key} value={p.key}>{p.key}</option>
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
          <div className="mb-4 max-h-40 overflow-y-auto rounded-md border">
            {filteredUsers.length === 0 ? (
              <p className="p-2 text-xs text-[var(--dt-text-secondary)]">No matching active users.</p>
            ) : (
              filteredUsers.map((u) => (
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
                  {access.is_portal_admin ? " · Portal Administrator (holds every capability)" : ""}
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                {grantable.map((entry) => {
                  const inheritedVia = entry.granted_by_roles.filter((r) => access.roles.includes(r));
                  const isInherited = inheritedVia.length > 0 || access.is_portal_admin;
                  const directRow = access.direct_grants.find(
                    (g) => g.permission_key === entry.key && g.revoked_at == null,
                  );
                  const effective = access.effective_permissions.includes(entry.key);
                  const busy = busyKey === entry.key;
                  return (
                    <div key={entry.key} className="rounded-md border p-3">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="text-sm font-medium">{entry.key}</div>
                          <div className="text-xs text-[var(--dt-text-secondary)]">{entry.description}</div>
                        </div>
                        <label className="flex shrink-0 items-center gap-1 text-xs">
                          <input
                            type="checkbox"
                            checked={effective}
                            disabled={isInherited || busy}
                            onChange={() => (directRow ? onRevoke(entry) : onGrant(entry))}
                            aria-label={`${effective ? "Remove" : "Grant"} ${entry.key}`}
                          />
                          {busy ? "…" : effective ? "On" : "Off"}
                        </label>
                      </div>
                      <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                        {isInherited && (
                          <span className="rounded bg-[var(--dt-surface-2)] px-1.5 py-0.5">
                            {access.is_portal_admin ? "via Portal Administrator" : `via ${inheritedVia.join(", ")}`}
                          </span>
                        )}
                        {directRow && (
                          <span className="rounded bg-[color:var(--dt-brand-orange)]/12 px-1.5 py-0.5 text-[var(--dt-brand-orange)]">
                            Direct{directRow.granted_by_label ? ` · ${directRow.granted_by_label}` : ""}
                          </span>
                        )}
                      </div>
                      {directRow?.reason && (
                        <div className="mt-1 text-[11px] text-[var(--dt-text-secondary)]">
                          Reason: {directRow.reason}
                        </div>
                      )}
                      {rowError?.key === entry.key && (
                        <div className="mt-1 text-[11px] text-[var(--dt-danger,#bf1e2e)]">{rowError.message}</div>
                      )}
                    </div>
                  );
                })}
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
