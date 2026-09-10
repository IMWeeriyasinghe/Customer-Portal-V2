"use client";

import { useCallback, useEffect, useState } from "react";

import {
  api,
  ApiError,
  type AuthHeaders,
  type DeliveryControls,
  type MailAllowlistEntry,
} from "@/lib/api";

import { DismissibleNotice, neutralOutlineBtnCls } from "./adminShared";
import { InlineLoader } from "./InlineLoader";

/**
 * Invitation Delivery Controls (Portal Invitations sub-tab).
 *
 * Shows the current environment prominently and, for non-production
 * environments, lets a full Portal Administrator manage the portal-managed
 * recipient allowlist that is unioned with the environment-configured
 * MAIL_ALLOWLIST. Environment entries are read-only. Nothing here ever sends
 * an invitation, and there is deliberately no "disable the allowlist" switch.
 */
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s.]+$/;

function SourceBadge({ source }: { source: MailAllowlistEntry["source"] }) {
  const env = source === "environment";
  return (
    <span
      className="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium"
      style={
        env
          ? { background: "var(--dt-status-neutral-bg)", borderColor: "var(--dt-status-neutral-border)", color: "var(--dt-status-neutral-text)" }
          : { background: "#fff3e9", borderColor: "#f4d3bb", color: "#8c4e21" }
      }
    >
      {env ? "Environment" : "Portal managed"}
    </span>
  );
}

