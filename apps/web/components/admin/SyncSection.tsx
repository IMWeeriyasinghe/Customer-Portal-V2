"use client";

import { useState } from "react";

import { api, ApiError, type AuthHeaders, type SyncRun } from "@/lib/api";

import { primaryBtnCls } from "./adminShared";
import { SyncHistoryPanel } from "./SyncHistoryPanel";
import { SyncStatusOverview } from "./SyncStatusOverview";
import { InlineLoader } from "./InlineLoader";

/**
 * Data Synchronization tab, extracted from AdminView (Phase 3c). Owns
 * the manual-trigger form state and the "last run" result card; the
 * history table underneath is SyncHistoryPanel (already server-keyset
 * paginated and left untouched by this release).
 */
export function SyncSection({
  hidden,
  headers,
  active,
  onError,
}: {
  hidden: boolean;
  headers: AuthHeaders;
  active: boolean;
  onError: (message: string | null) => void;
}) {
  const [syncDryRun, setSyncDryRun] = useState(true);
  const [syncRunning, setSyncRunning] = useState(false);
  const [lastSyncResult, setLastSyncResult] = useState<SyncRun | null>(null);
  const [syncReloadKey, setSyncReloadKey] = useState(0);

  function runSync() {
    onError(null);
    setSyncRunning(true);
    setLastSyncResult(null);
    api
      .triggerSync(headers, syncDryRun)
      .then((result) => {
        setLastSyncResult(result);
        setSyncReloadKey((k) => k + 1);
      })
      .catch((err) => onError(err instanceof ApiError ? err.message : "Sync failed"))
      .finally(() => setSyncRunning(false));
  }

  return (
    <section id="admin-sync" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-sync">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        BambooHR synchronization
      </h2>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Read-only against BambooHR. Dry run reports counts without writing. A live run is idempotent - re-running
        it never creates duplicates.
      </p>

      <SyncStatusOverview headers={headers} active={active} reloadKey={syncReloadKey} />

      <div className="mt-4 grid gap-3 rounded-xl border bg-white p-4 shadow-sm sm:grid-cols-[1fr_auto] sm:items-center" style={{ borderColor: "#eadfd8" }}>
        <label className="flex cursor-pointer items-start gap-3 rounded-lg bg-orange-50/60 p-3 text-sm">
          <input type="checkbox" checked={syncDryRun} onChange={(e) => setSyncDryRun(e.target.checked)} />
          <span><strong className="block">Dry run (no writes)</strong><span className="mt-0.5 block text-xs text-slate-500">Preview changes safely before choosing a live synchronization.</span></span>
        </label>
        <button
          type="button"
          disabled={syncRunning}
          onClick={() => {
            const message = syncDryRun
              ? "Run a read-only BambooHR dry-run sync now?"
              : "Run a LIVE BambooHR sync now? This will create/update records in the portal database.";
            if (window.confirm(message)) runSync();
          }}
          className={primaryBtnCls}
        >
          {syncRunning ? <InlineLoader label="Running synchronization…" size="xs" /> : "Run sync now"}
        </button>
      </div>

      {lastSyncResult && (
        <div
          className="mt-3 rounded-xl border p-4 text-sm shadow-sm"
          style={{
            borderColor: lastSyncResult.status === "SUCCESS" ? "var(--dt-border-base)" : "#fca5a5",
            background: lastSyncResult.status === "SUCCESS" ? "var(--dt-surface-50)" : "#fef2f2",
          }}
        >
          <div className="font-medium">
            {lastSyncResult.mode} sync {lastSyncResult.status === "SUCCESS" ? "succeeded" : "failed"}
          </div>
          {lastSyncResult.status !== "SUCCESS" && lastSyncResult.sanitized_error && (
            <div className="mt-1 text-red-800">{lastSyncResult.sanitized_error}</div>
          )}
          {Object.keys(lastSyncResult.step_results ?? {}).length > 0 && (
            <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
              {Object.entries(lastSyncResult.step_results).map(([stage, counts]) => (
                <div key={stage} className="min-w-0">
                  <dt className="text-xs text-slate-500">{stage}</dt>
                  <dd className="font-mono text-xs break-all whitespace-pre-wrap">
                    {JSON.stringify(counts, null, 1)}
                  </dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      )}

      <SyncHistoryPanel headers={headers} active={active} reloadKey={syncReloadKey} />
    </section>
  );
}
