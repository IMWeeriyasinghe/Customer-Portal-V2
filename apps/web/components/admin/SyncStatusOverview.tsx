"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, type AuthHeaders, type SyncRunSummary, type SyncStatus } from "@/lib/api";
import { formatTimestamp } from "@/lib/datetime";

import { SyncStatusBadge } from "./adminShared";

/** Modest background refresh of the overview - never per second. */
export const SYNC_STATUS_REFRESH_MS = 60_000;
/** After the countdown reaches zero, re-check with backoff until the server reports the next slot. */
export const ZERO_REFETCH_BACKOFF_MS = [5_000, 15_000, 30_000, 60_000];

const MODE_LABEL: Record<string, string> = { LIVE: "Live", DRY_RUN: "Dry run" };
const SOURCE_LABEL: Record<string, string> = { scheduled: "Scheduled", manual: "Manual" };

function utcClock(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")} UTC`;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds) || seconds < 0) return "—";
  const s = Math.round(seconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h > 0) return `${h}h ${m}m ${String(sec).padStart(2, "0")}s`;
  if (m > 0) return `${m}m ${String(sec).padStart(2, "0")}s`;
  return `${sec}s`;
}

function When({ iso }: { iso: string | null | undefined }) {
  if (!iso) return <span>—</span>;
  return (
    <span title={new Date(iso).toISOString()}>
      {formatTimestamp(iso)} <span className="text-xs text-[var(--dt-text-muted)]">({utcClock(iso)})</span>
    </span>
  );
}

function RunLine({ run, empty }: { run: SyncRunSummary | null; empty: string }) {
  if (!run) return <p className="text-sm text-[var(--dt-text-muted)]">{empty}</p>;
  return (
    <div className="text-sm">
      <div className="whitespace-nowrap">
        <When iso={run.completed_at ?? run.started_at} />
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[var(--dt-text-secondary)]">
        <SyncStatusBadge status={run.status} />
        <span>{MODE_LABEL[run.mode] ?? run.mode}</span>
        <span>· {SOURCE_LABEL[run.source] ?? run.source}</span>
        {run.duration_seconds !== null && <span>· {formatDuration(run.duration_seconds)}</span>}
      </div>
      {run.error_preview ? <p className="mt-1 break-words text-xs text-red-800">{run.error_preview}</p> : null}
    </div>
  );
}

function Card({ title, children, testId }: { title: string; children: React.ReactNode; testId?: string }) {
  return (
    <div
      className="rounded-xl border bg-white p-4 shadow-sm"
      style={{ borderColor: "var(--dt-border-base)" }}
      data-testid={testId}
    >
      <h3 className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
        {title}
      </h3>
      <div className="mt-2">{children}</div>
    </div>
  );
}

const BANNER: Record<string, { cls: string; title: string }> = {
  running: { cls: "border-sky-300 bg-sky-50 text-sky-900", title: "Synchronisation running now" },
  failed: { cls: "border-red-300 bg-red-50 text-red-900", title: "The last synchronisation failed" },
  delayed: { cls: "border-amber-300 bg-amber-50 text-amber-900", title: "Scheduled synchronisation is delayed" },
  paused: { cls: "border-slate-300 bg-slate-50 text-slate-800", title: "Automatic synchronisation paused" },
  not_configured: {
    cls: "border-slate-300 bg-slate-50 text-slate-800",
    title: "Automatic synchronisation is on but BambooHR is not configured on this server",
  },
  ok: { cls: "border-emerald-300 bg-emerald-50 text-emerald-900", title: "Automatic synchronisation is on schedule" },
};

/**
 * Data Synchronisation overview (v2.29.0, CP-01), above the run history.
 * Fetches GET /admin/sync-status on activation, every 60 s, after a manual
 * run (reloadKey) and - with backoff - once the countdown reaches zero.
 * The countdown itself ticks every second purely client-side, corrected for
 * browser clock skew by the server's own `now`.
 */
