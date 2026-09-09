"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import {
  api,
  ApiError,
  type AuthHeaders,
  type Invitation,
  type InvitationCandidate,
  type InvitationPreview,
  type MailHealth,
} from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { Pagination } from "../ui/Pagination";
import { neutralOutlineBtnCls, selectCls, SortableTh } from "./adminShared";

const INV_STATUSES = [
  "not_sent",
  "ready_to_send",
  "entra_unmatched",
  "submitted",
  "send_failed",
  "retried",
  "welcome_submitted",
  "first_login_completed",
  "access_disabled",
  "revoked",
];

const STATUS_LABEL: Record<string, string> = {
  not_sent: "Not sent",
  ready_to_send: "Ready to send",
  entra_unmatched: "Entra unmatched",
  submitted: "Submitted",
  send_failed: "Send failed",
  retried: "Resent",
  welcome_submitted: "Welcome submitted",
  first_login_completed: "Logged in",
  access_disabled: "Access disabled",
  revoked: "Revoked",
};

function statusTone(s: string): string {
  if (s === "send_failed") return "var(--dt-brand-red, #bf1e2e)";
  if (s === "entra_unmatched") return "var(--dt-brand-orange-happy, #fcb040)";
  if (s === "first_login_completed") return "var(--dt-brand-green, #056839)";
  return "var(--dt-text-secondary)";
}

