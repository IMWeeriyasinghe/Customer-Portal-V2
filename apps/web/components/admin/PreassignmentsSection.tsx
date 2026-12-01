"use client";

import { HelpLink } from "@/components/help/HelpLink";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  api,
  ApiError,
  type AdminEmployee,
  type AuthHeaders,
  type ClientLookupOption,
  type Preassignment,
} from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { Combobox } from "../ui/Combobox";
import { Pagination } from "../ui/Pagination";
import {
  ASSIGNMENT_TYPE_HELP,
  Field,
  MANAGER_SCOPES,
  neutralOutlineBtnCls,
  PREASSIGNMENT_ROLES,
  primaryBtnCls,
  selectCls,
  SortableTh,
} from "./adminShared";
import { InlineLoader } from "./InlineLoader";

const MANAGER_SCOPE_HELP: Record<string, string> = {
  CLIENT_WIDE: "Can view all active team members assigned to the selected client.",
  TEAM_SCOPED: "Can view only the team members selected below.",
};

function scopeLabel(scope: string): string {
  return scope === "CLIENT_WIDE" ? "Client-wide" : scope === "TEAM_SCOPED" ? "Team-scoped" : scope;
}

/**
 * Searchable, loading-aware multi-select of active employees belonging to
 * one client - backs the Team-scoped manager pre-assignment flow (Required
 * behaviour §3). Loads only when a client is selected; resets its own
 * selection the moment the caller signals the client changed from under it
 * (see the `clientId` effect dependency in the parent form below).
 */