export function DeliveryControlsPanel({
  hidden,
  headers,
  active,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  active: boolean;
}) {
  const [data, setData] = useState<DeliveryControls | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [note, setNote] = useState("");
  const [adding, setAdding] = useState(false);

  const load = useCallback(() => {
    if (!headers) return;
    setLoading(true);
    api
      .getInvitationDeliveryControls(headers)
      .then(setData)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not load delivery controls"))
      .finally(() => setLoading(false));
  }, [headers]);

  useEffect(() => {
    if (hidden || !active) return;
    load();
  }, [hidden, active, load]);

  if (hidden) return null;

  const corporateOnly = data?.corporate_domain_required ?? false;
  const internalDomain = data?.internal_domain ?? "dijitalteam.com";
  const trimmed = email.trim().toLowerCase();
  const emailValid =
    EMAIL_RE.test(trimmed) &&
    !trimmed.split("@")[0].includes("+") &&
    (!corporateOnly || trimmed.endsWith(`@${internalDomain}`));
  const emailHint =
    trimmed && !EMAIL_RE.test(trimmed)
      ? "Enter a valid email address."
      : trimmed && trimmed.split("@")[0].includes("+")
        ? "Plus-addressed (name+tag@) addresses are not accepted."
        : trimmed && corporateOnly && !trimmed.endsWith(`@${internalDomain}`)
          ? `This environment only accepts @${internalDomain} addresses.`
          : "";

  async function addEntry() {
    if (!emailValid || adding) return;
    setAdding(true);
    setError(null);
    try {
      await api.addMailAllowlistEntry(headers, { email: trimmed, note: note.trim() || undefined });
      setEmail("");
      setNote("");
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not add the address");
    } finally {
      setAdding(false);
    }
  }

  async function toggleEntry(entry: MailAllowlistEntry) {
    if (!entry.id || busyId) return;
    if (entry.enabled && !window.confirm(`Disable invitations to ${entry.normalized_email}? Invitations already sent are not affected.`)) return;
    setBusyId(entry.id);
    setError(null);
    try {
      await api.updateMailAllowlistEntry(headers, entry.id, { enabled: !entry.enabled });
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not update the entry");
    } finally {
      setBusyId(null);
    }
  }

  async function removeEntry(entry: MailAllowlistEntry) {
    if (!entry.id || busyId) return;
    if (!window.confirm(`Remove ${entry.normalized_email} from the Mail Allowlist? Invitations already sent are not affected.`)) return;
    setBusyId(entry.id);
    setError(null);
    try {
      await api.deleteMailAllowlistEntry(headers, entry.id);
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not remove the entry");
    } finally {
      setBusyId(null);
    }
  }

  const envTone = data?.is_production
    ? { bg: "#edf8f2", border: "#cce7d9", text: "#056839" }
    : { bg: "#fff7ed", border: "#f4d3bb", text: "#8c4e21" };

  return (
    <div>
      <h3 className="mt-6 text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Invitation Delivery Controls
      </h3>

      {data && (
        <div
          className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border p-3 text-sm"
          style={{ background: envTone.bg, borderColor: envTone.border, color: envTone.text }}
          role="status"
        >
          <strong>{data.environment_label}</strong>
          <span style={{ opacity: 0.75 }}>Policy: {data.policy}</span>
          {data.is_non_production && (
            <span style={{ opacity: 0.75 }}>
              Only approved recipients receive invitations in this environment.
            </span>
          )}
        </div>
      )}

      {error && (
        <div className="mt-3">
          <DismissibleNotice onDismiss={() => setError(null)}>{error}</DismissibleNotice>
        </div>
      )}

      {loading && <InlineLoader label="Loading delivery controls…" size="xs" className="mt-3" />}

      {data && !data.is_production && (
        <div className="mt-4 rounded-xl border bg-white p-4 shadow-sm" style={{ borderColor: "#eadfd8" }}>
          <div className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Add an approved test recipient
          </div>
          <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
            {corporateOnly
              ? `Only @${internalDomain} addresses can be added in this environment.`
              : `Adds an address to the allowlist. This never sends an invitation.`}
          </p>
          <div className="mt-2 flex flex-wrap items-start gap-2">
            <div>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@dijitalteam.com"
                aria-label="Recipient email to approve"
                aria-invalid={Boolean(emailHint)}
                className="w-72 dt-control"
              />
              {emailHint && (
                <div className="mt-1 text-xs" style={{ color: "var(--dt-brand-red, #bf1e2e)" }}>
                  {emailHint}
                </div>
              )}
            </div>
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Note (optional)"
              aria-label="Note"
              maxLength={500}
              className="w-56 dt-control"
            />
            <button
              type="button"
              disabled={!emailValid || adding}
              onClick={addEntry}
              className="rounded-lg border border-orange-200 bg-orange-50 px-3 py-1.5 text-xs font-semibold text-orange-800 hover:bg-orange-100 disabled:opacity-50"
            >
              {adding ? "Adding…" : "Add recipient"}
            </button>
          </div>
        </div>
      )}

      <div className="mt-4 overflow-x-auto rounded-xl border bg-white shadow-sm" style={{ borderColor: "#eadfd8" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              <th className="px-4 py-2">Email address</th>
              <th className="px-4 py-2">Status</th>
              <th className="px-4 py-2">Source</th>
              <th className="px-4 py-2">Note</th>
              <th className="px-4 py-2 whitespace-nowrap">Last updated</th>
              <th className="px-4 py-2" />
            </tr>
          </thead>
          <tbody>
            {(data?.entries ?? []).length === 0 && !loading ? (
              <tr>
                <td colSpan={6} className="px-4 py-4 text-center text-slate-500">
                  No allowed recipients.
                </td>
              </tr>
            ) : (
              (data?.entries ?? []).map((e) => {
                const busy = busyId === e.id;
                return (
                  <tr
                    key={e.id ?? `env:${e.normalized_email}`}
                    className="border-t"
                    style={{ borderColor: "var(--dt-border-base)" }}
                  >
                    <td className="px-4 py-2">{e.normalized_email}</td>
                    <td className="px-4 py-2">
                      <span
                        className="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium"
                        style={
                          e.enabled
                            ? { background: "var(--dt-status-success-bg)", borderColor: "var(--dt-status-success-border)", color: "var(--dt-status-success-text)" }
                            : { background: "var(--dt-status-neutral-bg)", borderColor: "var(--dt-status-neutral-border)", color: "var(--dt-status-neutral-text)" }
                        }
                      >
                        {e.enabled ? "Enabled" : "Disabled"}
                      </span>
                    </td>
                    <td className="px-4 py-2"><SourceBadge source={e.source} /></td>
                    <td className="px-4 py-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>{e.note || "—"}</td>
                    <td className="px-4 py-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                      {e.updated_at ? new Date(e.updated_at).toLocaleString() : "—"}
                    </td>
                    <td className="px-4 py-2">
                      {e.source === "environment" ? (
                        <span className="text-xs text-slate-400">read-only</span>
                      ) : (
                        <div className="flex flex-wrap gap-2 text-xs">
                          {busy && <InlineLoader label="Updating…" size="xs" />}
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => toggleEntry(e)}
                            className="underline"
                          >
                            {e.enabled ? "Disable" : "Enable"}
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => removeEntry(e)}
                            className="text-red-700 underline"
                          >
                            Remove
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      {data?.is_production && (
        <p className="mt-3 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Production sends live invitations to eligible portal recipients. The internal test
          allowlist does not apply here.
        </p>
      )}
      <button type="button" onClick={load} className={`${neutralOutlineBtnCls} mt-3`}>
        Refresh
      </button>
    </div>
  );
}