export function InvitationsSection({
  hidden,
  headers,
  onError,
  bumpOverview,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  onError: (message: string | null) => void;
  bumpOverview: () => void;
}) {
  const [health, setHealth] = useState<MailHealth | null>(null);
  const [candidates, setCandidates] = useState<InvitationCandidate[]>([]);
  const [candQuery, setCandQuery] = useState("");
  const [candLoading, setCandLoading] = useState(false);
  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const fetcher = useCallback(
    (q: ServerTableQuery) =>
      api.listInvitationsPaged(headers, {
        q: q.q || undefined,
        page: q.page,
        pageSize: q.pageSize,
        sort: q.sort,
        dir: q.dir,
        status: q.filters.status || undefined,
        cohort: q.filters.cohort || undefined,
      }),
    [headers],
  );
  const table = useServerTable<Invitation>({
    urlKey: "inv",
    fetcher,
    enabled: !hidden,
    defaultSort: { col: "created_at", dir: "desc" },
    filterKeys: ["status", "cohort"],
  });

  useEffect(() => {
    if (hidden || !headers) return;
    api.getMailHealth(headers).then(setHealth).catch(() => setHealth(null));
  }, [hidden, headers]);

  const loadCandidates = useCallback(() => {
    if (!headers) return;
    setCandLoading(true);
    api
      .listInvitationCandidates(headers, { q: candQuery || undefined })
      .then(setCandidates)
      .catch((e) => onError(e instanceof ApiError ? e.message : "Could not load recipients"))
      .finally(() => setCandLoading(false));
  }, [headers, candQuery, onError]);

  useEffect(() => {
    if (hidden) return;
    const t = setTimeout(loadCandidates, 300);
    return () => clearTimeout(t);
  }, [hidden, loadCandidates]);

  const invitedEmails = useMemo(
    () => new Set(table.rows.map((r) => r.email_normalized)),
    [table.rows],
  );

  async function run<T>(id: string, fn: () => Promise<T>, after?: (v: T) => void) {
    setBusyId(id);
    onError(null);
    try {
      const v = await fn();
      after?.(v);
      bumpOverview();
    } catch (e) {
      onError(e instanceof ApiError ? e.message : "Action failed");
    } finally {
      setBusyId(null);
    }
  }

  const anyFilter = Boolean(table.q) || Object.values(table.filters).some(Boolean);

  return (
    <section id="admin-invitations" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-invitations">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Portal Invitations
      </h2>
      <p className="mt-1 max-w-2xl text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Invite people to the portal and track rollout. Sending uses the configured mail transport - in Dev the
        null / no-send transport writes to a dev outbox and emails nobody.
      </p>

      {health && (
        <div
          className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border p-3 text-xs"
          style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}
        >
          <span>
            <strong>Transport:</strong> {health.transport} {health.sends_email ? "(sends email)" : "(no-send)"}
          </span>
          <span>
            <strong>Allowlist:</strong>{" "}
            {health.allowlist_enforced === false
              ? "disabled"
              : (health.allowlist ?? []).join(", ") || "empty (nothing can be sent live)"}
          </span>
          {health.shared_mailbox && (
            <span>
              <strong>Mailbox:</strong> {health.shared_mailbox}
            </span>
          )}
          {health.note && <span style={{ color: "var(--dt-text-muted)" }}>{health.note}</span>}
        </div>
      )}

      {/* ---- Eligible recipients ---- */}
      <h3 className="mt-6 text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Eligible recipients
      </h3>
      <div className="mt-2 flex flex-wrap items-end gap-3">
        <input
          type="search"
          value={candQuery}
          onChange={(e) => setCandQuery(e.target.value)}
          placeholder="Search by name or email…"
          aria-label="Search recipients"
          className="w-72 dt-control"
        />
        <button type="button" onClick={loadCandidates} className={neutralOutlineBtnCls}>
          Refresh
        </button>
        {candLoading && <span className="text-xs text-slate-500">loading…</span>}
      </div>
      <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              {["Email", "Name", "Roles", "Signed in?", "Entra match", "Invitation", ""].map((h) => (
                <th key={h || "act"} className="px-4 py-2 whitespace-nowrap">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {candidates.length === 0 && !candLoading ? (
              <tr>
                <td colSpan={7} className="px-4 py-4 text-center text-slate-500">
                  No eligible recipients match.
                </td>
              </tr>
            ) : (
              candidates.slice(0, 100).map((c) => {
                const already = invitedEmails.has(c.email) || Boolean(c.invitation_state);
                return (
                  <tr key={c.email} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                    <td className="px-4 py-2">{c.email}</td>
                    <td className="px-4 py-2">{c.display_name || "—"}</td>
                    <td className="px-4 py-2 text-xs">{c.roles.join(", ") || "—"}</td>
                    <td className="px-4 py-2">{c.has_logged_in ? "Yes" : "No"}</td>
                    <td className="px-4 py-2 text-xs">{c.entra_match}</td>
                    <td className="px-4 py-2 text-xs">
                      {c.invitation_state ? STATUS_LABEL[c.invitation_state] ?? c.invitation_state : "—"}
                    </td>
                    <td className="px-4 py-2">
                      {already ? (
                        <span className="text-xs text-slate-400">already invited</span>
                      ) : (
                        <button
                          type="button"
                          disabled={busyId === c.email}
                          onClick={() =>
                            run(
                              c.email,
                              () => api.createInvitation(headers, { email: c.email }),
                              () => {
                                table.reload();
                                loadCandidates();
                              },
                            )
                          }
                          className="text-emerald-700 underline"
                        >
                          {busyId === c.email ? "Adding…" : "Add invitation"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {/* ---- Invitations ---- */}
      <h3 className="mt-6 text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Invitations
      </h3>
      <div className="mt-2 flex flex-wrap items-end gap-3">
        <input
          type="search"
          value={table.q}
          onChange={(e) => table.setQ(e.target.value)}
          placeholder="Search by email…"
          aria-label="Search invitations"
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
            {INV_STATUSES.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABEL[s] ?? s}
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
        {table.totalCount ?? "…"} invitation{table.totalCount === 1 ? "" : "s"}
        {table.loading ? " · loading…" : ""}
      </p>

      <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              <SortableTh col="email" label="Email" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="status" label="Status" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="cohort" label="Cohort" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="sent_at" label="Sent" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <th className="px-4 py-2 whitespace-nowrap">Attempts</th>
              <th className="px-4 py-2 whitespace-nowrap" />
            </tr>
          </thead>
          <tbody>
            {table.rows.length === 0 && !table.loading ? (
              <tr>
                <td colSpan={6} className="px-4 py-4 text-center text-slate-500">
                  No invitations yet.
                </td>
              </tr>
            ) : (
              table.rows.map((inv) => {
                const busy = busyId === inv.id;
                const canSend = inv.status !== "revoked";
                const isSubmitted = inv.status === "submitted" || inv.status === "retried";
                return (
                  <tr key={inv.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                    <td className="px-4 py-2">
                      {inv.email}
                      {inv.last_error && (
                        <div className="text-xs text-red-700" title={inv.last_error}>
                          {inv.last_error.slice(0, 80)}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2">
                      <span style={{ color: statusTone(inv.status), fontWeight: 500 }}>
                        {STATUS_LABEL[inv.status] ?? inv.status}
                      </span>
                    </td>
                    <td className="px-4 py-2 text-xs">{inv.cohort || "—"}</td>
                    <td className="px-4 py-2 text-xs">
                      {inv.sent_at ? new Date(inv.sent_at).toLocaleString() : "—"}
                    </td>
                    <td className="px-4 py-2 tabular-nums">{inv.send_attempts}</td>
                    <td className="px-4 py-2">
                      <div className="flex flex-wrap gap-2 text-xs">
                        <button
                          type="button"
                          className="underline"
                          onClick={() => run(inv.id, () => api.previewInvitation(headers, inv.id), setPreview)}
                        >
                          Preview
                        </button>
                        {canSend && !isSubmitted && (
                          <button
                            type="button"
                            disabled={busy}
                            className="text-emerald-700 underline"
                            onClick={() =>
                              run(
                                inv.id,
                                () => api.sendInvitation(headers, inv.id),
                                (v) => table.mutateRow((x) => x.id === v.id, () => v),
                              )
                            }
                          >
                            {busy ? "Sending…" : "Send"}
                          </button>
                        )}
                        {canSend && isSubmitted && (
                          <button
                            type="button"
                            disabled={busy}
                            className="text-emerald-700 underline"
                            onClick={() => {
                              if (!window.confirm(`Resend the invitation to ${inv.email}?`)) return;
                              run(
                                inv.id,
                                () => api.resendInvitation(headers, inv.id, true),
                                (v) => table.mutateRow((x) => x.id === v.id, () => v),
                              );
                            }}
                          >
                            {busy ? "Resending…" : "Resend"}
                          </button>
                        )}
                        {inv.status === "entra_unmatched" && (
                          <button
                            type="button"
                            disabled={busy}
                            className="underline"
                            onClick={() =>
                              run(
                                inv.id,
                                () => api.entraB2bInvite(headers, inv.id),
                                (v) => table.mutateRow((x) => x.id === v.id, () => v),
                              )
                            }
                          >
                            Entra B2B invite
                          </button>
                        )}
                        {inv.status !== "revoked" && (
                          <button
                            type="button"
                            disabled={busy}
                            className="text-red-700 underline"
                            onClick={() => {
                              if (!window.confirm(`Revoke the invitation to ${inv.email}?`)) return;
                              run(
                                inv.id,
                                () => api.revokeInvitation(headers, inv.id),
                                (v) => table.mutateRow((x) => x.id === v.id, () => v),
                              );
                            }}
                          >
                            Revoke
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
      <div className="mt-3">
        <Pagination page={table.page} totalPages={table.totalPages} onChange={table.setPage} />
      </div>

      {preview && (
        <div
          role="dialog"
          aria-label="Invitation email preview"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          onClick={() => setPreview(null)}
        >
          <div
            className="max-h-[85vh] w-full max-w-xl overflow-auto rounded-lg bg-white p-4 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2 flex items-center justify-between">
              <h4 className="text-sm font-semibold">Preview — {preview.recipient_email}</h4>
              <button type="button" onClick={() => setPreview(null)} className="text-sm underline">
                Close
              </button>
            </div>
            <p className="text-xs text-slate-500">Subject: {preview.subject}</p>
            {preview.recipient_roles.length > 0 && (
              <p className="text-xs text-slate-500">Roles at send time: {preview.recipient_roles.join(", ")}</p>
            )}
            <div
              className="mt-2 rounded border"
              style={{ borderColor: "var(--dt-border-base)" }}
              // The body is server-rendered sanitised HTML from our own
              // template (inline CSS only, no scripts / external assets).
              dangerouslySetInnerHTML={{ __html: preview.html_body }}
            />
          </div>
        </div>
      )}
    </section>
  );
}
