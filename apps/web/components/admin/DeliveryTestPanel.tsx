"use client";

import { useCallback, useEffect, useState } from "react";

import {
  api,
  ApiError,
  type AuthHeaders,
  type DeliveryTestConfig,
  type DeliveryTestResult,
} from "@/lib/api";

import { DismissibleNotice, neutralOutlineBtnCls, primaryBtnCls } from "./adminShared";
import { InlineLoader } from "./InlineLoader";

/**
 * Portal Invitations sub-tab: "Delivery Test".
 *
 * A Portal Administrator-only diagnostic that sends a fixed, non-invitation
 * email to any address to verify the configured mail channel actually
 * works. Deliberately separate from Eligible Recipients / Invitations &
 * History - it never creates an Entra guest, an eligible-recipient row, or
 * a portal invitation, and it never records "Sent": a Graph HTTP 202 is
 * shown as "Submitted", because that is all it proves.
 */
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s.]+$/;

const RESULT_BADGE: Record<DeliveryTestResult["result"], { label: string; style: React.CSSProperties }> = {
  submitted: {
    label: "Submitted",
    style: { background: "var(--dt-status-positive-bg)", borderColor: "var(--dt-status-positive-border)", color: "var(--dt-status-positive-text)" },
  },
  failed: {
    label: "Failed",
    style: { background: "var(--dt-status-negative-bg)", borderColor: "var(--dt-status-negative-border)", color: "var(--dt-status-negative-text)" },
  },
  blocked: {
    label: "Blocked",
    style: { background: "var(--dt-status-neutral-bg)", borderColor: "var(--dt-status-neutral-border)", color: "var(--dt-status-neutral-text)" },
  },
};

function ResultBadge({ result }: { result: DeliveryTestResult["result"] }) {
  const b = RESULT_BADGE[result];
  return (
    <span className="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium" style={b.style}>
      {b.label}
    </span>
  );
}

function maskEmail(email: string): string {
  const [local, domain] = email.split("@");
  if (!domain) return email;
  const shown = local.slice(0, 1) || "*";
  return `${shown}${"*".repeat(Math.max(local.length - 1, 1))}@${domain}`;
}

