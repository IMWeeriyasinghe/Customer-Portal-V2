"use client";

import { HelpLink } from "@/components/help/HelpLink";
import { useCallback, useState } from "react";

import {
  api,
  type AuthHeaders,
  type ClientLookupOption,
  type Relationship,
  type UserLookupOption,
} from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { SourceBadge } from "../ui/Badge";
import { Combobox } from "../ui/Combobox";
import { Pagination } from "../ui/Pagination";
import {
  ASSIGNMENT_TYPE_HELP,
  ASSIGNMENT_TYPES,
  Field,
  MANAGER_SCOPES,
  neutralOutlineBtnCls,
  primaryBtnCls,
  selectCls,
  SortableTh,
} from "./adminShared";
import { InlineLoader } from "./InlineLoader";

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

const REL_STATUSES = ["ACTIVE", "REVOKED"];
const REL_SOURCES = ["PORTAL", "BAMBOO_HR", "SYSTEM", "LEGACY_MIGRATION"];

export function RelationshipsSection({
  hidden,
  headers,
  canManage,
  userOptions,
  usersLoading,
  usersError,
  onRetryUsers,
  clientOptions,
  clientsLoading,
  clientsError,
  onRetryClients,
  setRelationships,
  runAction,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  /** access_relationships.manage (or legacy access.manage) - view-only
   *  holders (access_relationships.view alone) see the list but not the
   *  Grant form or Revoke buttons (v2.5.0). */
  canManage: boolean;
  userOptions: UserLookupOption[];
  usersLoading: boolean;
  usersError: string | null;
  onRetryUsers: () => void;
  clientOptions: ClientLookupOption[];
  clientsLoading: boolean;
  clientsError: string | null;
  onRetryClients: () => void;
  /** The shared list AdminView keeps for Team Assignments - this section
   *  only writes to it (its own table is server-driven). */
  setRelationships: React.Dispatch<React.SetStateAction<Relationship[]>>;
  runAction: RunAction;
}) {
  const [grantUserId, setGrantUserId] = useState("");
  const [grantClientId, setGrantClientId] = useState("");
  const [grantType, setGrantType] = useState(ASSIGNMENT_TYPES[0]);
  const [grantManagerScope, setGrantManagerScope] = useState(MANAGER_SCOPES[0]);
  const [granting, setGranting] = useState(false);
  const [busyRowId, setBusyRowId] = useState<string | null>(null);

  const fetcher = useCallback(
    (q: ServerTableQuery) =>
      api.listRelationshipsPaged(headers, {
        q: q.q || undefined,
        page: q.page,
        pageSize: q.pageSize,
        sort: q.sort,
        dir: q.dir,
        status: q.filters.status || undefined,
        assignmentType: q.filters.assignment_type || undefined,
        source: q.filters.source || undefined,
      }),
    [headers],
  );

  const table = useServerTable<Relationship>({
    urlKey: "rel",
    fetcher,
    enabled: !hidden,
    defaultSort: { col: "status", dir: "asc" },
    filterKeys: ["status", "assignment_type", "source"],
  });

  /** Keep the shared list (Team Assignments reads it) and the table in sync. */
  const syncShared = useCallback(
    (row: Relationship, mode: "upsert" | "replace") => {
      setRelationships((prev) =>
        mode === "upsert"
          ? [row, ...prev.filter((r) => r.id !== row.id)]
          : prev.map((r) => (r.id === row.id ? row : r)),
      );
    },
    [setRelationships],
  );

  const anyFilter =
    Boolean(table.q) || Object.values(table.filters).some(Boolean) || table.sort !== "status";

  return (
    <section id="admin-relationships" className="scroll-mt-36 mt-8 border-t pt-7" style={{ borderColor: "var(--dt-border-base)" }} hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-access">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--dt-brand-red, #c92a2a)" }}>Client access scope</p><h2 className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>Relationships</h2><p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>Connect Client Users, Client Managers and Diji CS users to the clients they are authorised to access.</p><HelpLink article="manager-scope" about="Client Manager scope" /></div>
        <span className="rounded-full border px-3 py-1.5 text-xs font-semibold" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}>{table.totalCount ?? "—"} relationship{table.totalCount === 1 ? "" : "s"}</span>
      </div>

      {canManage && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!grantUserId || !grantClientId || granting) return;
            setGranting(true);
            try { await runAction(
              () =>
                api.grantRelationship(headers, {
                  user_id: grantUserId,
                  client_id: grantClientId,
                  assignment_type: grantType,
                  manager_scope: grantType === "CLIENT_MANAGER" ? grantManagerScope : null,
                }),
              undefined,
              {
                apply: (row) => {
                  syncShared(row as Relationship, "upsert");
                  table.reload();
                  setGrantUserId("");
                  setGrantClientId("");
                },
                bumpOverview: true,
              },
            ); } finally { setGranting(false); }
          }}
          className="mt-5 flex flex-wrap items-end gap-3 rounded-xl border p-4 shadow-sm"
          style={{ borderColor: "#f4c7ad", background: "linear-gradient(110deg, white, color-mix(in srgb, #fff7ed 75%, white))" }}
          aria-busy={granting}
        >
          <Field label="User">
            <div className="relative" aria-busy={usersLoading}>
              <Combobox
                label="Grant relationship: user"
                value={grantUserId}
                onChange={setGrantUserId}
                options={userOptions.map((u) => ({
                  value: u.id,
                  label: u.display_name || u.email,
                  sublabel: u.display_name ? u.email : undefined,
                }))}
                placeholder={usersLoading ? "Loading users…" : usersError ? "Unable to load users" : "Search…"}
                menuWidth={320}
                disabled={usersLoading || Boolean(usersError)}
              />
              {usersLoading && (
                <div className="pointer-events-none absolute inset-y-0 right-9 flex items-center">
                  <InlineLoader label="Loading users…" size="xs" visuallyHiddenLabel />
                </div>
              )}
            </div>
            {usersError && (
              <div className="mt-1.5 flex items-center gap-3 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-800">
                <span>Unable to load users.</span>
                <button type="button" onClick={onRetryUsers} className="font-semibold underline">Retry</button>
              </div>
            )}
          </Field>
          <Field label="Client">
            <div className="relative" aria-busy={clientsLoading}>
              <Combobox
                label="Grant relationship: client"
                value={grantClientId}
                onChange={setGrantClientId}
                options={clientOptions.map((c) => ({ value: c.id, label: c.name }))}
                placeholder={clientsLoading ? "Loading clients…" : clientsError ? "Unable to load clients" : "Search…"}
                disabled={clientsLoading || Boolean(clientsError)}
              />
              {clientsLoading && (
                <div className="pointer-events-none absolute inset-y-0 right-9 flex items-center">
                  <InlineLoader label="Loading clients…" size="xs" visuallyHiddenLabel />
                </div>
              )}
            </div>
            {clientsError && (
              <div className="mt-1.5 flex items-center gap-3 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-800">
                <span>Unable to load clients.</span>
                <button type="button" onClick={onRetryClients} className="font-semibold underline">Retry</button>
              </div>
            )}
          </Field>
          <div>
            <div className="flex items-center gap-1">
              <label htmlFor="relationship-type-select" className="dt-control-label">
                Type
              </label>
              {ASSIGNMENT_TYPE_HELP[grantType] && (
                <span
                  title={ASSIGNMENT_TYPE_HELP[grantType]}
                  aria-hidden="true"
                  className="inline-flex h-4 w-4 items-center justify-center rounded-full text-[10px] font-bold leading-none"
                  style={{ background: "#fde7d9", color: "#9a4a1c" }}
                >
                  i
                </span>
              )}
            </div>
            <select
              id="relationship-type-select"
              value={grantType}
              onChange={(e) => setGrantType(e.target.value)}
              className={selectCls}
              aria-describedby="relationship-type-help"
            >
              {ASSIGNMENT_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>
          {grantType === "CLIENT_MANAGER" && (
            <Field label="Manager scope">
              <select
                value={grantManagerScope}
                onChange={(e) => setGrantManagerScope(e.target.value)}
                className={selectCls}
              >
                {MANAGER_SCOPES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <button
            type="submit"
            disabled={!grantUserId || !grantClientId || granting || usersLoading || clientsLoading}
            className={primaryBtnCls}
          >
            {granting ? "Granting…" : "Grant"}
          </button>

          {/* Shared helper region below the whole aligned row (v2.9.0 fix):
              the role explanation no longer lives inside the "Type" field
              itself, so it can no longer push that one field - and every
              field after it - out of vertical alignment with the rest of
              the row. Always present (not a popover) so it is reachable by
              keyboard and screen readers without any extra interaction,
              and tied to the Type select via aria-describedby above. */}
          <div
            id="relationship-type-help"
            role="note"
            className="w-full rounded-lg border px-3 py-2 text-xs"
            style={{ borderColor: "var(--dt-border-base, #ead9c9)", background: "var(--dt-surface-50, #fdf6ef)", color: "var(--dt-text-muted)" }}
          >
            {ASSIGNMENT_TYPE_HELP[grantType] || " "}
          </div>
        </form>
      )}

      <div className="mt-4 flex flex-wrap items-end gap-3">
        <input
          type="search"
          value={table.q}
          onChange={(e) => table.setQ(e.target.value)}
          placeholder="Search by user email or client…"
          aria-label="Search relationships"
          className="w-72 dt-control"
        />
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Status
          <select
            value={table.filters.status ?? ""}
            onChange={(e) => table.setFilter("status", e.target.value)}
            className={`${selectCls} mt-0.5 block`}
          >
            <option value="">Any</option>
            {REL_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Type
          <select
            value={table.filters.assignment_type ?? ""}
            onChange={(e) => table.setFilter("assignment_type", e.target.value)}
            className={`${selectCls} mt-0.5 block`}
          >
            <option value="">Any</option>
            {ASSIGNMENT_TYPES.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Source
          <select
            value={table.filters.source ?? ""}
            onChange={(e) => table.setFilter("source", e.target.value)}
            className={`${selectCls} mt-0.5 block`}
          >
            <option value="">Any</option>
            {REL_SOURCES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        {anyFilter && (
          <button type="button" onClick={table.clearFilters} className={neutralOutlineBtnCls}>
            Clear
          </button>
        )}
      </div>

      <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
        {table.totalCount ?? "…"} relationship{table.totalCount === 1 ? "" : "s"}
        {table.loading ? " · loading…" : ""}
      </p>

      {table.error != null && (
        <div className="mt-2 rounded-md border border-red-200 bg-red-50 p-2 text-sm text-red-800">
          Could not load relationships.{" "}
          <button type="button" className="underline" onClick={table.reload}>
            Retry
          </button>
        </div>
      )}

      <div className="mt-3 overflow-x-auto rounded-xl border shadow-sm" style={{ borderColor: "var(--dt-border-base)" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              <SortableTh col="user_email" label="User" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="client_name" label="Client" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="assignment_type" label="Type" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <th className="px-4 py-2 whitespace-nowrap">Scope</th>
              <th className="px-4 py-2 whitespace-nowrap">Source</th>
              <SortableTh col="status" label="Status" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <th className="px-4 py-2 whitespace-nowrap" />
            </tr>
          </thead>
          <tbody>
            {table.rows.length === 0 && !table.loading ? (
              <tr>
                <td colSpan={7} className="px-4 py-4 text-center text-slate-500">
                  No relationships match.
                </td>
              </tr>
            ) : (
              table.rows.map((r) => (
                <tr key={r.id} className={`border-t transition-colors ${busyRowId === r.id ? "bg-orange-50/70" : "hover:bg-slate-50/70"}`} style={{ borderColor: "var(--dt-border-base)" }} aria-busy={busyRowId === r.id}>
                  <td className="px-4 py-2">{r.user_email}</td>
                  <td className="px-4 py-2">{r.client_name}</td>
                  <td className="px-4 py-2">{r.assignment_type}</td>
                  <td className="px-4 py-2">{r.manager_scope ?? "—"}</td>
                  <td className="px-4 py-2">
                    <SourceBadge source={r.source} />
                  </td>
                  <td className="px-4 py-2">
                    {r.status === "REVOKED" && r.revoked_at
                      ? `REVOKED ${new Date(r.revoked_at).toLocaleDateString()}`
                      : r.status}
                  </td>
                  <td className="px-4 py-2">
                    {busyRowId === r.id ? <span role="status" className="text-xs font-medium text-orange-700">Revoking…</span> : canManage && r.status === "ACTIVE" ? (
                      <button
                        type="button"
                        onClick={() => {
                          if (
                            !window.confirm(
                              `Revoke ${r.user_email}'s ${r.assignment_type} relationship with ${r.client_name}?`,
                            )
                          )
                            return;
                          setBusyRowId(r.id);
                          runAction(() => api.revokeRelationship(headers, r.id), undefined, {
                            apply: (row) => {
                              const rel = row as Relationship;
                              table.mutateRow((x) => x.id === rel.id, () => rel);
                              syncShared(rel, "replace");
                            },
                            bumpOverview: true,
                          }).finally(() => setBusyRowId(null));
                        }}
                        className="rounded-md border border-red-300 px-3 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50"
                      >
                        Revoke
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="mt-3">
        <Pagination page={table.page} totalPages={table.totalPages} onChange={table.setPage} />
      </div>
    </section>
  );
}
