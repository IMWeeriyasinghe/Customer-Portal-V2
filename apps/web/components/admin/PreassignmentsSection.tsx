"use client";

import { useState } from "react";

import { api, type AdminClient, type AuthHeaders, type Preassignment } from "@/lib/api";

import { Combobox } from "../ui/Combobox";
import { Field, PREASSIGNMENT_ROLES, primaryBtnCls, selectCls, Table } from "./adminShared";

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

export function PreassignmentsSection({
  hidden,
  headers,
  clients,
  preassignments,
  runAction,
  confirmedAction,
  preassignmentKeys,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  clients: AdminClient[];
  preassignments: Preassignment[];
  runAction: RunAction;
  confirmedAction: (message: string, action: () => Promise<unknown>, keys?: readonly string[]) => void;
  preassignmentKeys: readonly string[];
}) {
  const [preEmail, setPreEmail] = useState("");
  const [preRole, setPreRole] = useState(PREASSIGNMENT_ROLES[0]);
  const [preClientId, setPreClientId] = useState("");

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
            { bumpOverview: true },
          ).then(() => setPreEmail(""));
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

      <Table
        headers={["Email", "Intended role", "Status", ""]}
        rows={preassignments.map((p) => [
          p.email,
          p.intended_role,
          p.status,
          p.status === "PENDING" ? (
            <div key="actions" className="flex gap-2">
              <button
                type="button"
                onClick={() =>
                  runAction(() => api.patchPreassignment(headers, p.id, "APPROVED"), preassignmentKeys)
                }
                className="text-emerald-700 underline"
              >
                Approve
              </button>
              <button
                type="button"
                onClick={() =>
                  confirmedAction(
                    `Reject the preassignment for ${p.email}?`,
                    () => api.patchPreassignment(headers, p.id, "REJECTED"),
                    preassignmentKeys,
                  )
                }
                className="text-red-700 underline"
              >
                Reject
              </button>
            </div>
          ) : null,
        ])}
        emptyMessage="No preassignments yet."
      />
    </section>
  );
}
