"use client";

import { HelpLink } from "@/components/help/HelpLink";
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
  {
    prefixes: ["access.", "access_users.", "access_relationships.", "access_effective.", "access_lookup.", "derived_access.", "preassignments."],
    label: "Access & Relationships",
    unlocks: "manage portal users, client relationships, derived access and pre-login identity search",
  },
  {
    prefixes: ["team_assignments."],
    label: "Team Assignments",
    unlocks: "view effective teams, curate team-scoped manager rosters and manage BambooHR exclusions",
  },
  { prefixes: ["dashboard_content."], label: "Dashboard Content", unlocks: "edit the Dashboard hero carousel and news feed" },
  { prefixes: ["sync."], label: "Data Synchronization", unlocks: "trigger and review BambooHR synchronization runs" },
  { prefixes: ["impersonation."], label: "Impersonation", unlocks: "view the portal as another user (read-only, audited)" },
  { prefixes: ["operational_audit.", "security_audit."], label: "Audit Log", unlocks: "read the portal's audit history" },
  { prefixes: ["portal_invitations."], label: "Portal Invitations", unlocks: "invite people to the portal and track rollout" },
  { prefixes: ["data_explorer."], label: "Data Explorer", unlocks: "browse the platform's underlying tables (read-only)" },
  { prefixes: ["client_documents."], label: "Client Documents", unlocks: "upload and manage the PDF brochures each client sees in Client Services" },
  { prefixes: ["merchandise_catalogue."], label: "Merchandise Catalogue", unlocks: "create, publish and maintain Branded Merchandise products, images, variants and measurements" },
  { prefixes: ["merchandise_requests."], label: "Merchandise Requests", unlocks: "see the merchandise request log and confirm requests whose HubSpot ticket is uncertain" },
];

const BASELINE_GROUP = {
  label: "Baseline — every signed-in user",
  unlocks: "the Dashboard, Assigned Team, Leave and Calendar pages (rows still limited by the user's client relationships)",
};
// Fallback for an older API build that doesn't send is_baseline.
const BASELINE_KEYS = ["dashboard.view", "staff.view", "leave.view", "calendar.view"];

type NotGrantableReason = "baseline" | "legacy" | "portal_administrator_only";

function isBaselineEntry(entry: PermissionCatalogueEntry): boolean {
  return entry.is_baseline ?? BASELINE_KEYS.includes(entry.key);
}

function notGrantableReason(entry: PermissionCatalogueEntry): NotGrantableReason | null {
  if (entry.directly_grantable) return null;
  if (entry.not_grantable_reason) return entry.not_grantable_reason;
  if (isBaselineEntry(entry)) return "baseline";
  if ((LEGACY_KEYS as readonly string[]).includes(entry.key)) return "legacy";
  return "portal_administrator_only";
}

function replacementsFor(entry: PermissionCatalogueEntry): readonly string[] {
  return entry.replaced_by?.length ? entry.replaced_by : (LEGACY_COVERAGE[entry.key] ?? []);
}

const NOT_GRANTABLE_TITLE: Record<NotGrantableReason, string> = {
  baseline: "Held by every active user. It can't be granted or revoked per user.",
  legacy: "Retired from new grants. Grant the replacement permission(s) instead.",
  portal_administrator_only: "Only available through the Portal Administrator role.",
};

function areaFor(key: string): { label: string; unlocks: string } {
  const m = AREA_META.find((a) => a.prefixes.some((p) => key.startsWith(p)));
  return m ?? { label: "Other", unlocks: "additional Management capabilities" };
}

function fmtDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString();
}

// v2.10.0 (Part 2 item 1/6 of the approved plan): access.manage and
// team_assignments.manage moved into the backend's non-grantable set -
// retired from NEW direct grants only. Mirrors
// app/models/rbac.py::LEGACY_NON_GRANTABLE_REPLACEMENTS exactly, so the
// frontend's "which legacy key covers which granular key" knowledge never
// drifts from the backend's own OR-gate enforcement.
const LEGACY_KEYS = ["access.manage", "team_assignments.manage"] as const;
const LEGACY_COVERAGE: Record<string, readonly string[]> = {
  "team_assignments.manage": [
    "team_assignments.view",
    "team_assignments.manage_assignments",
    "team_assignments.manage_exclusions",
  ],
  "access.manage": [
    "access_users.view",
    "access_users.manage",
    "access_relationships.view",
    "access_relationships.manage",
    "access_effective.view",
    "preassignments.view",
    "preassignments.manage",
    "access_lookup.view",
  ],
};

