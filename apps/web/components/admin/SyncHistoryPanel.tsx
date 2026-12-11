"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, type AuthHeaders, type SyncRun } from "@/lib/api";
import { formatTimestamp } from "@/lib/datetime";

import { SkeletonTableRows } from "../ui/Skeleton";
import { SyncStatusBadge } from "./adminShared";

const PAGE_SIZE = 25;

const SOURCE_LABEL: Record<string, string> = { scheduled: "Scheduled", manual: "Manual" };
const MODE_LABEL: Record<string, string> = { LIVE: "Live", DRY_RUN: "Dry Run" };
const label = (m: Record<string, string>, v: string | null | undefined) => (v ? m[v] ?? v : "—");

function duration(started: string, completed: string | null): string {
  if (!completed) return "—";
  const ms = new Date(completed).getTime() - new Date(started).getTime();
  if (!Number.isFinite(ms) || ms < 0) return "—";
  const s = Math.round(ms / 1000);
  const m = Math.floor(s / 60);
  return m > 0 ? `${m}m ${s % 60}s` : `${s}s`;
}

/**
 * BambooHR sync run history with genuine SERVER-SIDE keyset pagination
 * (GET /admin/sync-runs?cursor=…&limit=…, ordered started_at DESC, id DESC).
 * Never slices a full list client-side. Prev walks a cursor stack; a status
 * filter change resets to page 1. Loading / empty / error+retry states.
 */
export function SyncHistoryPanel({
  headers,
  active,
  reloadKey,
}: {
  headers: AuthHeaders;
  active: boolean;
  /** Bump to force a reload (e.g. after "Run sync now"). */
  reloadKey: number;
}) {
  const [rows, setRows] = useState<SyncRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [modeFilter, setModeFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const cursorStack = useRef<(string | null)[]>([null]); // cursor used for each page

  const fetchPage = useCallback(
    async (cursor: string | null, status: string, mode: string, source: string) => {
      if (!headers) return;
      setLoading(true);
      setError(null);
      try {
        const res = await api.listSyncRunsPaged(headers, {
          cursor,
          limit: PAGE_SIZE,
          status: status || undefined,
          mode: mode || undefined,
          source: source || undefined,
        });
        setRows(res.items);
        setNextCursor(res.nextCursor);
      } catch (e) {
        setError(e instanceof ApiError ? e.message : "Could not load sync runs");
      } finally {
        setLoading(false);
      }
    },
    [headers],
  );

  // Load / reload page 1 when the panel becomes active, the filter changes,
  // or the parent asks for a reload.
  useEffect(() => {
    if (!active) return;
    cursorStack.current = [null];
    setPageIndex(0);
    void fetchPage(null, statusFilter, modeFilter, sourceFilter);
  }, [active, statusFilter, modeFilter, sourceFilter, reloadKey, fetchPage]);

  const goNext = () => {
    if (!nextCursor) return;
    cursorStack.current = [...cursorStack.current.slice(0, pageIndex + 1), nextCursor];
    setPageIndex((i) => i + 1);
    void fetchPage(nextCursor, statusFilter, modeFilter, sourceFilter);
  };
  const goPrev = () => {
    if (pageIndex === 0) return;
    const target = cursorStack.current[pageIndex - 1] ?? null;
    setPageIndex((i) => i - 1);
    void fetchPage(target, statusFilter, modeFilter, sourceFilter);
  };

  return (
    <div className="mt-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <label className="text-xs font-medium" htmlFor="sync-status-filter">
          Status
        </label>
        <select
          id="sync-status-filter"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="h-8 rounded-md border px-2 text-sm"
        >
          <option value="">All</option>
          <option value="SUCCESS">Success</option>
          <option value="FAILED">Failed</option>
          <option value="RUNNING">Running</option>
        </select>
        <label className="ml-2 text-xs font-medium" htmlFor="sync-mode-filter">Mode</label>
        <select id="sync-mode-filter" value={modeFilter} onChange={(e) => setModeFilter(e.target.value)} className="h-8 rounded-md border px-2 text-sm"><option value="">All</option><option value="LIVE">Live</option><option value="DRY_RUN">Dry run</option></select>
        <label className="ml-2 text-xs font-medium" htmlFor="sync-source-filter">Source</label>
        <select id="sync-source-filter" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} className="h-8 rounded-md border px-2 text-sm"><option value="">All</option><option value="scheduled">Scheduled</option><option value="manual">Manual</option></select>
        <span className="ml-auto text-xs text-[var(--dt-text-secondary)]">
          Page {pageIndex + 1}
          {rows.length > 0 ? ` · ${rows.length} row${rows.length === 1 ? "" : "s"}` : ""}
        </span>
      </div>

      <div className="overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
              <th className="p-2">Started</th>
              <th className="p-2">Completed</th>
              <th className="p-2">Duration</th>
              <th className="p-2">Source</th>
              <th className="p-2">Mode</th>
              <th className="p-2">Status</th>
              <th className="p-2">Run ID</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <SkeletonTableRows columns={7} rows={6} />
            ) : error ? (
              <tr>
                <td colSpan={7} className="p-3 text-sm">
                  <span className="text-[var(--dt-danger,#bf1e2e)]">{error}</span>{" "}
                  <button type="button" onClick={() => fetchPage(cursorStack.current[pageIndex] ?? null, statusFilter, modeFilter, sourceFilter)} className="underline">
                    Retry
                  </button>
                </td>
              </tr>
            ) : rows.length === 0 ? (
              <tr>
                <td colSpan={7} className="p-3 text-sm text-[var(--dt-text-muted)]">
                  No sync runs match this filter.
                </td>
              </tr>
            ) : (
              rows.map((run) => (
                <tr key={run.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                  <td className="whitespace-nowrap p-2">{formatTimestamp(run.started_at)}</td>
                  <td className="whitespace-nowrap p-2">{run.completed_at ? formatTimestamp(run.completed_at) : "—"}</td>
                  <td className="p-2">{duration(run.started_at, run.completed_at)}</td>
                  <td className="p-2">{label(SOURCE_LABEL, run.source)}</td>
                  <td className="p-2">{label(MODE_LABEL, run.mode)}</td>
                  <td className="p-2">
                    <SyncStatusBadge status={run.status} />
                    {run.status === "FAILED" && (run.error_summary || run.sanitized_error) ? (
                      <span className="mt-0.5 block max-w-[18rem] text-xs text-red-800" data-testid="sync-run-error">
                        {run.error_summary || run.sanitized_error}
                      </span>
                    ) : null}
                    {run.status === "FAILED" && run.error_detail ? (
                      <details className="mt-0.5 max-w-[18rem] text-xs text-[var(--dt-text-muted)]">
                        <summary className="cursor-pointer">Technical detail (redacted)</summary>
                        <span className="block break-words font-mono">{run.error_detail}</span>
                      </details>
                    ) : null}
                  </td>
                  <td className="p-2 font-mono text-xs" title={run.id}>{run.id.slice(0, 8)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="mt-2 flex items-center gap-2">
        <button
          type="button"
          onClick={goPrev}
          disabled={pageIndex === 0 || loading}
          className="rounded-md border px-3 py-1 text-xs disabled:opacity-40"
        >
          ← Previous
        </button>
        <button
          type="button"
          onClick={goNext}
          disabled={!nextCursor || loading}
          className="rounded-md border px-3 py-1 text-xs disabled:opacity-40"
        >
          Next →
        </button>
      </div>
    </div>
  );
}
