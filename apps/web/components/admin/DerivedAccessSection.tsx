"use client";

import { HelpLink } from "@/components/help/HelpLink";
import { useEffect, useRef, useState } from "react";

import {
  api,
  ApiError,
  type AuthHeaders,
  type DerivedAccessActionResult,
  type DerivedAccessStatus,
} from "@/lib/api";

import { primaryBtnCls } from "./adminShared";

export function derivedStatusTone(state: DerivedAccessStatus["display_state"]): { bg: string; fg: string; label: string } {
  switch (state) {
    case "Active":
      return { bg: "#dcfce7", fg: "#166534", label: "Active" };
    case "Paused":
      return { bg: "#fef9c3", fg: "#854d0e", label: "Paused" };
    case "Error":
      return { bg: "#fee2e2", fg: "#991b1b", label: "Error" };
    default:
      return { bg: "#e0e7ff", fg: "#3730a3", label: "Reconciliation required" };
  }
}

/**
 * Derived Access Control Centre (Portal Administration - Access &
 * Relationships). Plain-English status plus the guided workflow
 * Preview -> Reconcile all users -> Review -> Activate -> Automatic
 * maintenance, and Pause / Emergency rollback.
 *
 * This component only calls the allowlisted
 * /api/v1/admin/derived-access/* endpoints and greys buttons out
 * according to the `can_*` hints the status endpoint returns. The real
 * enforcement of the workflow order (and the Production confirmation
 * phrase) is server-side in app/services/derived_access_workflow.py /
 * app/api/v1/admin.py - this UI is a convenience, not the gate. See
 * docs/architecture/DERIVED_ACCESS_CONTROL_CENTRE.md.
 */