function TeamMemberPicker({
  headers,
  clientId,
  selectedIds,
  onChange,
}: {
  headers: AuthHeaders;
  clientId: string;
  selectedIds: string[];
  onChange: (ids: string[]) => void;
}) {
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<AdminEmployee[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!clientId) {
      setOptions([]);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .listPreassignmentEligibleEmployees(headers, clientId, query || undefined)
      .then((rows) => {
        if (!cancelled) setOptions(rows);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Unable to load team members.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clientId, query, reloadToken]);

  const selectedOptions = useMemo(
    () => options.filter((e) => selectedIds.includes(e.id)),
    [options, selectedIds],
  );
  // Any selected id the current options page doesn't (yet) include still
  // needs to be shown as a selected chip - resolve from a best-effort label.
  const unresolvedSelectedIds = selectedIds.filter((id) => !options.some((e) => e.id === id));

  function toggle(id: string) {
    if (selectedIds.includes(id)) onChange(selectedIds.filter((x) => x !== id));
    else onChange([...selectedIds, id]);
  }

  return (
    <div>
      <div className="flex items-center justify-between">
        <label className="text-xs font-medium" style={{ color: "var(--dt-text-muted)" }}>
          Team members
        </label>
        <span className="text-xs font-semibold" style={{ color: "var(--dt-text-muted)" }}>
          {selectedIds.length} selected
        </span>
      </div>
      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search active team members…"
        aria-label="Search team members"
        className="mt-1.5 w-full dt-control"
        disabled={!clientId}
      />
      <div
        className="mt-1.5 max-h-48 overflow-y-auto rounded-lg border"
        style={{ borderColor: "var(--dt-border-base)" }}
        role="listbox"
        aria-multiselectable="true"
      >
        {!clientId && <p className="p-3 text-xs" style={{ color: "var(--dt-text-muted)" }}>Select a client first.</p>}
        {clientId && loading && (
          <div className="p-3">
            <InlineLoader label="Loading team members…" size="xs" />
          </div>
        )}
        {clientId && !loading && error && (
          <div className="flex items-center justify-between gap-3 p-3 text-xs text-red-700">
            <span>{error}</span>
            <button type="button" className="font-semibold underline" onClick={() => setReloadToken((t) => t + 1)}>
              Retry
            </button>
          </div>
        )}
        {clientId && !loading && !error && options.length === 0 && (
          <p className="p-3 text-xs" style={{ color: "var(--dt-text-muted)" }}>No active team members found for this client.</p>
        )}
        {clientId && !loading && !error && options.length > 0 && (
          <ul>
            {options.map((employee) => (
              <li key={employee.id}>
                <label className="flex cursor-pointer items-center gap-2 px-3 py-2 text-sm hover:bg-slate-50">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(employee.id)}
                    onChange={() => toggle(employee.id)}
                  />
                  <span className="min-w-0 truncate">{employee.display_name}</span>
                </label>
              </li>
            ))}
          </ul>
        )}
      </div>
      {(selectedOptions.length > 0 || unresolvedSelectedIds.length > 0) && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {selectedOptions.map((employee) => (
            <span
              key={employee.id}
              className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs"
              style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}
            >
              {employee.display_name}
              <button
                type="button"
                aria-label={`Remove ${employee.display_name}`}
                onClick={() => toggle(employee.id)}
                className="font-semibold"
              >
                ×
              </button>
            </span>
          ))}
          {unresolvedSelectedIds.map((id) => (
            <span
              key={id}
              className="inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs"
              style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}
            >
              Selected team member
              <button type="button" aria-label="Remove selection" onClick={() => toggle(id)} className="font-semibold">
                ×
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

// CLIENT_USER/CLIENT_MANAGER are meaningless without a real client - an
// unresolved hint would otherwise grant no access at all on first login
// (see provisioning._activate_preassignment). DIJI_CS stays optional.
const CLIENT_MANDATORY_ROLES = new Set(["CLIENT_USER", "CLIENT_MANAGER"]);

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

const PRE_STATUSES = ["PENDING", "APPROVED", "REJECTED", "CONVERTED"];

function displayLabel(value: string): string {
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function statusStyle(status: string): React.CSSProperties {
  if (status === "APPROVED") return { background: "#e8f7ed", color: "#176b35" };
  if (status === "PENDING") return { background: "#fff4d6", color: "#805600" };
  if (status === "REJECTED") return { background: "#fdebed", color: "#a71d2a" };
  return { background: "#f2f3f5", color: "#5f6673" };
}

function spinner(label: string) {
  return (
    <span role="status" aria-live="polite" className="inline-flex items-center gap-2 text-xs font-medium">
      <svg aria-hidden="true" viewBox="0 0 24 24" className="h-4 w-4 animate-spin motion-reduce:animate-none">
        <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="3" opacity="0.2" />
        <path d="M12 3a9 9 0 0 1 9 9" fill="none" stroke="#f05a28" strokeWidth="3" strokeLinecap="round" />
      </svg>
      {label}
    </span>
  );
}

export function PreassignmentsSection({
  hidden,
  headers,
  canManage,
  clientOptions,
  clientsLoading,
  clientsError,
  onRetryClients,
  setPreassignments,
  runAction,
  preassignmentKeys,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  /** preassignments.manage (or legacy access.manage/team_assignments.manage)
   *  - view-only holders (preassignments.view alone) see the register but
   *  not the Create form or Approve/Reject controls (v2.5.0). */
  canManage: boolean;
  clientOptions: ClientLookupOption[];
  clientsLoading: boolean;
  clientsError: string | null;
  onRetryClients: () => void;
  /** AdminView's shared list feeds the Team tab's pending badge. */
  setPreassignments: React.Dispatch<React.SetStateAction<Preassignment[]>>;
  runAction: RunAction;
  preassignmentKeys: readonly string[];
}) {
  const [preEmail, setPreEmail] = useState("");
  const [preRole, setPreRole] = useState(PREASSIGNMENT_ROLES[0]);
  const [preClientId, setPreClientId] = useState("");
  // Deliberately uninitialized (no default) - an admin must explicitly
  // choose Client-wide or Team-scoped for a Client Manager pre-assignment
  // (Required behaviour §1: "Do not silently default a newly created
  // Client Manager pre-assignment to Client-wide").
  const [preManagerScope, setPreManagerScope] = useState<string>("");
  const [preTeamIds, setPreTeamIds] = useState<string[]>([]);
  const [teamResetWarning, setTeamResetWarning] = useState(false);
  const [creating, setCreating] = useState(false);
  const [busyRowId, setBusyRowId] = useState<string | null>(null);
  const [editingRowId, setEditingRowId] = useState<string | null>(null);
  const [editScope, setEditScope] = useState<string>("");
  const [editTeamIds, setEditTeamIds] = useState<string[]>([]);
  const [editSaving, setEditSaving] = useState(false);
  const clientMandatory = CLIENT_MANDATORY_ROLES.has(preRole);
  const isManagerRole = preRole === "CLIENT_MANAGER";
  const isTeamScoped = isManagerRole && preManagerScope === "TEAM_SCOPED";
  const clientBlocksSubmit = clientMandatory && (clientsLoading || Boolean(clientsError) || !preClientId);
  const scopeBlocksSubmit = isManagerRole && !preManagerScope;
  const teamBlocksSubmit = isTeamScoped && preTeamIds.length === 0;

  const fetcher = useCallback(
    (q: ServerTableQuery) =>
      api.listPreassignmentsPaged(headers, {
        q: q.q || undefined,
        page: q.page,
        pageSize: q.pageSize,
        sort: q.sort,
        dir: q.dir,
        status: q.filters.status || undefined,
        intendedRole: q.filters.intended_role || undefined,
      }),
    [headers],
  );

  const table = useServerTable<Preassignment>({
    urlKey: "pre",
    fetcher,
    enabled: !hidden,
    defaultSort: { col: "created_at", dir: "desc" },
    filterKeys: ["status", "intended_role"],
  });

  // Required behaviour §3: "Reset and warn the administrator if the
  // selected client changes and existing employee selections no longer
  // belong to that client." A selection is only ever built against the
  // currently-selected client (TeamMemberPicker's own options are
  // client-scoped), so any client change invalidates it outright.
  const previousClientRef = useRef(preClientId);
  useEffect(() => {
    if (previousClientRef.current !== preClientId) {
      if (preTeamIds.length > 0) setTeamResetWarning(true);
      setPreTeamIds([]);
      previousClientRef.current = preClientId;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preClientId]);

  const anyFilter = Boolean(table.q) || Object.values(table.filters).some(Boolean);
  const selectedClient = useMemo(
    () => clientOptions.find((client) => client.id === preClientId) ?? null,
    [clientOptions, preClientId],
  );
  const pendingOnPage = table.rows.filter((row) => row.status === "PENDING").length;
  const approvedOnPage = table.rows.filter((row) => row.status === "APPROVED").length;

  function startEditTeam(preassignment: Preassignment) {
    setEditingRowId(preassignment.id);
    setEditScope(preassignment.manager_scope || "TEAM_SCOPED");
    setEditTeamIds(preassignment.team_members.map((m) => m.employee_id));
  }

  async function saveEditTeam(preassignment: Preassignment) {
    if (editScope === "TEAM_SCOPED" && editTeamIds.length === 0) return;
    setEditSaving(true);
    try {
      await runAction(
        () => api.patchPreassignmentTeam(headers, preassignment.id, { manager_scope: editScope, employee_ids: editScope === "TEAM_SCOPED" ? editTeamIds : [] }),
        preassignmentKeys,
        {
          apply: (row) => {
            const updated = row as Preassignment;
            table.mutateRow((item) => item.id === updated.id, () => updated);
            setPreassignments((previous) => previous.map((item) => (item.id === updated.id ? updated : item)));
            setEditingRowId(null);
          },
        },
      );
    } finally {
      setEditSaving(false);
    }
  }

  async function updateStatus(preassignment: Preassignment, status: "APPROVED" | "REJECTED") {
    if (busyRowId) return;
    if (status === "REJECTED" && !window.confirm(`Reject the preassignment for ${preassignment.email}?`)) return;
    setBusyRowId(preassignment.id);
    try {
      await runAction(() => api.patchPreassignment(headers, preassignment.id, status), preassignmentKeys, {
        apply: (row) => {
          const updated = row as Preassignment;
          table.mutateRow((item) => item.id === updated.id, () => updated);
          setPreassignments((previous) => previous.map((item) => (item.id === updated.id ? updated : item)));
        },
        bumpOverview: true,
      });
    } finally {
      setBusyRowId(null);
    }
  }

  return (
    <section id="admin-preassignments" className="scroll-mt-36" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-team">
      <div className="mt-8 border-t pt-7" style={{ borderColor: "var(--dt-border-base)" }}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--dt-brand-red, #c92a2a)" }}>Before first sign-in</p>
            <h2 className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>Portal preassignments</h2>
            <p className="mt-1 max-w-3xl text-sm" style={{ color: "var(--dt-text-muted)" }}>
              Record approved access for someone who has not signed in yet. Approved access activates automatically on their first Entra login.
            </p>
            <HelpLink article="preassignments" about="Preassignments" />
          </div>
          <span className="rounded-full border px-3 py-1.5 text-xs font-semibold" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}>
            {table.totalCount ?? "—"} preassignment{table.totalCount === 1 ? "" : "s"}
          </span>
        </div>

        <div className="mt-5 grid gap-3 sm:grid-cols-2">
          <div className="relative overflow-hidden rounded-xl border p-4 shadow-sm" style={{ borderColor: "var(--dt-border-base)", background: "white" }}>
            <span className="absolute inset-y-0 left-0 w-1 bg-amber-400" aria-hidden="true" />
            <p className="text-2xl font-semibold tabular-nums">{pendingOnPage}</p>
            <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>Pending review on this page</p>
          </div>
          <div className="relative overflow-hidden rounded-xl border p-4 shadow-sm" style={{ borderColor: "var(--dt-border-base)", background: "white" }}>
            <span className="absolute inset-y-0 left-0 w-1 bg-emerald-500" aria-hidden="true" />
            <p className="text-2xl font-semibold tabular-nums">{approvedOnPage}</p>
            <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>Approved on this page</p>
          </div>
        </div>

        <div className={`mt-5 grid min-w-0 items-start gap-5 ${canManage ? "xl:grid-cols-[minmax(320px,0.72fr)_minmax(0,1.5fr)]" : ""}`}>
          {canManage && <aside className="overflow-hidden rounded-xl border shadow-sm xl:sticky xl:top-[calc(var(--dt-header-height)+5.5rem)]" style={{ borderColor: "var(--dt-border-base)", background: "white" }}>
            <div className="border-b px-4 py-3" style={{ borderColor: "var(--dt-border-base)", background: "linear-gradient(110deg, var(--dt-surface-50), color-mix(in srgb, #f5b800 10%, white))" }}>
              <h3 className="text-base font-semibold">Create preassignment</h3>
              <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>Define the intended role and optional client before first login.</p>
            </div>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!preEmail || creating || clientBlocksSubmit || scopeBlocksSubmit || teamBlocksSubmit) return;
                setCreating(true);
                try {
                  await runAction(
                    () =>
                      api.createPreassignment(headers, {
                        email: preEmail,
                        intended_role: preRole,
                        client_id_hint: preClientId || null,
                        manager_scope: isManagerRole ? preManagerScope : null,
                        employee_ids: isTeamScoped ? preTeamIds : [],
                      }),
                    preassignmentKeys,
                    {
                      apply: (row) => {
                        const pre = row as Preassignment;
                        setPreassignments((prev) => [pre, ...prev.filter((item) => item.id !== pre.id)]);
                        table.reload();
                        setPreEmail("");
                        setPreClientId("");
                        setPreManagerScope("");
                        setPreTeamIds([]);
                      },
                      bumpOverview: true,
                    },
                  );
                } finally {
                  setCreating(false);
                }
              }}
              className="space-y-4 p-4"
              aria-busy={creating}
            >
              <Field label="Email address"><input type="email" value={preEmail} onChange={(e) => setPreEmail(e.target.value)} className="w-full dt-control" placeholder="new.hire@example.com" /></Field>
              <Field label="Intended role">
                <select
                  aria-label="Intended role"
                  value={preRole}
                  onChange={(e) => {
                    setPreRole(e.target.value);
                    if (!CLIENT_MANDATORY_ROLES.has(e.target.value)) setPreClientId("");
                    if (e.target.value !== "CLIENT_MANAGER") {
                      setPreManagerScope("");
                      setPreTeamIds([]);
                    }
                  }}
                  className={`w-full ${selectCls}`}
                >
                  {PREASSIGNMENT_ROLES.map((role) => <option key={role} value={role}>{displayLabel(role)}</option>)}
                </select>
                {ASSIGNMENT_TYPE_HELP[preRole] && (
                  <p className="mt-1 max-w-sm text-xs" style={{ color: "var(--dt-text-muted)" }}>
                    {ASSIGNMENT_TYPE_HELP[preRole]}
                  </p>
                )}
              </Field>
              <Field label={clientMandatory ? "Client" : "Client (optional)"}>
                <div className="relative" aria-busy={clientsLoading}>
                  <Combobox
                    label={clientMandatory ? "Preassignment: client" : "Preassignment: client (optional)"}
                    value={preClientId}
                    onChange={setPreClientId}
                    options={
                      clientMandatory
                        ? clientOptions.map((client) => ({ value: client.id, label: client.name }))
                        : [{ value: "", label: "No client" }, ...clientOptions.map((client) => ({ value: client.id, label: client.name }))]
                    }
                    placeholder={clientsLoading ? "Loading clients…" : clientsError ? "Unable to load clients" : "No client"}
                    menuWidth={360}
                    disabled={clientsLoading || Boolean(clientsError)}
                  />
                  {clientsLoading && (
                    <div className="pointer-events-none absolute inset-y-0 right-9 flex items-center">
                      <InlineLoader label="Loading clients…" size="xs" visuallyHiddenLabel />
                    </div>
                  )}
                </div>
                {!clientsLoading && !clientsError && clientOptions.length === 0 && (
                  <p className="mt-1.5 text-xs" role="status" style={{ color: "var(--dt-text-muted)" }}>
                    No active clients available.
                  </p>
                )}
                {clientsError && (
                  <div className="mt-1.5 flex items-center gap-3 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-800">
                    <span>Unable to load clients.</span>
                    <button type="button" onClick={onRetryClients} className="font-semibold underline">
                      Retry
                    </button>
                  </div>
                )}
              </Field>
              {selectedClient && <div className="rounded-lg border p-3 text-xs" style={{ borderColor: "#f5b800", background: "#fffaf0" }}><p className="font-semibold">Client scope</p><p className="mt-0.5" style={{ color: "var(--dt-text-muted)" }}>{selectedClient.name}</p></div>}

              {isManagerRole && (
                <Field label="Manager access scope">
                  <select
                    aria-label="Manager access scope"
                    value={preManagerScope}
                    onChange={(e) => {
                      setPreManagerScope(e.target.value);
                      if (e.target.value !== "TEAM_SCOPED") setPreTeamIds([]);
                    }}
                    className={`w-full ${selectCls}`}
                  >
                    <option value="">Choose a scope…</option>
                    {MANAGER_SCOPES.map((scope) => (
                      <option key={scope} value={scope}>{scopeLabel(scope)}</option>
                    ))}
                  </select>
                  {preManagerScope ? (
                    <p className="mt-1.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                      <span className="font-semibold">{scopeLabel(preManagerScope)}:</span> {MANAGER_SCOPE_HELP[preManagerScope]}
                    </p>
                  ) : (
                    <p className="mt-1.5 text-xs text-amber-700">An explicit scope choice is required for a Client Manager.</p>
                  )}
                </Field>
              )}

              {isTeamScoped && (
                <Field label="">
                  {teamResetWarning && (
                    <p className="mb-1.5 rounded-md border border-amber-300 bg-amber-50 p-2 text-xs text-amber-800" role="status">
                      The client changed - previous team member selections were cleared because they no longer apply.
                    </p>
                  )}
                  <TeamMemberPicker headers={headers} clientId={preClientId} selectedIds={preTeamIds} onChange={setPreTeamIds} />
                  {teamBlocksSubmit && (
                    <p className="mt-1.5 text-xs text-amber-700">Select at least one active team member.</p>
                  )}
                </Field>
              )}

              <div className="rounded-lg bg-slate-50 p-3 text-xs leading-relaxed" style={{ color: "var(--dt-text-muted)" }}>
                This does not send an invitation. It records the access that will be applied after the person authenticates.
              </div>
              <button
                type="submit"
                disabled={!preEmail || creating || clientBlocksSubmit || scopeBlocksSubmit || teamBlocksSubmit}
                className={`${primaryBtnCls} w-full justify-center`}
              >
                {creating ? spinner("Creating…") : "Create"}
              </button>
            </form>
          </aside>}

          <div className="min-w-0 overflow-hidden rounded-xl border shadow-sm" style={{ borderColor: "var(--dt-border-base)", background: "white" }}>
            <div className="border-b p-4" style={{ borderColor: "var(--dt-border-base)" }}>
              <h3 className="text-base font-semibold">Preassignment register</h3>
              <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>Review pending access, approve or reject individual records, and inspect previous outcomes.</p>
              <div className="mt-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_150px_180px_auto] sm:items-end">
                <Field label="Search"><input type="search" value={table.q} onChange={(e) => table.setQ(e.target.value)} placeholder="Search by email…" aria-label="Search preassignments" className="w-full dt-control" /></Field>
                <Field label="Status"><select value={table.filters.status ?? ""} onChange={(e) => table.setFilter("status", e.target.value)} className={`w-full ${selectCls}`}><option value="">Any status</option>{PRE_STATUSES.map((status) => <option key={status} value={status}>{displayLabel(status)}</option>)}</select></Field>
                <Field label="Role"><select value={table.filters.intended_role ?? ""} onChange={(e) => table.setFilter("intended_role", e.target.value)} className={`w-full ${selectCls}`}><option value="">Any role</option>{PREASSIGNMENT_ROLES.map((role) => <option key={role} value={role}>{displayLabel(role)}</option>)}</select></Field>
                {anyFilter && <button type="button" onClick={table.clearFilters} className={neutralOutlineBtnCls}>Clear filters</button>}
              </div>
              <div className="mt-3 flex min-h-5 items-center justify-between text-xs" style={{ color: "var(--dt-text-muted)" }}><span>{table.totalCount ?? "…"} result{table.totalCount === 1 ? "" : "s"}</span>{table.loading && spinner("Refreshing…")}</div>
            </div>

            <div className="hidden overflow-x-auto md:block">
              <table className="w-full text-left text-sm">
                <thead style={{ background: "var(--dt-surface-50)" }}><tr><SortableTh col="email" label="Email" sort={table.sort} dir={table.dir} onSort={table.toggleSort} /><SortableTh col="intended_role" label="Intended role" sort={table.sort} dir={table.dir} onSort={table.toggleSort} /><SortableTh col="status" label="Status" sort={table.sort} dir={table.dir} onSort={table.toggleSort} /><th className="px-4 py-3"><span className="sr-only">Actions</span></th></tr></thead>
                <tbody>
                  {table.rows.length === 0 && !table.loading ? <tr><td colSpan={4} className="px-4 py-10 text-center text-slate-500">No preassignments match these filters.</td></tr> : table.rows.map((preassignment) => (
                    <Fragment key={preassignment.id}>
                    <tr className={`border-t transition-colors ${busyRowId === preassignment.id ? "bg-orange-50/70" : "hover:bg-slate-50/70"}`} style={{ borderColor: "var(--dt-border-base)" }} aria-busy={busyRowId === preassignment.id}>
                      <td className="px-4 py-3 font-medium break-all">
                        {preassignment.email}
                        {preassignment.client_name && <span className="block text-xs font-normal" style={{ color: "var(--dt-text-muted)" }}>{preassignment.client_name}</span>}
                      </td>
                      <td className="px-4 py-3">
                        {displayLabel(preassignment.intended_role)}
                        {preassignment.intended_role === "CLIENT_MANAGER" && (
                          <span className="block text-xs font-normal" style={{ color: "var(--dt-text-muted)" }}>
                            {preassignment.manager_scope ? scopeLabel(preassignment.manager_scope) : "Scope pending"}
                            {preassignment.manager_scope === "TEAM_SCOPED" && ` · Assigned team members: ${preassignment.team_members.length}`}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className="rounded-full px-2.5 py-1 text-xs font-semibold" style={statusStyle(preassignment.status)}>{displayLabel(preassignment.status)}</span>
                        {preassignment.status !== "CONVERTED" && preassignment.status !== "REJECTED" && (
                          <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>Pending first sign-in</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {busyRowId === preassignment.id ? (
                          spinner("Updating…")
                        ) : (
                          <div className="flex flex-wrap justify-end gap-2">
                            {canManage && preassignment.status === "PENDING" && (
                              <>
                                <button type="button" disabled={busyRowId !== null} onClick={() => updateStatus(preassignment, "APPROVED")} className="rounded-md border border-emerald-300 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-50">Approve</button>
                                <button type="button" disabled={busyRowId !== null} onClick={() => updateStatus(preassignment, "REJECTED")} className="rounded-md border border-red-300 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50">Reject</button>
                              </>
                            )}
                            {canManage && preassignment.intended_role === "CLIENT_MANAGER" && (preassignment.status === "PENDING" || preassignment.status === "APPROVED") && (
                              <button type="button" onClick={() => startEditTeam(preassignment)} className="rounded-md border px-3 py-1.5 text-xs font-semibold" style={{ borderColor: "var(--dt-border-base)" }}>
                                Edit team
                              </button>
                            )}
                            {!canManage && preassignment.status !== "PENDING" && <span className="text-xs text-slate-400">No action</span>}
                          </div>
                        )}
                      </td>
                    </tr>
                    {editingRowId === preassignment.id && (
                      <tr style={{ borderColor: "var(--dt-border-base)" }}>
                        <td colSpan={4} className="border-t bg-slate-50/70 px-4 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
                          <div className="max-w-md">
                            <Field label="Manager access scope">
                              <select
                                aria-label="Edit manager access scope"
                                value={editScope}
                                onChange={(e) => setEditScope(e.target.value)}
                                className={`w-full ${selectCls}`}
                              >
                                {MANAGER_SCOPES.map((scope) => (
                                  <option key={scope} value={scope}>{scopeLabel(scope)}</option>
                                ))}
                              </select>
                            </Field>
                            {editScope === "TEAM_SCOPED" && preassignment.client_id_hint && (
                              <div className="mt-3">
                                <TeamMemberPicker headers={headers} clientId={preassignment.client_id_hint} selectedIds={editTeamIds} onChange={setEditTeamIds} />
                              </div>
                            )}
                            <div className="mt-3 flex gap-2">
                              <button
                                type="button"
                                disabled={editSaving || (editScope === "TEAM_SCOPED" && editTeamIds.length === 0)}
                                onClick={() => saveEditTeam(preassignment)}
                                className={`${primaryBtnCls} px-4 py-1.5 text-xs`}
                              >
                                {editSaving ? spinner("Saving…") : "Save"}
                              </button>
                              <button type="button" disabled={editSaving} onClick={() => setEditingRowId(null)} className={neutralOutlineBtnCls}>
                                Cancel
                              </button>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>))}
                </tbody>
              </table>
            </div>

            <div className="divide-y md:hidden">
              {table.rows.length === 0 && !table.loading ? <p className="px-4 py-10 text-center text-sm text-slate-500">No preassignments match these filters.</p> : table.rows.map((preassignment) => (
                <article key={preassignment.id} className={`p-4 ${busyRowId === preassignment.id ? "bg-orange-50/70" : ""}`} aria-busy={busyRowId === preassignment.id}>
                  <div className="flex items-start justify-between gap-3"><div className="min-w-0"><h4 className="break-all font-semibold">{preassignment.email}</h4><p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>{displayLabel(preassignment.intended_role)}</p></div><span className="shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold" style={statusStyle(preassignment.status)}>{displayLabel(preassignment.status)}</span></div>
                  {canManage && preassignment.status === "PENDING" && <div className="mt-4 flex justify-end gap-2">{busyRowId === preassignment.id ? spinner("Updating…") : <><button type="button" onClick={() => updateStatus(preassignment, "APPROVED")} className="rounded-md border border-emerald-300 px-3 py-1.5 text-xs font-semibold text-emerald-700">Approve</button><button type="button" onClick={() => updateStatus(preassignment, "REJECTED")} className="rounded-md border border-red-300 px-3 py-1.5 text-xs font-semibold text-red-700">Reject</button></>}</div>}
                </article>
              ))}
            </div>
            <div className="border-t px-4 py-3" style={{ borderColor: "var(--dt-border-base)" }}><Pagination page={table.page} totalPages={table.totalPages} onChange={table.setPage} /></div>
          </div>
        </div>
      </div>
    </section>
  );
}