export function EffectiveAccessPanel({
  headers,
  users,
  canManage,
  active = false,
}: {
  headers: AuthHeaders;
  users: UserOption[];
  canManage: boolean;
  active?: boolean;
}) {
  // Keep this lazy: the prominent section navigator above links here, while
  // the catalogue is fetched only when an administrator chooses to open it.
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
    if (active) setOpen(true);
  }, [active]);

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

  const heldDirectKeys = useMemo(
    () => new Set((access?.direct_grants ?? []).filter((g) => g.revoked_at == null).map((g) => g.permission_key)),
    [access],
  );

  // Uniform catalogue (Effective Access consistency fix): every user sees
  // the SAME complete capability catalogue, current and legacy alike - the
  // card list is never derived from the selected user's own grants. What
  // legitimately differs per user is each card's On/Off/inherited/direct/
  // legacy-held/not-grantable STATE, rendered below, never which cards
  // exist. A legacy (directly_grantable: false) card still renders for a
  // user who has never held it - disabled for new grants, with its
  // replacement permissions shown - so the catalogue the admin sees never
  // changes shape between users.
  const grantable = useMemo(() => catalogue?.permissions ?? [], [catalogue]);

  // Legacy keys the selected user currently holds as an ACTIVE direct
  // grant - used for the inline "revoking this won't actually remove
  // access" warning (Part 2 item 6) below.
  const heldLegacyKeys = useMemo(
    () => LEGACY_KEYS.filter((k) => heldDirectKeys.has(k)),
    [heldDirectKeys],
  );

  // Group grantable capabilities by Management area for the card layout.
  const groups = useMemo(() => {
    const byArea = new Map<string, { unlocks: string; entries: PermissionCatalogueEntry[] }>();
    // Baseline group first, so it's clear these are held by everyone.
    byArea.set(BASELINE_GROUP.label, { unlocks: BASELINE_GROUP.unlocks, entries: [] });
    for (const entry of grantable) {
      const { label, unlocks } = isBaselineEntry(entry) ? BASELINE_GROUP : areaFor(entry.key);
      if (!byArea.has(label)) byArea.set(label, { unlocks, entries: [] });
      byArea.get(label)!.entries.push(entry);
    }
    return [...byArea.entries()].filter(([, v]) => v.entries.length > 0).map(([label, v]) => ({ label, ...v }));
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
    <div id="admin-effective-access" className="scroll-mt-36 overflow-hidden rounded-xl border bg-white shadow-sm" style={{ borderColor: "#f4c7ad" }}>
      <button
        type="button"
        className="flex w-full cursor-pointer items-center justify-between gap-4 px-5 py-4 text-left transition-colors hover:bg-orange-50/70"
        style={{ background: open ? "linear-gradient(110deg, #fff7ed, white)" : undefined }}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <span><span className="block text-xs font-semibold uppercase tracking-[0.16em] text-red-700">Individual capability grants</span><span className="mt-1 block text-base font-semibold">Effective access (per-user permissions)</span><span className="mt-0.5 block text-xs font-normal text-[var(--dt-text-secondary)]">Preview inherited and directly granted Management permissions.</span></span>
        <span aria-hidden className="grid h-8 w-8 shrink-0 place-items-center rounded-full border text-lg font-medium text-orange-700" style={{ borderColor: "#f4c7ad", background: "white" }}>{open ? "−" : "+"}</span>
      </button>

      {open && (
        <div className="border-t p-4 sm:p-5" style={{ borderColor: "var(--dt-border-base)", background: "#fcfcfd" }}>
          <p className="mb-3 text-xs text-[var(--dt-text-secondary)]">
            Roles set the default capabilities. Here you can grant one additional Management capability to an
            individual user (additive only - never removes a role-inherited capability). Self-escalation and the
            protected Portal Administrator are enforced by the API.
          </p>
          <div className="mb-3">
            <HelpLink article="effective-access" about="Effective Access" />
          </div>

          {catalogueError && <ErrorState message={catalogueError} />}

          <div className="grid gap-4 lg:grid-cols-[minmax(270px,0.72fr)_minmax(0,1.55fr)] lg:items-start">
          <aside className="rounded-xl border bg-white p-3 shadow-sm" style={{ borderColor: "#eadfd8" }}>
          <label className="mb-1 block text-xs font-semibold" htmlFor="eap-user-filter">
            Find a user
          </label>
          <input
            id="eap-user-filter"
            type="text"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Search by name or email"
            className="mb-3 h-10 w-full rounded-lg border px-3 text-sm"
            style={{ borderColor: "#eadfd8" }}
          />
          <div className="mb-3 grid grid-cols-2 gap-2 text-xs">
            <label className="grid gap-1">
              Role
              <select
                value={roleFilter}
                onChange={(e) => setRoleFilter(e.target.value)}
                className="h-9 min-w-0 rounded-lg border px-2"
                style={{ borderColor: "#eadfd8" }}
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
            <label className="grid gap-1">
              Effective permission
              <select
                value={permFilter}
                onChange={(e) => setPermFilter(e.target.value)}
                className="h-9 min-w-0 rounded-lg border px-2"
                style={{ borderColor: "#eadfd8" }}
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
            <label className="col-span-2 flex items-center gap-2 rounded-lg bg-orange-50/70 px-2.5 py-2">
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
          <div className="max-h-[32rem] space-y-1 overflow-y-auto rounded-lg border bg-slate-50/60 p-1.5" style={{ borderColor: "#eadfd8" }}>
            {shownUsers.length === 0 ? (
              <p className="p-2 text-xs text-[var(--dt-text-secondary)]">No matching active users.</p>
            ) : (
              shownUsers.map((u) => (
                <button
                  type="button"
                  key={u.id}
                  onClick={() => setSelectedUserId(u.id)}
                  className={`block w-full cursor-pointer rounded-lg border px-3 py-2.5 text-left text-sm transition ${
                    u.id === selectedUserId ? "border-orange-300 bg-orange-50 shadow-sm" : "border-transparent bg-white hover:border-orange-200 hover:bg-orange-50/50"
                  }`}
                >
                  <span className="block truncate font-medium">{u.display_name}</span>
                  <span className="block truncate text-xs text-[var(--dt-text-secondary)]">{u.email}</span>
                </button>
              ))
            )}
          </div>
          </aside>

          <main className="min-w-0 rounded-xl border bg-white p-3 shadow-sm sm:p-4" style={{ borderColor: "#eadfd8" }}>

          {accessLoading && <SkeletonBlock className="h-40" />}
          {accessError && <ErrorState message={accessError} onRetry={() => setSelectedUserId(selectedUserId)} />}

          {access && !accessLoading && (
            <div>
              <div className="mb-4 rounded-xl border border-orange-100 bg-gradient-to-r from-orange-50 to-amber-50/60 p-3 text-sm">
                <span className="font-semibold">{access.display_name}</span>{" "}
                <span className="text-xs text-[var(--dt-text-secondary)]">{access.email}</span>
                <div className="mt-1 text-xs text-[var(--dt-text-secondary)]">
                  Roles: {access.roles.length ? access.roles.join(", ") : "none"}
                  {access.is_portal_admin ? " · Portal Administrator (holds every capability, protected)" : ""}
                </div>
                <div className="mt-1 text-[11px] text-[var(--dt-text-secondary)]">
                  Client relationships control which clients&apos; data this user sees, not these capabilities. Manage them in Access &amp; Relationships.
                </div>
              </div>

              <div className="space-y-3">
                {groups.map((group) => (
                  <section key={group.label} className="overflow-hidden rounded-2xl bg-slate-50/65 shadow-[inset_0_0_0_1px_rgba(226,232,240,.75)]">
                    <div className="px-4 py-3">
                      <div className="text-xs font-semibold uppercase tracking-wide text-[var(--dt-text-secondary)]">
                        {group.label}
                      </div>
                      <div className="text-[11px] text-[var(--dt-text-secondary)]">Unlocks: {group.unlocks}</div>
                    </div>
                    <div className="grid grid-cols-1 gap-2 px-3 pb-3 xl:grid-cols-2">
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
                        // Two distinct things: directly_grantable=false can
                        // mean either "legacy, retired from new grants but
                        // historically held by some users" (team_assignments
                        // .manage, access.manage - tagged below with the
                        // Legacy badge + replacement keys) or "baseline,
                        // never independently grantable at all" (e.g.
                        // staff.view). Both are equally non-offerable for a
                        // NEW grant unless already held, but only the former
                        // is "Legacy" in the UI sense.
                        const reason = notGrantableReason(entry);
                        const isLegacy = reason === "legacy";
                        const isBaseline = reason === "baseline";
                        const replacements = replacementsFor(entry);
                        const canOfferNewGrant = !isBaseline && (entry.directly_grantable || Boolean(directRow));
                        return (
                          <div key={entry.key} className="rounded-xl bg-white p-3.5 shadow-[0_1px_4px_rgba(15,23,42,.06)] ring-1 ring-slate-100 transition hover:ring-orange-200">
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="text-sm font-medium">{entry.description || entry.key}</div>
                                <div className="font-mono text-[11px] text-[var(--dt-text-secondary)]">{entry.key}</div>
                              </div>
                              <label className="flex shrink-0 cursor-pointer items-center gap-1.5 rounded-full bg-slate-100 px-2 py-1 text-xs">
                                <input
                                  type="checkbox"
                                  checked={effective}
                                  disabled={isInherited || busy || !canOfferNewGrant}
                                  title={!canOfferNewGrant && reason ? NOT_GRANTABLE_TITLE[reason] : undefined}
                                  onChange={() => {
                                    setRowError(null);
                                    if (directRow) {
                                      setPendingRevokeKey(entry.key);
                                      setPendingGrantKey(null);
                                    } else if (canOfferNewGrant) {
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
                              {isLegacy && (
                                <span
                                  className="rounded bg-slate-200 px-1.5 py-0.5 text-slate-700"
                                  title="Retired from new direct grants (v2.10.0) - existing holders keep this grant and can still be revoked; grant the specific replacement permission(s) instead for anyone new."
                                >
                                  Legacy · not newly grantable
                                </span>
                              )}
                              {isLegacy && !directRow && (
                                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-500">
                                  Not historically held
                                </span>
                              )}
                              {isBaseline && (
                                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600" title={NOT_GRANTABLE_TITLE.baseline}>
                                  Baseline · held by every active user
                                </span>
                              )}
                              {reason === "portal_administrator_only" && !directRow && (
                                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600" title={NOT_GRANTABLE_TITLE.portal_administrator_only}>
                                  Portal Administrator role only
                                </span>
                              )}
                            </div>

                            {isLegacy && replacements.length > 0 && (
                              <div className="mt-1.5 text-[11px] text-[var(--dt-text-secondary)]">
                                Replacement permission{replacements.length > 1 ? "s" : ""}:{" "}
                                {replacements.map((k) => (
                                  <code key={k} className="mr-1 rounded bg-slate-100 px-1 py-0.5">
                                    {k}
                                  </code>
                                ))}
                              </div>
                            )}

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

                            {showGrantForm && !isInherited && canOfferNewGrant && (
                              <div
                                className="mt-2 rounded border border-dashed p-2"
                                style={{ borderColor: "var(--dt-border-base, #ead9c9)" }}
                              >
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
                                  style={{ borderColor: "#eadfd8" }}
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
                                    style={{ borderColor: "#eadfd8" }}
                                  >
                                    Cancel
                                  </button>
                                </div>
                              </div>
                            )}

                            {showRevokeConfirm && directRow && (
                              <div
                                className="mt-2 rounded border border-dashed p-2 text-[11px]"
                                style={{ borderColor: "var(--dt-border-base, #ead9c9)" }}
                              >
                                <p className="text-[var(--dt-text-secondary)]">
                                  Remove this direct grant? {access.display_name} keeps any role-inherited access.
                                </p>
                                {(() => {
                                  // v2.10.0 Part 2 item 6: awareness, not a
                                  // backend block (endpoints keep accepting
                                  // the legacy key indefinitely by design).
                                  const coveringLegacy = heldLegacyKeys.find((lk) =>
                                    LEGACY_COVERAGE[lk]?.includes(entry.key),
                                  );
                                  if (!coveringLegacy) return null;
                                  return (
                                    <p
                                      className="mt-1 rounded bg-amber-50 px-2 py-1 text-amber-800"
                                      style={{ border: "1px solid #f0c36a" }}
                                    >
                                      {access.display_name} also holds the legacy <code>{coveringLegacy}</code>{" "}
                                      grant directly, which already covers this capability - removing this
                                      narrower grant alone will have no effective result until the legacy grant
                                      is also reviewed.
                                    </p>
                                  );
                                })()}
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
                                    style={{ borderColor: "#eadfd8" }}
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
                  </section>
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
          {!access && !accessLoading && !accessError && (
            <div
              className="grid min-h-64 place-items-center rounded-xl border border-dashed bg-slate-50/50 p-8 text-center"
              style={{ borderColor: "var(--dt-border-base, #ead9c9)" }}
            >
              <div><div className="mx-auto mb-3 grid h-11 w-11 place-items-center rounded-full bg-orange-100 text-lg text-orange-700" aria-hidden="true">✓</div><p className="text-sm font-semibold">Select a user to review access</p><p className="mt-1 max-w-sm text-xs text-[var(--dt-text-secondary)]">See assigned roles, inherited permissions, direct grants, and the final effective capability set in one workspace.</p></div>
            </div>
          )}
          </main>
          </div>
        </div>
      )}
    </div>
  );
}
