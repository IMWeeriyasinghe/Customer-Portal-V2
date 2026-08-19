"use client";

import { useEffect, useMemo, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type Me, type RecentRequestRow, type TeamBalanceRow } from "@/lib/api";
import {
  buildDonuts,
  colorForType,
  computeKpis,
  defaultRecentRequestsView,
  downloadCsv,
  requestsToCsv,
  STATUS_FILTER_OPTIONS,
  teamBalancesToCsv,
  toHours,
  totalBalanceHours,
} from "@/lib/leaveDashboardMath";
import { AuthErrorState } from "./AuthErrorState";
import { EmployeeAvatar } from "./ui/EmployeeAvatar";
import { BenchBadge, LeaveStatusBadge } from "./ui/Badge";
import { EmptyState, ErrorState } from "./ui/EmptyState";
import { Pagination } from "./ui/Pagination";
import { SkeletonBlock } from "./ui/Skeleton";

type TeamSortBy = "name" | "client" | "total";
type ReqSortBy = "name" | "client" | "type" | "start" | "end" | "duration" | "status";
type SortDir = "asc" | "desc";

const PAGE_SIZE_OPTIONS = [10, 25, 50, 100];

/**
 * The real Leave Management Dashboard (docs/CORE_UI_PARITY.md "Leave"),
 * replacing the earlier dropdown-first single-employee view. Reproduces
 * legacy's dt.leave.js structure: KPI row, a Team Balances table with a
 * donut-chart drill-down, and a Recent Requests table that shows data for
 * every visible employee immediately - never gated behind a selection.
 * Two bulk endpoints (GET /leave/team-balances, GET /leave/recent-requests)
 * back the whole page - no per-employee requests.
 */
export function LeaveView() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();

  const [me, setMe] = useState<Me | null>(null);
  const [teamRows, setTeamRows] = useState<TeamBalanceRow[]>([]);
  const [requests, setRequests] = useState<RecentRequestRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (authLoading || !headers) {
      if (!authLoading) setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setAuthError(null);
    Promise.all([api.getMe(headers), api.getTeamBalances(headers), api.getRecentRequests(headers)])
      .then(([meResult, balances, reqs]) => {
        if (cancelled) return;
        setMe(meResult);
        setTeamRows(balances);
        setRequests(reqs);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) setAuthError(err);
        else setError(err instanceof ApiError ? err.message : "Could not load the leave dashboard");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [headers, authLoading, reloadKey]);

  const isAdmin = me?.is_portal_admin ?? false;
  const clientNames = useMemo(
    () => Array.from(new Set([...teamRows.map((r) => r.client_name), ...requests.map((r) => r.client_name)].filter((c): c is string => !!c))).sort(),
    [teamRows, requests]
  );
  const showClientContext = isAdmin || clientNames.length > 1;

  const kpis = useMemo(() => computeKpis(requests, teamRows), [requests, teamRows]);

  if (authLoading) {
    return <div className="mx-auto max-w-[1600px] px-4 py-10 sm:px-6 lg:px-8" />;
  }
  if (authError) {
    return (
      <AuthErrorState
        errorCode={authError.errorCode}
        message={authError.message}
        mode={mode}
        onSignOutDev={mode === "dev" ? () => selectDevIdentity(null) : undefined}
      />
    );
  }

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Leave Management Dashboard
          </h1>
          <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
            Leave balances and request history for the team assigned to you. Read-only.
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setReloadKey((k) => k + 1)}
            className="rounded-md border px-3 py-1.5 text-sm font-medium"
            style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
          >
            ↻ Refresh
          </button>
          <button
            type="button"
            disabled={requests.length === 0}
            onClick={() => downloadCsv(`leave_mi_dashboard_${new Date().toISOString().slice(0, 10)}.csv`, requestsToCsv(requests))}
            className="rounded-md px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40"
            style={{ background: "var(--dt-brand-red)" }}
          >
            ⬇ Export Report
          </button>
        </div>
      </div>

      {loading ? (
        <div className="mt-6 space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <SkeletonBlock key={i} className="h-20 w-full" />
            ))}
          </div>
          <SkeletonBlock className="h-96 w-full" />
          <SkeletonBlock className="h-96 w-full" />
        </div>
      ) : error ? (
        <div className="mt-6">
          <ErrorState message={error} onRetry={() => setReloadKey((k) => k + 1)} />
        </div>
      ) : (
        <>
          <KpiRow kpis={kpis} />
          <TeamBalancesSection rows={teamRows} showClientContext={showClientContext} />
          <RecentRequestsSection rows={requests} showClientContext={showClientContext} />
        </>
      )}
    </div>
  );
}

