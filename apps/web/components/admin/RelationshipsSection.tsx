"use client";

import { useCallback, useState } from "react";

import {
  api,
  type AdminClient,
  type AdminUser,
  type AuthHeaders,
  type Relationship,
} from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { SourceBadge } from "../ui/Badge";
import { Combobox } from "../ui/Combobox";
import { Pagination } from "../ui/Pagination";
import {
  ASSIGNMENT_TYPES,
  Field,
  MANAGER_SCOPES,
  neutralOutlineBtnCls,
  primaryBtnCls,
  selectCls,
  SortableTh,
  userPickerOptions,
} from "./adminShared";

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
  users,
  clients,
  setRelationships,
  runAction,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  users: AdminUser[];
  clients: AdminClient[];
  /** The shared list AdminView keeps for Team Assignments - this section
   *  only writes to it (its own table is server-driven). */
  setRelationships: React.Dispatch<React.SetStateAction<Relationship[]>>;
  runAction: RunAction;
}) {
  const [grantUserId, setGrantUserId] = useState("");
  const [grantClientId, setGrantClientId] = useState("");
  const [grantType, setGrantType] = useState(ASSIGNMENT_TYPES[0]);
  const [grantManagerScope, setGrantManagerScope] = useState(MANAGER_SCOPES[0]);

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
    <section id="admin-relationships" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-access">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Relationships (Client User / Client Manager / Diji CS)
      </h2>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!grantUserId || !grantClientId) return;
          runAction(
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
            options={[{ value: "", label: "Select…" }, ...userPickerOptions(users)]}
            placeholder="Select…"
            menuWidth={320}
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
        <button type="submit" disabled={!grantUserId || !grantClientId} className={primaryBtnCls}>
          Grant
        </button>
      </form>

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

      <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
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
                <tr key={r.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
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
                    {r.status === "ACTIVE" ? (
                      <button
                        type="button"
                        onClick={() => {
                          if (
                            !window.confirm(
                              `Revoke ${r.user_email}'s ${r.assignment_type} relationship with ${r.client_name}?`,
                            )
                          )
                            return;
                          runAction(() => api.revokeRelationship(headers, r.id), undefined, {
                            apply: (row) => {
                              const rel = row as Relationship;
                              table.mutateRow((x) => x.id === rel.id, () => rel);
                              syncShared(rel, "replace");
                            },
                            bumpOverview: true,
                          });
                        }}
                        className="text-red-700 underline"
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
