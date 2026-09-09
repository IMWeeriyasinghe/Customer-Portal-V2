"use client";

import { useState } from "react";

import {
  api,
  type AdminClient,
  type AdminUser,
  type AuthHeaders,
  type Relationship,
} from "@/lib/api";

import { SourceBadge } from "../ui/Badge";
import { Combobox } from "../ui/Combobox";
import { ASSIGNMENT_TYPES, Field, MANAGER_SCOPES, primaryBtnCls, selectCls, Table, userPickerOptions } from "./adminShared";

type RunAction = (
  action: () => Promise<unknown>,
  keys?: readonly string[],
  opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
) => Promise<void>;

export function RelationshipsSection({
  hidden,
  headers,
  users,
  clients,
  relationships,
  setRelationships,
  runAction,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  users: AdminUser[];
  clients: AdminClient[];
  relationships: Relationship[];
  setRelationships: React.Dispatch<React.SetStateAction<Relationship[]>>;
  runAction: RunAction;
}) {
  const [grantUserId, setGrantUserId] = useState("");
  const [grantClientId, setGrantClientId] = useState("");
  const [grantType, setGrantType] = useState(ASSIGNMENT_TYPES[0]);
  const [grantManagerScope, setGrantManagerScope] = useState(MANAGER_SCOPES[0]);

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
                const rel = row as Relationship;
                setRelationships((prev) => [rel, ...prev.filter((r) => r.id !== rel.id)]);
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

      <Table
        headers={["User", "Client", "Type", "Scope", "Source", "Status", ""]}
        rows={relationships.map((r) => [
          r.user_email,
          r.client_name,
          r.assignment_type,
          r.manager_scope ?? "—",
          <SourceBadge key="source" source={r.source} />,
          r.status === "REVOKED" && r.revoked_at
            ? `REVOKED ${new Date(r.revoked_at).toLocaleDateString()}`
            : r.status,
          r.status === "ACTIVE" ? (
            <button
              key="revoke"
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
                    setRelationships((prev) => prev.map((x) => (x.id === rel.id ? rel : x)));
                  },
                  bumpOverview: true,
                });
              }}
              className="text-red-700 underline"
            >
              Revoke
            </button>
          ) : null,
        ])}
        emptyMessage="No relationships yet."
      />
    </section>
  );
}
