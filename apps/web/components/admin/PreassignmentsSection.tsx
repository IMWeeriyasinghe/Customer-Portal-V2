"use client";

import { useCallback, useState } from "react";

import { api, type AdminClient, type AuthHeaders, type Preassignment } from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { Combobox } from "../ui/Combobox";
import { Pagination } from "../ui/Pagination";
import {
  Field,
  neutralOutlineBtnCls,
  PREASSIGNMENT_ROLES,
  primaryBtnCls,
  selectCls,
  SortableTh,
} from "./adminShared";

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

const PRE_STATUSES = ["PENDING", "APPROVED", "REJECTED", "CONVERTED"];

export function PreassignmentsSection({
  hidden,
  headers,
  clients,
  setPreassignments,
  runAction,
  preassignmentKeys,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  clients: AdminClient[];
  /** AdminView's shared list feeds the Team tab's pending badge. */
  setPreassignments: React.Dispatch<React.SetStateAction<Preassignment[]>>;
  runAction: RunAction;
  preassignmentKeys: readonly string[];
}) {
  const [preEmail, setPreEmail] = useState("");
  const [preRole, setPreRole] = useState(PREASSIGNMENT_ROLES[0]);
  const [preClientId, setPreClientId] = useState("");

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

  const anyFilter = Boolean(table.q) || Object.values(table.filters).some(Boolean);

  return (
    <section id="admin-preassignments" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-team">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Portal preassignments
      </h2>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Approved access intent for a person who hasn&apos;t signed in yet — activated automatically on their first
        Entra login.
      </p>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!preEmail) return;
          runAction(
            () =>
              api.createPreassignment(headers, {
                email: preEmail,
                intended_role: preRole,
                client_id_hint: preClientId || null,
              }),
            preassignmentKeys,
            {
              apply: (row) => {
                const pre = row as Preassignment;
                setPreassignments((prev) => [pre, ...prev.filter((p) => p.id !== pre.id)]);
                table.reload();
                setPreEmail("");
              },
              bumpOverview: true,
            },
          );
        }}
        className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
        style={{ borderColor: "var(--dt-border-base)" }}
      >
        <Field label="Email">
          <input
            type="email"
            value={preEmail}
            onChange={(e) => setPreEmail(e.target.value)}
            className="w-full dt-control sm:w-72"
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

      <div className="mt-4 flex flex-wrap items-end gap-3">
        <input
          type="search"
          value={table.q}
          onChange={(e) => table.setQ(e.target.value)}
          placeholder="Search by email…"
          aria-label="Search preassignments"
          className="w-64 dt-control"
        />
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Status
          <select
            value={table.filters.status ?? ""}
            onChange={(e) => table.setFilter("status", e.target.value)}
            className={`${selectCls} mt-0.5 block`}
          >
            <option value="">Any</option>
            {PRE_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Role
          <select
            value={table.filters.intended_role ?? ""}
            onChange={(e) => table.setFilter("intended_role", e.target.value)}
            className={`${selectCls} mt-0.5 block`}
          >
            <option value="">Any</option>
            {PREASSIGNMENT_ROLES.map((r) => (
              <option key={r} value={r}>
                {r}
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
        {table.totalCount ?? "…"} preassignment{table.totalCount === 1 ? "" : "s"}
        {table.loading ? " · loading…" : ""}
      </p>

      <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              <SortableTh col="email" label="Email" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="intended_role" label="Intended role" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="status" label="Status" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <th className="px-4 py-2 whitespace-nowrap" />
            </tr>
          </thead>
          <tbody>
            {table.rows.length === 0 && !table.loading ? (
              <tr>
                <td colSpan={4} className="px-4 py-4 text-center text-slate-500">
                  No preassignments match.
                </td>
              </tr>
            ) : (
              table.rows.map((p) => (
                <tr key={p.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                  <td className="px-4 py-2">{p.email}</td>
                  <td className="px-4 py-2">{p.intended_role}</td>
                  <td className="px-4 py-2">{p.status}</td>
                  <td className="px-4 py-2">
                    {p.status === "PENDING" ? (
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            runAction(() => api.patchPreassignment(headers, p.id, "APPROVED"), preassignmentKeys, {
                              apply: (row) => {
                                const pre = row as Preassignment;
                                table.mutateRow((x) => x.id === pre.id, () => pre);
                                setPreassignments((prev) => prev.map((x) => (x.id === pre.id ? pre : x)));
                              },
                              bumpOverview: true,
                            })
                          }
                          className="text-emerald-700 underline"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (!window.confirm(`Reject the preassignment for ${p.email}?`)) return;
                            runAction(
                              () => api.patchPreassignment(headers, p.id, "REJECTED"),
                              preassignmentKeys,
                              {
                                apply: (row) => {
                                  const pre = row as Preassignment;
                                  table.mutateRow((x) => x.id === pre.id, () => pre);
                                  setPreassignments((prev) => prev.map((x) => (x.id === pre.id ? pre : x)));
                                },
                                bumpOverview: true,
                              },
                            );
                          }}
                          className="text-red-700 underline"
                        >
                          Reject
                        </button>
                      </div>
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