// ---------------- KPIs ----------------

function KpiRow({ kpis }: { kpis: ReturnType<typeof computeKpis> }) {
  return (
    <div className="mt-6 space-y-3">
      <KpiGroup label="Right now">
        <KpiCard value={kpis.pendingCount} label="Pending Requests" sub="Awaiting approval" accent="#ffc107" />
        <KpiCard value={kpis.onLeaveToday} label="On Leave Today" sub="Active approved" accent="#0dcaf0" />
        <KpiCard value={kpis.negativeBalance} label="Negative Balance" sub="Team members overdrawn" accent="#dc3545" />
        <KpiCard value={kpis.activeTeamMembers} label="Active Team Members" sub="With leave records" />
      </KpiGroup>
      <KpiGroup label="Upcoming">
        <KpiCard value={kpis.upcoming30} label="Upcoming (30d)" sub="Starting next 30 days" />
      </KpiGroup>
      <KpiGroup label="Historical">
        <KpiCard value={kpis.totalRequests} label="Total Requests" sub="All time requests" accent="#0d6efd" />
        <KpiCard value={`${kpis.approvalRate}%`} label="Approval Rate" sub="Approved vs denied" accent="#198754" />
        <KpiCard value={kpis.avgDuration} label="Avg Duration" sub="Days per request" />
      </KpiGroup>
    </div>
  );
}

function KpiGroup({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="mb-1.5 text-xs font-bold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
        {label}
      </p>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{children}</div>
    </div>
  );
}

function KpiCard({ value, label, sub, accent }: { value: string | number; label: string; sub: string; accent?: string }) {
  return (
    <div className="dt-card p-4" style={accent ? { borderLeft: `4px solid ${accent}` } : undefined}>
      <p className="text-2xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        {value}
      </p>
      <p className="mt-1 text-xs font-bold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
        {label}
      </p>
      <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
        {sub}
      </p>
    </div>
  );
}

// ---------------- Team Balances + drill-down ----------------

