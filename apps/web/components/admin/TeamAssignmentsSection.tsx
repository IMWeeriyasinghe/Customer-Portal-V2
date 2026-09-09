"use client";

import { useMemo, useState } from "react";

import {
  api,
  type AdminEmployee,
  type AdminUser,
  type AuthHeaders,
  type Relationship,
} from "@/lib/api";

import { Combobox } from "../ui/Combobox";
import { Field, primaryBtnCls } from "./adminShared";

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
          runAction(() => api.addTeamMember(headers, teamAssignmentId, teamEmployeeId), teamKeys);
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
    </section>
  );
}