export function SyncStatusOverview({
  headers,
  active,
  reloadKey,
}: {
  headers: AuthHeaders;
  active: boolean;
  reloadKey: number;
}) {
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [clientNow, setClientNow] = useState(() => Date.now());
  const [offsetMs, setOffsetMs] = useState(0); // server clock - browser clock
  const zeroAttempt = useRef(0);
  const nextZeroRefetchAt = useRef(0);
  const inFlight = useRef(false);

  const load = useCallback(async () => {
    if (!headers || inFlight.current) return;
    inFlight.current = true;
    try {
      const res = await api.getSyncStatus(headers);
      const serverNow = new Date(res.now).getTime();
      if (Number.isFinite(serverNow)) setOffsetMs(serverNow - Date.now());
      setStatus(res);
      setError(null);
      setClientNow(Date.now());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Schedule unavailable");
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }, [headers]);

  useEffect(() => {
    if (!active) return;
    void load();
    const id = window.setInterval(() => void load(), SYNC_STATUS_REFRESH_MS);
    return () => window.clearInterval(id);
  }, [active, reloadKey, load]);

  // A new future next_run_at resets the zero-countdown backoff.
  const nextRunMs = status?.next_run_at ? new Date(status.next_run_at).getTime() : null;
  useEffect(() => {
    zeroAttempt.current = 0;
    nextZeroRefetchAt.current = 0;
  }, [nextRunMs]);

  // 1-second client-side tick (no network).
  useEffect(() => {
    if (!active || nextRunMs === null) return;
    const id = window.setInterval(() => setClientNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [active, nextRunMs]);

  const serverNowMs = clientNow + offsetMs;
  const remainingMs = nextRunMs !== null ? nextRunMs - serverNowMs : null;

  useEffect(() => {
    if (!active || remainingMs === null || remainingMs > 0) return;
    const now = Date.now();
    if (now < nextZeroRefetchAt.current) return;
    const delay = ZERO_REFETCH_BACKOFF_MS[Math.min(zeroAttempt.current, ZERO_REFETCH_BACKOFF_MS.length - 1)];
    zeroAttempt.current += 1;
    nextZeroRefetchAt.current = now + delay;
    void load();
  }, [active, remainingMs, load]);

  if (loading && !status) {
    return (
      <div className="mt-4 rounded-xl border bg-white p-4 text-sm text-[var(--dt-text-muted)]" aria-busy="true">
        Loading synchronisation schedule…
      </div>
    );
  }

  if (!status) {
    return (
      <div className="mt-4 rounded-xl border p-4 text-sm" role="status" style={{ borderColor: "var(--dt-border-base)" }}>
        <strong>Schedule unavailable</strong>
        <span className="ml-2 text-[var(--dt-text-muted)]">{error}</span>{" "}
        <button type="button" className="underline" onClick={() => void load()}>
          Retry
        </button>
      </div>
    );
  }

  const banner = BANNER[status.state] ?? BANNER.ok;
  const paused = !status.scheduler_enabled;
  let countdown: string;
  if (status.next_run_at === null) countdown = "Not scheduled";
  else if (remainingMs !== null && remainingMs <= 0) countdown = "Due now - checking…";
  else countdown = `in ${formatDuration((remainingMs ?? 0) / 1000)}`;

  return (
    <div className="mt-4" data-testid="sync-status-overview">
      <div className={`rounded-xl border p-4 ${banner.cls}`} role="status" data-state={status.state}>
        <div className="font-semibold">{banner.title}</div>
        <div className="mt-1 text-sm">
          {status.state === "running" && status.current_run?.started_at ? (
            <>Started <When iso={status.current_run.started_at} />. </>
          ) : null}
          {status.state === "delayed" && status.previous_scheduled_at ? (
            <>
              The run due at <When iso={status.previous_scheduled_at} /> has not started (
              {status.delayed_grace_minutes}-minute grace). Check the run history and the API logs.
            </>
          ) : null}
          {status.state === "failed" && status.last_failure?.error_preview ? <>{status.last_failure.error_preview}</> : null}
        </div>
        {error ? <div className="mt-1 text-xs">Could not refresh: {error}. Showing the last known status.</div> : null}
      </div>

      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Card title="Automatic schedule" testId="sync-schedule">
          <p className="text-sm font-medium">{status.schedule_description}</p>
          <p className="mt-1 text-xs text-[var(--dt-text-secondary)]">
            {paused
              ? `Configured slots when enabled: ${status.effective_schedule_description}.`
              : status.scheduler_status === "not_configured"
                ? "Scheduler on, but BambooHR credentials are missing - automatic runs are skipped."
                : `Automatic runs are ${status.scheduled_mode === "LIVE" ? "live (they update portal data)" : "dry runs (no data is written)"}.`}
          </p>
          {status.config_fallback ? (
            <p className="mt-1 text-xs text-amber-800">
              The configured schedule is invalid; the safe default is in use.
            </p>
          ) : null}
          <p className="mt-1 text-xs text-[var(--dt-text-muted)]">Fixed UTC times; a manual run never moves them.</p>
        </Card>

        <Card title="Next refresh" testId="sync-next">
          {status.next_run_at ? (
            <>
              <p className="text-sm font-medium">
                <When iso={status.next_run_at} />
              </p>
              <p className="mt-1 font-mono text-lg" aria-live="off" data-testid="sync-countdown">
                {countdown}
              </p>
            </>
          ) : (
            <p className="text-sm font-medium" data-testid="sync-countdown">
              Next refresh: Not scheduled
            </p>
          )}
        </Card>

        <Card title="Last successful data refresh" testId="sync-last-success">
          <RunLine run={status.last_successful_refresh} empty="No successful live sync recorded yet." />
          <p className="mt-1 text-xs text-[var(--dt-text-muted)]">Live runs only - a dry run never changes data.</p>
        </Card>

        <Card title="Currently running" testId="sync-running">
          {status.running ? (
            <p className="text-sm">
              Yes
              {status.current_run ? (
                <>
                  {" "}- {MODE_LABEL[status.current_run.mode] ?? status.current_run.mode},{" "}
                  {SOURCE_LABEL[status.current_run.source] ?? status.current_run.source}, started{" "}
                  <When iso={status.current_run.started_at} />
                </>
              ) : status.lock_acquired_at ? (
                <>
                  {" "}- {status.lock_holder ?? "a"} run holds the sync lock since <When iso={status.lock_acquired_at} />
                </>
              ) : null}
            </p>
          ) : (
            <p className="text-sm">No</p>
          )}
        </Card>

        <Card title="Last attempted sync" testId="sync-last-attempt">
          <RunLine run={status.last_attempt} empty="No sync runs recorded yet." />
          <p className="mt-1 text-xs text-[var(--dt-text-secondary)]">
            Last outcome: {status.last_outcome ? <SyncStatusBadge status={status.last_outcome} /> : "—"} · Last duration:{" "}
            {formatDuration(status.last_duration_seconds)}
          </p>
        </Card>

        <Card title="Last dry run" testId="sync-last-dry">
          <RunLine run={status.last_dry_run} empty="No dry runs recorded." />
        </Card>

        <Card title="Last failed sync" testId="sync-last-failure">
          <RunLine run={status.last_failure} empty="No failed syncs recorded." />
        </Card>
      </div>
      <p className="mt-2 text-xs text-[var(--dt-text-muted)]">
        Times are shown in your local time zone with UTC in brackets. Status refreshes every minute.
      </p>
    </div>
  );
}