function TeamBalancesSection({ rows, showClientContext }: { rows: TeamBalanceRow[]; showClientContext: boolean }) {
  const [search, setSearch] = useState("");
  const [clientFilter, setClientFilter] = useState("");
  const [sortBy, setSortBy] = useState<TeamSortBy>("name");
  const [sortDir, setSortDir] = useState<SortDir>("asc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const clients = useMemo(() => Array.from(new Set(rows.map((r) => r.client_name).filter((c): c is string => !!c))).sort(), [rows]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (clientFilter && r.client_name !== clientFilter) return false;
      if (q && !r.employee_name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [rows, search, clientFilter]);

  const sorted = useMemo(() => {
    const factor = sortDir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const va = sortBy === "client" ? a.client_name ?? "" : sortBy === "total" ? totalBalanceHours(a) : a.employee_name;
      const vb = sortBy === "client" ? b.client_name ?? "" : sortBy === "total" ? totalBalanceHours(b) : b.employee_name;
      if (typeof va === "number" && typeof vb === "number") return (va - vb) * factor;
      return String(va).localeCompare(String(vb), undefined, { sensitivity: "base" }) * factor;
    });
  }, [filtered, sortBy, sortDir]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const clampedPage = Math.min(page, totalPages);
  const pageRows = sorted.slice((clampedPage - 1) * pageSize, clampedPage * pageSize);
  const selectedRow = rows.find((r) => r.employee_id === selectedId) ?? null;

  function toggleSort(col: TeamSortBy) {
    if (sortBy === col) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortBy(col);
      setSortDir("asc");
    }
  }

  return (
    <section className="mt-8" aria-label="Leave balances by team member">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        👤 Leave Balances by Team Member
      </h2>

      <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="dt-card p-4 lg:col-span-7">
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label htmlFor="emp-bal-search" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
                Search
              </label>
              <input
                id="emp-bal-search"
                type="search"
                aria-label="Search team members"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Name…"
                className="w-full min-w-0 max-w-full rounded-md border px-3 py-2 text-sm sm:w-auto"
                style={{ borderColor: "var(--dt-border-medium)" }}
              />
            </div>
            {showClientContext && (
              <div>
                <label htmlFor="emp-bal-client" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
                  Client
                </label>
                <select
                  id="emp-bal-client"
                  aria-label="Filter team balances by client"
                  value={clientFilter}
                  onChange={(e) => {
                    setClientFilter(e.target.value);
                    setPage(1);
                  }}
                  className="w-full min-w-0 max-w-full rounded-md border px-3 py-2 text-sm sm:w-auto"
                  style={{ borderColor: "var(--dt-border-medium)" }}
                >
                  <option value="">All clients</option>
                  {clients.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
            )}
            {(search || clientFilter) && (
              <button
                type="button"
                onClick={() => {
                  setSearch("");
                  setClientFilter("");
                  setPage(1);
                }}
                className="rounded-md border px-3 py-2 text-sm font-medium"
                style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
              >
                Clear
              </button>
            )}
            <button
              type="button"
              disabled={sorted.length === 0}
              onClick={() => downloadCsv(`employee_leave_balances_${new Date().toISOString().slice(0, 10)}.csv`, teamBalancesToCsv(sorted))}
              className="ml-auto rounded-md border px-3 py-2 text-sm font-medium disabled:opacity-40"
              style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
            >
              Export Leave Balances
            </button>
          </div>

          {sorted.length === 0 ? (
            <div className="mt-4">
              <EmptyState title="No rows." />
            </div>
          ) : (
            <div className="mt-4 max-h-[460px] overflow-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
              <table className="w-full text-left text-sm">
                <thead className="sticky top-0" style={{ background: "var(--dt-surface-50)" }}>
                  <tr>
                    <TeamSortTh label="Team Member" column="name" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                    {showClientContext && (
                      <TeamSortTh label="Client" column="client" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                    )}
                    <TeamSortTh label="Total Balance" column="total" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  </tr>
                </thead>
                <tbody>
                  {pageRows.map((row) => (
                    <tr
                      key={row.employee_id}
                      onClick={() => setSelectedId(row.employee_id)}
                      className="cursor-pointer border-t hover:bg-orange-50"
                      style={{
                        borderColor: "var(--dt-border-base)",
                        background: selectedId === row.employee_id ? "var(--dt-pill-active-bg)" : undefined,
                      }}
                      tabIndex={0}
                      role="button"
                      aria-label={`View leave breakdown for ${row.employee_name}`}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") setSelectedId(row.employee_id);
                      }}
                    >
                      <td className="px-3 py-2">
                        <div className="flex items-center gap-2">
                          <EmployeeAvatar employeeId={row.employee_id} hasPhoto={false} name={row.employee_name} size="sm" />
                          <span className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                            {row.employee_name || "—"}
                          </span>
                        </div>
                      </td>
                      {showClientContext && (
                        <td className="px-3 py-2">
                          {row.client_name || "—"}
                          {row.is_internal_bench && <BenchBadge />}
                        </td>
                      )}
                      <td className="px-3 py-2 font-medium">{totalBalanceHours(row).toFixed(2)}h</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Tip: click a row to see donut charts &amp; type-level balances.
          </p>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <select
              aria-label="Team balances rows per page"
              value={pageSize}
              onChange={(e) => {
                setPageSize(Number(e.target.value));
                setPage(1);
              }}
              className="rounded-md border px-2 py-1 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            >
              {PAGE_SIZE_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {s} / page
                </option>
              ))}
            </select>
            <Pagination page={clampedPage} totalPages={totalPages} onChange={setPage} windowSize={5} />
          </div>
        </div>

        <div className="dt-card p-4 lg:col-span-5">
          {!selectedRow ? (
            <EmptyState title="Select a team member" subtitle="Click a row on the left to view balance breakdown." />
          ) : (
            <EmployeeBreakdown row={selectedRow} />
          )}
        </div>
      </div>
    </section>
  );
}

function TeamSortTh({
  label,
  column,
  sortBy,
  sortDir,
  onSort,
}: {
  label: string;
  column: TeamSortBy;
  sortBy: TeamSortBy;
  sortDir: SortDir;
  onSort: (c: TeamSortBy) => void;
}) {
  const active = sortBy === column;
  return (
    <th className="px-3 py-2 font-semibold" style={{ color: "var(--dt-text-secondary)" }} aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={() => onSort(column)} className="flex items-center gap-1">
        {label}
        {active && <span aria-hidden="true">{sortDir === "asc" ? "▲" : "▼"}</span>}
      </button>
    </th>
  );
}

function EmployeeBreakdown({ row }: { row: TeamBalanceRow }) {
  const donuts = useMemo(() => buildDonuts(row), [row]);
  const total = totalBalanceHours(row);

  return (
    <div>
      <div className="flex items-center gap-3">
        <EmployeeAvatar employeeId={row.employee_id} hasPhoto={false} name={row.employee_name} size="md" />
        <div>
          <p className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {row.employee_name || "—"}
          </p>
          <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Client: {row.client_name || "—"} · Types: {row.balances.length}
          </p>
        </div>
        <p className="ml-auto text-lg font-bold" style={{ color: "var(--dt-text-primary)" }}>
          {total.toFixed(2)}h
        </p>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3">
        {donuts.map((d) => (
          <div key={d.typeName} className="flex flex-col items-center rounded-lg border p-3 text-center" style={{ borderColor: "var(--dt-border-base)" }}>
            <div
              className="relative flex h-20 w-20 items-center justify-center rounded-full"
              style={{
                background: `conic-gradient(${d.color} calc(${d.percent} * 1%), rgba(0,0,0,.08) 0)`,
              }}
            >
              <div className="flex h-14 w-14 flex-col items-center justify-center rounded-full bg-white text-xs font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                {d.percent.toFixed(0)}%
                <span className="text-[10px] font-normal" style={{ color: "var(--dt-text-muted)" }}>
                  Used
                </span>
              </div>
            </div>
            <p className="mt-2 flex items-center gap-1 text-xs font-semibold" style={{ color: "var(--dt-text-primary)" }}>
              <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full" style={{ background: d.color }} />
              {d.typeName}
            </p>
            <p className="text-[11px]" style={{ color: "var(--dt-text-muted)" }}>
              Used: {d.usedHours.toFixed(2)}h
            </p>
            <p className="text-[11px]" style={{ color: "var(--dt-text-muted)" }}>
              Balance: {d.balanceHours.toFixed(2)}h
            </p>
          </div>
        ))}
      </div>

      <div className="mt-4 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
        <table className="w-full text-left text-xs">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              <th className="px-2 py-1.5 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Type</th>
              <th className="px-2 py-1.5 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Balance</th>
              <th className="px-2 py-1.5 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Used YTD</th>
            </tr>
          </thead>
          <tbody>
            {[...row.balances]
              .sort((a, b) => a.leave_type_name.localeCompare(b.leave_type_name))
              .map((b) => (
                <tr key={b.leave_type_name} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                  <td className="px-2 py-1.5">
                    <span className="flex items-center gap-1.5 font-medium" style={{ color: "var(--dt-text-primary)" }}>
                      <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full" style={{ background: colorForType(b.leave_type_name) }} />
                      {b.leave_type_name}
                    </span>
                  </td>
                  <td className="px-2 py-1.5">{toHours(b.balance, b.units).toFixed(2)}h</td>
                  <td className="px-2 py-1.5">{toHours(b.used_year_to_date, b.units).toFixed(2)}h</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------- Recent Requests ----------------

function RecentRequestsSection({ rows, showClientContext }: { rows: RecentRequestRow[]; showClientContext: boolean }) {
  const [search, setSearch] = useState("");
  const [clientFilter, setClientFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sortBy, setSortBy] = useState<ReqSortBy | null>(null);
  const [sortDir, setSortDir] = useState<SortDir>("asc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const clients = useMemo(() => Array.from(new Set(rows.map((r) => r.client_name).filter((c): c is string => !!c))).sort(), [rows]);
  const types = useMemo(() => Array.from(new Set(rows.map((r) => r.leave_type_name))).sort(), [rows]);

  const hasActiveFilters = Boolean(search || clientFilter || typeFilter || statusFilter);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (clientFilter && r.client_name !== clientFilter) return false;
      if (typeFilter && r.leave_type_name !== typeFilter) return false;
      if (statusFilter && r.status.toLowerCase() !== statusFilter) return false;
      if (q && !r.employee_name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [rows, search, clientFilter, typeFilter, statusFilter]);

  const sorted = useMemo(() => {
    if (!sortBy) {
      // Legacy default view: no filter/sort applied at all -> the 50
      // latest-starting requests. Any filter still narrows the base set
      // before the cap, matching legacy's own getBaseSetForDefaultView().
      return hasActiveFilters ? [...filtered].sort((a, b) => b.start_date.localeCompare(a.start_date)) : defaultRecentRequestsView(filtered);
    }
    const factor = sortDir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const pick = (r: RecentRequestRow) => {
        switch (sortBy) {
          case "client":
            return r.client_name ?? "";
          case "type":
            return r.leave_type_name;
          case "start":
            return r.start_date;
          case "end":
            return r.end_date;
          case "duration":
            return r.duration_days;
          case "status":
            return r.status;
          default:
            return r.employee_name;
        }
      };
      const va = pick(a);
      const vb = pick(b);
      if (typeof va === "number" && typeof vb === "number") return (va - vb) * factor;
      return String(va).localeCompare(String(vb), undefined, { sensitivity: "base" }) * factor;
    });
  }, [filtered, sortBy, sortDir, hasActiveFilters]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const clampedPage = Math.min(page, totalPages);
  const pageRows = sorted.slice((clampedPage - 1) * pageSize, clampedPage * pageSize);

  function toggleSort(col: ReqSortBy) {
    if (sortBy === col) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortBy(col);
      setSortDir("asc");
    }
    setPage(1);
  }

  function resetFilters() {
    setSearch("");
    setClientFilter("");
    setTypeFilter("");
    setStatusFilter("");
    setPage(1);
  }

  return (
    <section className="mt-8" aria-label="Recent leave requests">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        📝 Recent Requests
      </h2>

      <div className="dt-card mt-3 p-4">
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="req-search" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Search
            </label>
            <input
              id="req-search"
              type="search"
              aria-label="Search recent requests"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Name…"
              className="w-full min-w-0 max-w-full rounded-md border px-3 py-2 text-sm sm:w-auto"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </div>
          {showClientContext && (
            <div>
              <label htmlFor="req-client" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
                Client
              </label>
              <select
                id="req-client"
                aria-label="Filter requests by client"
                value={clientFilter}
                onChange={(e) => {
                  setClientFilter(e.target.value);
                  setPage(1);
                }}
                className="w-full min-w-0 max-w-full rounded-md border px-3 py-2 text-sm sm:w-auto"
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                <option value="">All clients</option>
                {clients.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          )}
          <div>
            <label htmlFor="req-type" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Type
            </label>
            <select
              id="req-type"
              aria-label="Filter by leave type"
              value={typeFilter}
              onChange={(e) => {
                setTypeFilter(e.target.value);
                setPage(1);
              }}
              className="w-full min-w-0 max-w-full rounded-md border px-3 py-2 text-sm sm:w-auto"
              style={{ borderColor: "var(--dt-border-medium)" }}
            >
              <option value="">All types</option>
              {types.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="req-status" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Status
            </label>
            <select
              id="req-status"
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="w-full min-w-0 max-w-full rounded-md border px-3 py-2 text-sm sm:w-auto"
              style={{ borderColor: "var(--dt-border-medium)" }}
            >
              <option value="">All statuses</option>
              {STATUS_FILTER_OPTIONS.map((s) => (
                <option key={s} value={s}>
                  {s.charAt(0).toUpperCase() + s.slice(1)}
                </option>
              ))}
            </select>
          </div>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={resetFilters}
              className="rounded-md border px-3 py-2 text-sm font-medium"
              style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
            >
              Clear
            </button>
          )}
        </div>

        {sorted.length === 0 ? (
          <div className="mt-4">
            <EmptyState title="No rows." />
          </div>
        ) : (
          <div className="mt-4 max-h-[460px] overflow-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
            <table className="w-full text-left text-sm">
              <thead className="sticky top-0" style={{ background: "var(--dt-surface-50)" }}>
                <tr>
                  <ReqSortTh label="Team Member" column="name" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  {showClientContext && <ReqSortTh label="Client" column="client" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />}
                  <ReqSortTh label="Type" column="type" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="Start Date" column="start" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="End Date" column="end" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="Duration" column="duration" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="Status" column="status" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                </tr>
              </thead>
              <tbody>
                {pageRows.map((r) => (
                  <tr key={r.bamboo_request_id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                    <td className="px-3 py-2">{r.employee_name || "—"}</td>
                    {showClientContext && (
                      <td className="px-3 py-2">
                        {r.client_name || "—"}
                        {r.is_internal_bench && <BenchBadge />}
                      </td>
                    )}
                    <td className="px-3 py-2">{r.leave_type_name}</td>
                    <td className="px-3 py-2">{formatDate(r.start_date)}</td>
                    <td className="px-3 py-2">{formatDate(r.end_date)}</td>
                    <td className="px-3 py-2">{r.duration_days}d</td>
                    <td className="px-3 py-2">
                      <LeaveStatusBadge status={r.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <select
            aria-label="Recent requests rows per page"
            value={pageSize}
            onChange={(e) => {
              setPageSize(Number(e.target.value));
              setPage(1);
            }}
            className="rounded-md border px-2 py-1 text-sm"
            style={{ borderColor: "var(--dt-border-medium)" }}
          >
            {PAGE_SIZE_OPTIONS.map((s) => (
              <option key={s} value={s}>
                {s} / page
              </option>
            ))}
          </select>
          <Pagination page={clampedPage} totalPages={totalPages} onChange={setPage} windowSize={5} />
        </div>
      </div>
    </section>
  );
}

function ReqSortTh({
  label,
  column,
  sortBy,
  sortDir,
  onSort,
}: {
  label: string;
  column: ReqSortBy;
  sortBy: ReqSortBy | null;
  sortDir: SortDir;
  onSort: (c: ReqSortBy) => void;
}) {
  const active = sortBy === column;
  return (
    <th className="px-3 py-2 font-semibold" style={{ color: "var(--dt-text-secondary)" }} aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={() => onSort(column)} className="flex items-center gap-1">
        {label}
        {active && <span aria-hidden="true">{sortDir === "asc" ? "▲" : "▼"}</span>}
      </button>
    </th>
  );
}

function formatDate(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
