"use client";

import { useEffect, useState } from "react";
import { useAccessToken } from "@/lib/useAccessToken";
import {
  api,
  ApiError,
  type AdminClient,
  type AdminUser,
  type AuditEvent,
  type Me,
  type Relationship,
  type SyncRun,
} from "@/lib/api";

const ASSIGNMENT_TYPES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS"];

export function AdminView() {
  const { token, loading: tokenLoading } = useAccessToken();
  const [me, setMe] = useState<Me | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [clients, setClients] = useState<AdminClient[]>([]);
  const [relationships, setRelationships] = useState<Relationship[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [syncRuns, setSyncRuns] = useState<SyncRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [grantUserId, setGrantUserId] = useState("");
  const [grantClientId, setGrantClientId] = useState("");
  const [grantType, setGrantType] = useState(ASSIGNMENT_TYPES[0]);

  function refresh() {
    if (!token) return;
    setLoading(true);
    Promise.all([
      api.getMe(token),
      api.listAdminUsers(token),
      api.listAdminClients(token),
      api.listRelationships(token),
      api.listAuditEvents(token),
      api.listSyncRuns(token),
    ])
      .then(([meResult, u, c, r, a, s]) => {
        setMe(meResult);
        setUsers(u);
        setClients(c);
        setRelationships(r);
        setAuditEvents(a);
        setSyncRuns(s);
        setError(null);
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : "Could not load admin data"))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    if (!tokenLoading) refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, tokenLoading]);

  async function handleGrant(e: React.FormEvent) {
    e.preventDefault();
    if (!grantUserId || !grantClientId) return;
    setActionError(null);
    try {
      await api.grantRelationship(token, { user_id: grantUserId, client_id: grantClientId, assignment_type: grantType });
      refresh();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not grant relationship");
    }
  }

  async function handleRevoke(id: string) {
    setActionError(null);
    try {
      await api.revokeRelationship(token, id);
      refresh();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not revoke relationship");
    }
  }

  if (tokenLoading || loading) {
    return <div className="mx-auto max-w-6xl px-6 py-10 text-sm text-slate-500">Loading admin console…</div>;
  }

  if (error) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-10">
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
      </div>
    );
  }

  if (me && !me.is_portal_admin) {
    return (
      <div className="mx-auto max-w-md px-6 py-16 text-center">
        <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Access denied
        </h1>
        <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          The admin console requires the Portal Admin role.
        </p>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-6 py-10 space-y-10">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Admin
      </h1>

      {actionError && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{actionError}</div>
      )}

      <section>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Relationships
        </h2>

        <form onSubmit={handleGrant} className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <div>
            <label className="block text-xs text-slate-500">User</label>
            <select value={grantUserId} onChange={(e) => setGrantUserId(e.target.value)} className="rounded-md border px-2 py-1 text-sm" style={{ borderColor: "var(--dt-border-medium)" }}>
              <option value="">Select…</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.email}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-500">Client</label>
            <select value={grantClientId} onChange={(e) => setGrantClientId(e.target.value)} className="rounded-md border px-2 py-1 text-sm" style={{ borderColor: "var(--dt-border-medium)" }}>
              <option value="">Select…</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs text-slate-500">Type</label>
            <select value={grantType} onChange={(e) => setGrantType(e.target.value)} className="rounded-md border px-2 py-1 text-sm" style={{ borderColor: "var(--dt-border-medium)" }}>
              {ASSIGNMENT_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>
          <button
            type="submit"
            disabled={!grantUserId || !grantClientId}
            className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
            style={{ background: "var(--dt-gradient-brand)" }}
          >
            Grant
          </button>
        </form>

        <div className="mt-4 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
          <table className="w-full text-left text-sm">
            <thead style={{ background: "var(--dt-surface-50)" }}>
              <tr>
                <th className="px-4 py-2">User</th>
                <th className="px-4 py-2">Client</th>
                <th className="px-4 py-2">Type</th>
                <th className="px-4 py-2">Scope</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody>
              {relationships.map((r) => (
                <tr key={r.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                  <td className="px-4 py-2">{r.user_email}</td>
                  <td className="px-4 py-2">{r.client_name}</td>
                  <td className="px-4 py-2">{r.assignment_type}</td>
                  <td className="px-4 py-2">{r.manager_scope ?? "—"}</td>
                  <td className="px-4 py-2">{r.status}</td>
                  <td className="px-4 py-2">
                    {r.status === "ACTIVE" && (
                      <button type="button" onClick={() => handleRevoke(r.id)} className="text-red-700 underline">
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Sync runs
        </h2>
        <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
          <table className="w-full text-left text-sm">
            <thead style={{ background: "var(--dt-surface-50)" }}>
              <tr>
                <th className="px-4 py-2">Started</th>
                <th className="px-4 py-2">Mode</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2">Correlation ID</th>
              </tr>
            </thead>
            <tbody>
              {syncRuns.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-4 text-center text-slate-500">
                    No sync runs yet.
                  </td>
                </tr>
              ) : (
                syncRuns.map((run) => (
                  <tr key={run.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                    <td className="px-4 py-2">{new Date(run.started_at).toLocaleString()}</td>
                    <td className="px-4 py-2">{run.mode}</td>
                    <td className="px-4 py-2">{run.status}</td>
                    <td className="px-4 py-2 font-mono text-xs">{run.correlation_id}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Audit history
        </h2>
        <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
          <table className="w-full text-left text-sm">
            <thead style={{ background: "var(--dt-surface-50)" }}>
              <tr>
                <th className="px-4 py-2">When</th>
                <th className="px-4 py-2">Action</th>
                <th className="px-4 py-2">Target</th>
              </tr>
            </thead>
            <tbody>
              {auditEvents.length === 0 ? (
                <tr>
                  <td colSpan={3} className="px-4 py-4 text-center text-slate-500">
                    No audit events yet.
                  </td>
                </tr>
              ) : (
                auditEvents.map((e) => (
                  <tr key={e.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                    <td className="px-4 py-2">{new Date(e.created_at).toLocaleString()}</td>
                    <td className="px-4 py-2">{e.action}</td>
                    <td className="px-4 py-2">
                      {e.target_type}:{e.target_id}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