export function DerivedAccessSection({
  headers,
  active,
  canManage,
  onStatusChange,
}: {
  headers: AuthHeaders;
  active: boolean;
  // derived_access.manage (or legacy access.manage) - a derived_access.view-
  // only holder sees status/grants/orphans/dry-run results but never the
  // Preview/Reconcile/Activate/Pause/auto-maintenance/rollback controls,
  // all of which the backend also gates on derived_access.manage (v2.5.0
  // correction 4 - every one of these, including Preview, is a `manage`-
  // gated endpoint server-side, not `view`).
  canManage: boolean;
  // Lifts the latest known status to the Overview tab's status strip -
  // no separate/duplicate fetch there, just whatever this section (the
  // single source of truth for derived-access status) has loaded so far.
  onStatusChange?: (status: DerivedAccessStatus | null) => void;
}) {
  const [status, setStatus] = useState<DerivedAccessStatus | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [lastPreview, setLastPreview] = useState<Record<string, unknown> | null>(null);
  const hasLoaded = useRef(false);

  function applyResult(res: DerivedAccessActionResult) {
    setStatus(res.status);
    onStatusChange?.(res.status);
    setNotice(res.message || null);
    setActionError(null);
  }

  function loadStatus() {
    if (!headers) return;
    api
      .getDerivedAccessStatus(headers)
      .then((s) => {
        setStatus(s);
        onStatusChange?.(s);
        setLoadError(null);
      })
      .catch((err) => {
        // Allow a retry on the next tab open if the very first load failed.
        if (!status) hasLoaded.current = false;
        setLoadError(err instanceof ApiError ? err.message : "Failed to load derived access status.");
      });
  }

  useEffect(() => {
    if (!active || hasLoaded.current || !headers) return;
    hasLoaded.current = true;
    loadStatus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, headers]);

  async function run(key: string, fn: () => Promise<DerivedAccessActionResult>) {
    if (!headers) return;
    setBusy(key);
    setActionError(null);
    setNotice(null);
    try {
      const res = await fn();
      applyResult(res);
      // The preview panel only ever reflects an actual Preview run - clear
      // it after any state-changing action so stale numbers don't linger.
      setLastPreview(key === "preview" ? (res.reconcile_result ?? {}) : null);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Action failed.");
      // A rejected transition can mean our view of the phase is stale
      // (another admin/tab changed it) - resync so the buttons re-gate.
      loadStatus();
    } finally {
      setBusy(null);
    }
  }

  function onActivate() {
    if (!status) return;
    if (status.environment === "prod") {
      const phrase = status.activation_confirmation_phrase || "ACTIVATE DERIVED ACCESS IN PRODUCTION";
      const entered = window.prompt(
        `You are about to activate derived access in PRODUCTION.\n\nType the confirmation phrase exactly to proceed:\n${phrase}`
      );
      if (entered === null) return;
      void run("activate", () => api.activateDerivedAccess(headers, entered));
      return;
    }
    if (window.confirm("Activate derived access? Portal authorization will start honouring reconciled Business Partner / Client Manager grants.")) {
      void run("activate", () => api.activateDerivedAccess(headers));
    }
  }

  if (loadError) {
    return (
      <>
        <h2 className="mt-8 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Derived Access Control Centre
        </h2>
        <p className="mt-3 text-sm text-red-600">{loadError}</p>
      </>
    );
  }
  if (!status) {
    return (
      <>
        <h2 className="mt-8 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Derived Access Control Centre
        </h2>
        <p className="mt-3 text-sm text-slate-500">Loading status…</p>
      </>
    );
  }

  const tone = derivedStatusTone(status.display_state);
  const secondaryBtn =
    "rounded-md border px-3 py-2 text-sm font-medium disabled:opacity-40 border-[var(--dt-border-base)]";

  return (
    <>
      <div className="mt-8 border-t pt-7" style={{ borderColor: "var(--dt-border-base)" }}>
        <p className="text-xs font-semibold uppercase tracking-[0.16em]" style={{ color: "var(--dt-brand-red, #c92a2a)" }}>Automated access lifecycle</p>
        <h2 className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>Derived Access Control Centre</h2>
      </div>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Automatic Business Partner (BambooHR &ldquo;Reports&nbsp;To&rdquo;) and Client Manager (BambooHR Client
        Details) access. Work through the guided steps: preview, reconcile everyone, review, activate, then turn on
        automatic maintenance.
      </p>
      <HelpLink article="derived-access" about="Derived Access" />

      {status.emergency_disable_active && (
        <div className="mt-3 rounded-lg border p-3 text-sm" style={{ borderColor: "#fca5a5", background: "#fef2f2" }}>
          <strong>Emergency disable is set</strong> (<code>DERIVED_ACCESS_EMERGENCY_DISABLE</code>). Derived access is
          fully off and the Activate / automatic-maintenance actions are blocked until the environment override is
          cleared. Reconcile and Emergency rollback still work.
        </div>
      )}

      {status.view_as_active && (
        <div className="mt-3 rounded-lg border p-3 text-sm" style={{ borderColor: "#fcd34d", background: "#fffbeb" }}>
          These actions are disabled while View-As is active. Exit View-As to make changes.
        </div>
      )}

      <div className="mt-4 rounded-xl border p-5 shadow-sm" style={{ borderColor: "#f4c7ad", background: "linear-gradient(115deg, white, color-mix(in srgb, #fff7ed 55%, white))" }}>
        <div className="flex flex-wrap items-center gap-3">
          <span
            className="rounded-full px-3 py-1 text-xs font-semibold"
            style={{ background: tone.bg, color: tone.fg }}
            data-testid="derived-access-state"
          >
            {status.display_state}
          </span>
          <span className="text-xs text-slate-500">
            environment: <span className="font-mono">{status.environment}</span> · source:{" "}
            <span className="font-mono">{status.config_source}</span>
          </span>
        </div>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-xs text-slate-500">Phase</dt>
            <dd className="font-mono text-xs">{status.phase}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Reading grants</dt>
            <dd>{status.read_enabled ? "Yes" : "No"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Automatic maintenance</dt>
            <dd>{status.auto_maintenance_enabled ? "On" : "Off"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Reconcile on BambooHR sync</dt>
            <dd>{status.sync_reconcile_enabled ? "Yes" : "No"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Reconcile at login</dt>
            <dd>{status.login_reconcile_enabled ? "Yes" : "No"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Last reconcile</dt>
            <dd>{status.last_reconcile_at ? new Date(status.last_reconcile_at).toLocaleString() : "Never"}</dd>
          </div>
        </dl>
      </div>

      {canManage ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            className={secondaryBtn}
            disabled={busy !== null || !status.can_preview}
            onClick={() => run("preview", () => api.previewDerivedAccess(headers))}
          >
            {busy === "preview" ? "Previewing…" : "Preview changes"}
          </button>
          <button
            type="button"
            className={secondaryBtn}
            disabled={busy !== null || !status.can_reconcile}
            onClick={() => {
              if (window.confirm("Reconcile all users now? This creates, verifies and revokes derived grants to match BambooHR.")) {
                void run("reconcile", () => api.reconcileDerivedAccess(headers));
              }
            }}
          >
            {busy === "reconcile" ? "Reconciling…" : "Reconcile all users"}
          </button>
          <button
            type="button"
            className={primaryBtnCls}
            disabled={busy !== null || !status.can_activate}
            onClick={onActivate}
          >
            {busy === "activate" ? "Activating…" : "Activate derived access"}
          </button>
          <button
            type="button"
            className={secondaryBtn}
            disabled={busy !== null || !status.can_pause}
            onClick={() => {
              if (window.confirm("Pause derived access? Existing grants are kept but stop being used, and automatic maintenance is switched off.")) {
                void run("pause", () => api.pauseDerivedAccess(headers));
              }
            }}
          >
            {busy === "pause" ? "Pausing…" : "Pause derived access"}
          </button>
          <button
            type="button"
            className={secondaryBtn}
            disabled={busy !== null || (!status.can_enable_auto_maintenance && !status.auto_maintenance_enabled)}
            onClick={() =>
              run("auto", () => api.setDerivedAccessAutoMaintenance(headers, !status.auto_maintenance_enabled))
            }
          >
            {busy === "auto"
              ? "Saving…"
              : status.auto_maintenance_enabled
                ? "Turn off automatic maintenance"
                : "Enable automatic maintenance"}
          </button>
          <button
            type="button"
            className="rounded-md border border-red-300 px-3 py-2 text-sm font-medium text-red-700 disabled:opacity-40"
            disabled={busy !== null || !status.can_emergency_rollback}
            onClick={() => {
              if (
                window.confirm(
                  "EMERGENCY ROLLBACK: immediately pause derived access and switch automatic maintenance off. Grants and audit history are kept. Continue?"
                )
              ) {
                void run("rollback", () => api.emergencyRollbackDerivedAccess(headers));
              }
            }}
          >
            {busy === "rollback" ? "Rolling back…" : "Emergency rollback"}
          </button>
        </div>
      ) : (
        <p className="mt-3 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          You have view-only access to Derived Access. Ask a Portal Administrator for
          derived_access.manage to preview, reconcile, activate, pause or roll back.
        </p>
      )}

      {notice && <p className="mt-3 text-sm text-green-700">{notice}</p>}
      {actionError && <p className="mt-3 text-sm text-red-600">{actionError}</p>}

      {lastPreview && (
        <div className="mt-3 rounded-lg border p-4 text-sm" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}>
          <div className="font-medium">Last preview (nothing was changed)</div>
          <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-3">
            {Object.entries(lastPreview).map(([k, v]) => (
              <div key={k}>
                <dt className="text-xs text-slate-500">{k}</dt>
                <dd className="font-mono text-xs">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </>
  );
}

/**
 * Read-only browser for the platform's underlying tables (Portal
 * Administration - Data Explorer). Backed entirely by the allowlisted
 * apps/api/app/api/v1/data_explorer.py endpoints - this component never
 * decides which tables/columns are visible, it only renders whatever the
 * server-side allowlist returns; server-side enforcement (require_portal_admin,
 * GET-only routes) is the real access control, this UI is a convenience,
 * not the gate. Self-contained state so it only fetches once the Data
 * Explorer tab is actually opened, not on every /admin page load.
 */
