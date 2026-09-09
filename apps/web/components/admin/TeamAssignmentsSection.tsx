"use client";

import { useCallback, useMemo, useState } from "react";

import {
  api,
  type AdminEmployee,
  type AdminUser,
  type AuthHeaders,
  type ManagerEmployeeAssignmentRow,
  type Relationship,
} from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { Combobox } from "../ui/Combobox";
import { Pagination } from "../ui/Pagination";
import { Field, neutralOutlineBtnCls, primaryBtnCls, SortableTh } from "./adminShared";

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

export function TeamAssignmentsSection({
  hidden,
  headers,
  users,
  employees,
  relationships,
  runAction,
  teamKeys,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  users: AdminUser[];
  employees: AdminEmployee[];
  relationships: Relationship[];
  runAction: RunAction;
  teamKeys: readonly string[];
}) {
  const [teamAssignmentId, setTeamAssignmentId] = useState("");
  const [teamEmployeeId, setTeamEmployeeId] = useState("");

  const fetcher = useCallback(
    (q: ServerTableQuery) =>
      api.listManagerEmployeeAssignmentsPaged(headers, {
        q: q.q || undefined,
        page: q.page,
        pageSize: q.pageSize,
        sort: q.sort,
        dir: q.dir,
        status: q.filters.status || undefined,
        userClientAssignmentId: q.filters.relationship || undefined,
      }),
    [headers],
  );
  const table = useServerTable<ManagerEmployeeAssignmentRow>({
    urlKey: "team",
    fetcher,
    enabled: !hidden,
    defaultSort: { col: "status", dir: "asc" },
    filterKeys: ["status", "relationship"],
  });

  const teamScopedRelationships = useMemo(
    () =>
      relationships.filter(
        (r) =>
          r.assignment_type === "CLIENT_MANAGER" &&
          r.manager_scope === "TEAM_SCOPED" &&
          r.status === "ACTIVE",
      ),
    [relationships],
  );

  return (
    <section id="admin-team" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-team">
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
          runAction(() => api.addTeamMember(headers, teamAssignmentId, teamEmployeeId), teamKeys, {
            apply: () => {
              table.reload();
              setTeamEmployeeId("");
            },
            bumpOverview: true,
          });
        }}
        className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
        style={{ borderColor: "var(--dt-border-base)" }}
      >
        <Field label="Team-scoped manager relationship">
          <Combobox
            label="Team assignment: team-scoped manager relationship"
            value={teamAssignmentId}
            onChange={setTeamAssignmentId}
            options={[
              { value: "", label: "Select…" },
              ...teamScopedRelationships.map((r) => {
                const managerName = users.find((u) => u.id === r.user_id)?.display_name;
                const hasName = Boolean(managerName && managerName.trim() && managerName !== r.user_email);
                return {
                  value: r.id,
                  label: hasName ? `${managerName} — ${r.client_name}` : `${r.user_email} — ${r.client_name}`,
                  sublabel: hasName ? r.user_email : undefined,
                  searchText: `${managerName ?? ""} ${r.user_email} ${r.client_name}`,
                };
              }),
            ]}
            placeholder="Select…"
            menuWidth={320}
          />
        </Field>
        <Field label="Employee">
          <Combobox
            label="Team assignment: employee"
            value={teamEmployeeId}
            onChange={setTeamEmployeeId}
            options={[
              { value: "", label: "Select…" },
              ...employees.map((emp) => ({
                value: emp.id,
                label: emp.display_name,
                sublabel: emp.client_name ?? "No client",
                searchText: `${emp.display_name} ${emp.first_name} ${emp.last_name} ${emp.preferred_name} ${emp.employee_number} ${emp.client_name ?? ""}`,
              })),
            ]}
            placeholder="Select…"
            menuWidth={320}
          />
        </Field>
        <button type="submit" disabled={!teamAssignmentId || !teamEmployeeId} className={primaryBtnCls}>
          Add to team
        </button>
      </form>

      <h3 className="mt-6 text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Current team members
      </h3>
      <div className="mt-2 flex flex-wrap items-end gap-3">
        <input
          type="search"
          value={table.q}
          onChange={(e) => table.setQ(e.target.value)}
          placeholder="Search by manager email or employee…"
          aria-label="Search team members"
          className="w-72 dt-control"
        />
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Status
          <select
            value={table.filters.status ?? ""}
            onChange={(e) => table.setFilter("status", e.target.value)}
            className="dt-control mt-0.5 block"
          >
            <option value="">Any</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="REVOKED">REVOKED</option>
          </select>
        </label>
        {(Boolean(table.q) || Object.values(table.filters).some(Boolean)) && (
          <button type="button" onClick={table.clearFilters} className={neutralOutlineBtnCls}>
            Clear
          </button>
        )}
      </div>

      <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
        {table.totalCount ?? "…"} team member{table.totalCount === 1 ? "" : "s"}
        {table.loading ? " · loading…" : ""}
      </p>

      <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              <SortableTh col="manager_email" label="Manager" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <th className="px-4 py-2 whitespace-nowrap">Client</th>
              <SortableTh col="employee_display_name" label="Employee" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="status" label="Status" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <th className="px-4 py-2 whitespace-nowrap" />
            </tr>
          </thead>
          <tbody>
            {table.rows.length === 0 && !table.loading ? (
              <tr>
                <td colSpan={5} className="px-4 py-4 text-center text-slate-500">
                  No team members match.
                </td>
              </tr>
            ) : (
              table.rows.map((m) => (
                <tr key={m.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                  <td className="px-4 py-2">{m.manager_email ?? "—"}</td>
                  <td className="px-4 py-2">{m.client_name ?? "—"}</td>
                  <td className="px-4 py-2">{m.employee_display_name ?? "—"}</td>
                  <td className="px-4 py-2">{m.status}</td>
                  <td className="px-4 py-2">
                    {m.status === "ACTIVE" ? (
                      <button
                        type="button"
                        onClick={() => {
                          if (!window.confirm(`Remove ${m.employee_display_name ?? "this member"} from the team?`)) return;
                          runAction(() => api.revokeTeamMember(headers, m.id), teamKeys, {
                            apply: () => {
                              table.mutateRow((x) => x.id === m.id, (x) => ({ ...x, status: "REVOKED" }));
                            },
                            bumpOverview: true,
                          });
                        }}
                        className="text-red-700 underline"
                      >
                        Remove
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
