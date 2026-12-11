"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";

import { api, ApiError, type AuthHeaders, type SyncRunSummary, type SyncStatus } from "@/lib/api";
import { formatDateOnly, formatTimestamp } from "@/lib/datetime";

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

/** Local wall-clock "2:05 pm" - the hero metrics' large figure. */
function localClock(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const h = d.getHours() % 12 || 12;
  return `${h}:${String(d.getMinutes()).padStart(2, "0")} ${d.getHours() < 12 ? "am" : "pm"}`;
}

/** "Today" / "Yesterday" / "03 Sep 2026", relative to the (server-corrected) now. */
function localDay(iso: string, nowMs: number): string {
  const d = new Date(iso);
  const today = new Date(nowMs);
  const dayKey = (x: Date) => `${x.getFullYear()}-${x.getMonth()}-${x.getDate()}`;
  if (dayKey(d) === dayKey(today)) return "Today";
  const yesterday = new Date(nowMs - 86_400_000);
  if (dayKey(d) === dayKey(yesterday)) return "Yesterday";
  const tomorrow = new Date(nowMs + 86_400_000);
  if (dayKey(d) === dayKey(tomorrow)) return "Tomorrow";
  return formatDateOnly(d);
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

/** Coarse, non-chatty phrasing for the screen-reader live region (changes at most once a minute). */
function coarseRemaining(ms: number): string {
  const minutes = Math.ceil(ms / 60_000);
  if (minutes <= 1) return "less than a minute";
  if (minutes < 60) return `${minutes} minutes`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return `${hours} hour${hours === 1 ? "" : "s"}${rest ? ` ${rest} minutes` : ""}`;
}

function When({ iso }: { iso: string | null | undefined }) {
  if (!iso) return <span>—</span>;
  return (
    <span title={new Date(iso).toISOString()}>
      {formatTimestamp(iso)} <span className="text-[var(--dt-text-muted)]">({utcClock(iso)})</span>
    </span>
  );
}

function runMeta(run: SyncRunSummary): string {
  return `${MODE_LABEL[run.mode] ?? run.mode} · ${SOURCE_LABEL[run.source] ?? run.source}`;
}

/** Current state - one status, shown once. Historical outcomes live in Diagnostics. */
const STATE: Record<string, { label: string; cls: string }> = {
  ok: { label: "On schedule", cls: "border-emerald-300 bg-emerald-50 text-emerald-900" },
  running: { label: "Running now", cls: "border-sky-300 bg-sky-50 text-sky-900" },
  failed: { label: "Last run failed", cls: "border-red-300 bg-red-50 text-red-900" },
  delayed: { label: "Delayed", cls: "border-amber-300 bg-amber-50 text-amber-900" },
  paused: { label: "Paused", cls: "border-slate-300 bg-slate-100 text-slate-800" },
  not_configured: { label: "Not configured", cls: "border-slate-300 bg-slate-100 text-slate-800" },
};

function Hero({ label, children, sub, testId }: { label: string; children: React.ReactNode; sub?: React.ReactNode; testId: string }) {
  return (
    <div className="min-w-0" data-testid={testId}>
      <div className="text-xs font-medium uppercase tracking-wide text-[var(--dt-text-muted)]">{label}</div>
      <div className="mt-1 text-2xl font-semibold leading-tight text-[var(--dt-text-primary)] sm:text-[1.65rem]">{children}</div>
      {sub ? <div className="mt-1 text-xs text-[var(--dt-text-secondary)]">{sub}</div> : null}
    </div>
  );
}

function Metric({ label, children, testId }: { label: string; children: React.ReactNode; testId: string }) {
  return (
    <div className="min-w-0" data-testid={testId}>
      <dt className="text-[11px] font-medium uppercase tracking-wide text-[var(--dt-text-muted)]">{label}</dt>
      <dd className="mt-0.5 flex flex-wrap items-center gap-1.5 text-sm text-[var(--dt-text-primary)]">{children}</dd>
    </div>
  );
}

function DiagRow({ label, run, empty, testId, note }: { label: string; run: SyncRunSummary | null; empty: string; testId: string; note?: string }) {
  return (
    <div className="grid gap-1 py-2 sm:grid-cols-[11rem_1fr]" data-testid={testId}>
      <dt className="text-xs font-medium text-[var(--dt-text-muted)]">{label}</dt>
      <dd className="min-w-0 text-xs">
        {run ? (
          <>
            <span className="whitespace-nowrap">
              <When iso={run.completed_at ?? run.started_at} />
            </span>
            <span className="ml-2 inline-flex flex-wrap items-center gap-1.5 text-[var(--dt-text-secondary)]">
              <SyncStatusBadge status={run.status} /> {runMeta(run)}
              {run.duration_seconds !== null ? ` · ${formatDuration(run.duration_seconds)}` : ""}
            </span>
            {run.error_preview ? <span className="mt-0.5 block break-words text-red-800">{run.error_preview}</span> : null}
            {note ? <span className="mt-0.5 block text-[var(--dt-text-muted)]">{note}</span> : null}
          </>
        ) : (
          <span className="text-[var(--dt-text-muted)]">{empty}</span>
        )}
      </dd>
    </div>
  );
}

/**
 * Data Synchronisation overview (v2.29.0, CP-01; compact redesign v2.30.0),
 * above the run history. Fetches GET /admin/sync-status on activation, every
 * 60 s, after a manual run (reloadKey) and - with backoff - once the countdown
 * reaches zero. The countdown ticks every second purely client-side, corrected
 * for browser clock skew by the server's own `now`. Every value (frequency,
 * paused state, next slot) comes from the server's configuration - nothing is
 * hardcoded per environment. Error text is the server's display-safe summary.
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
  const [diagOpen, setDiagOpen] = useState<boolean | null>(null); // null = follow the state default
  const zeroAttempt = useRef(0);
  const nextZeroRefetchAt = useRef(0);
  const inFlight = useRef(false);
  const diagId = useId();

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

  const paused = !status.scheduler_enabled;
  const notConfigured = status.scheduler_status === "not_configured";
  const stateInfo = STATE[status.state] ?? STATE.ok;
  const activeProblem = status.state === "failed" || status.state === "delayed";
  const diagnosticsOpen = diagOpen ?? activeProblem;
  const frequency = status.refresh_frequency ?? status.effective_schedule_description;

  // Countdown + cycle progress (previous slot -> next slot), server-corrected.
  let countdown = "Not scheduled";
  let progress: number | null = null;
  if (nextRunMs !== null && remainingMs !== null) {
    countdown = remainingMs <= 0 ? "Due now - checking…" : formatDuration(remainingMs / 1000);
    const prevMs = status.previous_scheduled_at ? new Date(status.previous_scheduled_at).getTime() : null;
    if (prevMs !== null && nextRunMs > prevMs) {
      progress = Math.min(100, Math.max(0, ((serverNowMs - prevMs) / (nextRunMs - prevMs)) * 100));
    }
  }
  const srRemaining =
    remainingMs === null ? "" : remainingMs <= 0 ? "Next refresh is due now." : `Next refresh in ${coarseRemaining(remainingMs)}.`;

  const success = status.last_successful_refresh;
  const lastRun = status.last_completed;
  const failure = status.last_failure;
  const failureIsHistorical =
    failure !== null && status.state !== "failed" && lastRun !== null && lastRun.status !== "FAILED";

  let detail: React.ReactNode = null;
  if (status.state === "running") {
    const since = status.current_run?.started_at ?? status.lock_acquired_at;
    detail = (
      <>
        {status.current_run ? `${runMeta(status.current_run)} run` : `${status.lock_holder ?? "A"} run`} in progress
        {since ? (
          <>
            {" "}since <When iso={since} />
          </>
        ) : null}
        .
      </>
    );
  } else if (status.state === "failed") {
    detail = failure?.error_preview ? <>{failure.error_preview}.</> : <>See Diagnostics below.</>;
  } else if (status.state === "delayed" && status.previous_scheduled_at) {
    detail = (
      <>
        The run due at <When iso={status.previous_scheduled_at} /> has not started ({status.delayed_grace_minutes}-minute
        grace). Check the run history and the API logs.
      </>
    );
  } else if (notConfigured) {
    detail = <>Scheduler on, but BambooHR credentials are missing - automatic runs are skipped.</>;
  }

  return (
    <section
      className="mt-4 rounded-xl border bg-white p-4 shadow-sm"
      style={{ borderColor: "var(--dt-border-base)" }}
      data-testid="sync-status-overview"
      aria-label="Automatic synchronisation status"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-[var(--dt-text-primary)]">
          {paused ? "Automatic synchronisation paused" : "Automatic synchronisation"}
        </h3>
        <span
          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${stateInfo.cls}`}
          role="status"
          data-state={status.state}
          data-testid="sync-state"
        >
          {stateInfo.label}
        </span>
      </div>
      {detail ? (
        <p className="mt-1 text-sm text-[var(--dt-text-secondary)]" data-testid="sync-state-detail">
          {detail}
        </p>
      ) : null}
      {status.config_fallback ? (
        <p className="mt-1 text-xs text-amber-800">The configured schedule is invalid; the safe default is in use.</p>
      ) : null}
      {error ? <p className="mt-1 text-xs">Could not refresh: {error}. Showing the last known status.</p> : null}

      <div className="mt-3 grid gap-4 sm:grid-cols-3">
        <Hero
          label="Refresh frequency"
          testId="sync-schedule"
          sub={
            paused
              ? "Automatic synchronisation paused"
              : status.scheduled_mode === "LIVE"
                ? "Live runs · fixed UTC slots"
                : "Dry runs (no data written) · fixed UTC slots"
          }
        >
          {paused ? "Paused" : frequency}
        </Hero>
        <Hero
          label="Last successful refresh"
          testId="sync-last-success"
          sub={success?.completed_at ? `${localDay(success.completed_at, serverNowMs)} · ${utcClock(success.completed_at)}` : "Live runs only"}
        >
          {success?.completed_at ? (
            <span title={new Date(success.completed_at).toISOString()}>{localClock(success.completed_at)}</span>
          ) : (
            <span className="text-lg text-[var(--dt-text-muted)]">None yet</span>
          )}
        </Hero>
        <Hero
          label="Next refresh"
          testId="sync-next"
          sub={
            status.next_run_at ? (
              <>
                {localDay(status.next_run_at, serverNowMs)} {localClock(status.next_run_at)} · {utcClock(status.next_run_at)}
              </>
            ) : paused ? (
              "Next refresh: Not scheduled"
            ) : (
              "No automatic run scheduled"
            )
          }
        >
          <span className={nextRunMs !== null ? "font-mono tabular-nums" : ""} aria-live="off" data-testid="sync-countdown">
            {countdown}
          </span>
          {srRemaining ? (
            <span className="sr-only" aria-live="polite" aria-atomic="true" data-testid="sync-countdown-sr">
              {srRemaining}
            </span>
          ) : null}
          {progress !== null ? (
            <div
              className="mt-2 h-1 w-full overflow-hidden rounded-full bg-slate-100"
              role="progressbar"
              aria-label="Progress through the current refresh cycle"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(progress)}
              data-testid="sync-cycle-progress"
            >
              <div className="h-full rounded-full bg-[var(--dt-brand-500,#f26a21)]" style={{ width: `${progress}%` }} />
            </div>
          ) : null}
        </Hero>
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-3 border-t pt-3 lg:grid-cols-4" style={{ borderColor: "var(--dt-border-base)" }}>
        <Metric label="Last run" testId="sync-last-run">
          {lastRun ? (
            <>
              <SyncStatusBadge status={lastRun.status} />
              <span className="text-xs text-[var(--dt-text-secondary)]">{runMeta(lastRun)}</span>
            </>
          ) : (
            "—"
          )}
        </Metric>
        <Metric label="Last run duration" testId="sync-last-duration">
          {formatDuration(status.last_duration_seconds)}
        </Metric>
        <Metric label="Current activity" testId="sync-running">
          {status.running ? "Running" : "Idle"}
        </Metric>
        <Metric label="Health" testId="sync-health">
          {status.state === "failed"
            ? "Failing"
            : status.state === "delayed"
              ? "Delayed"
              : status.state === "running"
                ? "Running"
                : paused || notConfigured
                  ? "Not running automatically"
                  : "Healthy"}
        </Metric>
      </dl>

      <div className="mt-3 border-t pt-2" style={{ borderColor: "var(--dt-border-base)" }}>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="inline-flex items-center gap-1 rounded-md py-1 text-left text-sm font-medium text-[var(--dt-text-primary)] focus-visible:outline focus-visible:outline-2"
            aria-expanded={diagnosticsOpen}
            aria-controls={diagId}
            onClick={() => setDiagOpen(!diagnosticsOpen)}
            data-testid="sync-diagnostics-toggle"
          >
            Diagnostics
          </button>
          <span aria-hidden="true" className="text-xs text-[var(--dt-text-muted)]">
            {diagnosticsOpen ? "▴" : "▾"}
          </span>
          {failureIsHistorical ? (
            <span className="text-xs text-[var(--dt-text-muted)]" data-testid="sync-historical-note">
              Earlier failure since resolved
            </span>
          ) : null}
        </div>
        <div id={diagId} hidden={!diagnosticsOpen} data-testid="sync-diagnostics">
          <dl className="divide-y divide-slate-100">
            <DiagRow label="Last attempted" run={status.last_attempt} empty="No sync runs recorded yet." testId="sync-last-attempt" />
            <DiagRow label="Last dry run" run={status.last_dry_run} empty="No dry runs recorded." testId="sync-last-dry" />
            <DiagRow
              label="Last failed"
              run={failure}
              empty="No failed syncs recorded."
              testId="sync-last-failure"
              note={failureIsHistorical ? "Historical - later runs completed successfully." : undefined}
            />
            <div className="grid gap-1 py-2 sm:grid-cols-[11rem_1fr]">
              <dt className="text-xs font-medium text-[var(--dt-text-muted)]">Configured schedule</dt>
              <dd className="text-xs">
                {status.effective_schedule_description}
                {paused ? " (when enabled)" : ""}. A manual run never moves these times.
              </dd>
            </div>
          </dl>
        </div>
      </div>
      <p className="mt-1 text-[11px] text-[var(--dt-text-muted)]">
        Local time with UTC alongside. Status refreshes every minute.
      </p>
    </section>
  );
}