export function DeliveryTestPanel({
  hidden,
  headers,
  active,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  active: boolean;
}) {
  const [config, setConfig] = useState<DeliveryTestConfig | null>(null);
  const [history, setHistory] = useState<DeliveryTestResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [sending, setSending] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [lastResult, setLastResult] = useState<DeliveryTestResult | null>(null);

  const load = useCallback(() => {
    if (!headers) return;
    setLoading(true);
    setError(null);
    Promise.all([api.getDeliveryTestConfig(headers), api.getDeliveryTestHistory(headers)])
      .then(([c, h]) => {
        setConfig(c);
        setHistory(h);
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not load the delivery test panel"))
      .finally(() => setLoading(false));
  }, [headers]);

  useEffect(() => {
    if (hidden || !active) return;
    load();
  }, [hidden, active, load]);

  if (hidden) return null;

  const trimmed = email.trim().toLowerCase();
  const emailValid = EMAIL_RE.test(trimmed) && !trimmed.split("@")[0].includes("+");
  const emailHint = trimmed && !emailValid ? "Enter a valid email address." : "";

  const doSend = () => {
    if (!headers || !emailValid) return;
    setSending(true);
    setError(null);
    setConfirmOpen(false);
    api
      .sendDeliveryTest(headers, trimmed)
      .then((r) => {
        setLastResult(r);
        setEmail("");
        setHistory((h) => [r, ...h].slice(0, 50));
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "The delivery test could not be sent"))
      .finally(() => setSending(false));
  };

  const onSendClick = () => {
    if (!emailValid || sending) return;
    if (config?.requires_confirmation) {
      setConfirmOpen(true);
    } else {
      doSend();
    }
  };

  return (
    <section id="admin-delivery-test" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-invitations">
      {loading && !config && <InlineLoader label="Loading delivery test…" size="sm" />}
      {error && <DismissibleNotice onDismiss={() => setError(null)}>{error}</DismissibleNotice>}

      {config && (
        <div className="space-y-5">
          <div className="rounded-xl border bg-white p-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className="inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide"
                style={{ background: "#fff3e9", borderColor: "#f4d3bb", color: "#8c4e21" }}
              >
                {config.environment || "unknown"}
              </span>
              <span className="text-xs text-slate-500">
                Policy: <span className="font-medium text-slate-700">{config.policy}</span> · Transport:{" "}
                <span className="font-medium text-slate-700">{config.transport}</span>
              </span>
            </div>
            <dl className="mt-3 grid grid-cols-1 gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
              <div>
                <dt className="text-slate-500">Sender address</dt>
                <dd className="font-medium text-slate-800">{config.sender_address || "(not configured)"}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Sender name</dt>
                <dd className="font-medium text-slate-800">{config.sender_name}</dd>
              </div>
            </dl>
            {!config.enabled && (
              <p className="mt-3 text-xs text-red-700">The email delivery test is not enabled in this environment.</p>
            )}
            <p className="mt-3 text-xs text-slate-500">
              This sends a fixed diagnostic message only. It does not grant portal access, create an Entra guest,
              or create a portal invitation.
            </p>
          </div>

          <div className="rounded-xl border bg-white p-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <label htmlFor="delivery-test-email" className="block text-xs font-semibold text-slate-700">
              Recipient email address
            </label>
            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              <input
                id="delivery-test-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@example.com"
                disabled={!config.enabled || sending}
                className="dt-control w-full max-w-xs"
              />
              <button
                type="button"
                className={primaryBtnCls}
                disabled={!config.enabled || !emailValid || sending}
                onClick={onSendClick}
              >
                {sending ? "Sending…" : "Send test email"}
              </button>
            </div>
            {emailHint && <p className="mt-1 text-[11px] text-red-700">{emailHint}</p>}

            {lastResult && (
              <div className="mt-3 rounded-lg border bg-slate-50 p-3 text-xs" style={{ borderColor: "var(--dt-border-base)" }}>
                <div className="flex items-center gap-2">
                  <ResultBadge result={lastResult.result} />
                  <span className="font-medium text-slate-700">{maskEmail(lastResult.recipient_normalized)}</span>
                </div>
                {lastResult.result === "submitted" ? (
                  <p className="mt-1 text-slate-600">
                    Accepted by Microsoft Graph (HTTP {lastResult.http_status ?? 202}). This confirms submission
                    only - final inbox placement still depends on the receiving mail system. Reference:{" "}
                    {lastResult.correlation_id}
                  </p>
                ) : (
                  <p className="mt-1 text-slate-600">{lastResult.failure_reason || "The delivery test did not succeed."}</p>
                )}
              </div>
            )}
          </div>

          <div className="rounded-xl border bg-white p-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Recent delivery tests</h3>
            {history.length === 0 ? (
              <p className="mt-2 text-xs text-slate-500">No delivery tests have been sent yet.</p>
            ) : (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="text-[10px] uppercase tracking-wide text-slate-500">
                      <th className="px-2 py-1">Recipient</th>
                      <th className="px-2 py-1">Scope</th>
                      <th className="px-2 py-1">Result</th>
                      <th className="px-2 py-1">Requested</th>
                      <th className="px-2 py-1">Reference</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((h) => (
                      <tr key={h.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                        <td className="px-2 py-1.5">{maskEmail(h.recipient_normalized)}</td>
                        <td className="px-2 py-1.5 capitalize">{h.recipient_scope}</td>
                        <td className="px-2 py-1.5">
                          <ResultBadge result={h.result} />
                        </td>
                        <td className="px-2 py-1.5 tabular-nums">{new Date(h.requested_at).toLocaleString()}</td>
                        <td className="px-2 py-1.5 font-mono text-[10px] text-slate-500">{h.correlation_id.slice(0, 12)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {confirmOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-label="Confirm Production diagnostic email">
          <div className="w-full max-w-md rounded-xl bg-white p-5 shadow-xl">
            <h2 className="text-sm font-semibold text-slate-900">Send a Production diagnostic email?</h2>
            <p className="mt-2 text-xs leading-relaxed text-slate-600">
              You are about to send a real Production diagnostic email to <strong>{trimmed}</strong>. This will
              not create portal access, an Entra guest, or a portal invitation.
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button type="button" className={neutralOutlineBtnCls} onClick={() => setConfirmOpen(false)}>
                Cancel
              </button>
              <button type="button" className={primaryBtnCls} onClick={doSend}>
                Send live diagnostic
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
