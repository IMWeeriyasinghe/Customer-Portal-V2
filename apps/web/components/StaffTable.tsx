"use client";

import { useEffect, useMemo, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type LeaveBalance, type LeaveRequestItem, type Me, type StaffDetail, type StaffListItem } from "@/lib/api";
import { AuthErrorState } from "./AuthErrorState";

type SortBy = "" | "name" | "role" | "client";
type SortDir = "asc" | "desc";

const PAGE_SIZE_OPTIONS = [10, 25, 50];

export function StaffTable() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();

  const [me, setMe] = useState<Me | null>(null);
  const [rows, setRows] = useState<StaffListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);

  const [term, setTerm] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [clientFilter, setClientFilter] = useState("");
  const [sortBy, setSortBy] = useState<SortBy>("");
  const [sortDir, setSortDir] = useState<SortDir>("asc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<StaffDetail | null>(null);
  const [balances, setBalances] = useState<LeaveBalance[]>([]);
  const [requests, setRequests] = useState<LeaveRequestItem[]>([]);
  const [detailError, setDetailError] = useState<string | null>(null);

  const isAdmin = me?.is_portal_admin ?? false;

  useEffect(() => {
    if (authLoading) return;

    let cancelled = false;

    if (!headers) {
      Promise.resolve().then(() => {
        if (!cancelled) setLoading(false);
      });
      return () => {
        cancelled = true;
      };
    }

    setLoading(true);
    Promise.all([api.getMe(headers), api.listStaff(headers)])
      .then(([meResult, staffResult]) => {
        if (cancelled) return;
        setMe(meResult);
        setRows(staffResult);
        setError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(err);
        } else {
          setError(err instanceof ApiError ? err.message : "Could not load staff");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [headers, authLoading]);

  const roles = useMemo(() => Array.from(new Set(rows.map((r) => r.job_title || "-"))).sort(), [rows]);
  const clients = useMemo(
    () => Array.from(new Set(rows.map((r) => r.client_name || "-"))).sort(),
    [rows]
  );

  // A client selector/column is shown whenever the caller's own visible
  // data actually spans more than one client - not just for admins. A
  // Diji CS or Portal Admin with several client relationships needs the
  // same "which client is this" context a single-client user doesn't.
  const showClientContext = isAdmin || clients.length > 1;

  const filtered = useMemo(() => {
    const q = term.trim().toLowerCase();
    return rows.filter((r) => {
      if (roleFilter && (r.job_title || "-") !== roleFilter) return false;
      if (showClientContext && clientFilter && (r.client_name || "-") !== clientFilter) return false;
      if (!q) return true;
      const haystack = showClientContext
        ? `${r.display_name} ${r.job_title} ${r.client_name ?? ""}`.toLowerCase()
        : `${r.display_name} ${r.job_title}`.toLowerCase();
      return haystack.includes(q);
    });
  }, [rows, term, roleFilter, clientFilter, showClientContext]);

  const sorted = useMemo(() => {
    const by = sortBy || "name";
    const dir = sortBy ? sortDir : "asc";
    const factor = dir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      const va = by === "role" ? a.job_title : by === "client" ? a.client_name ?? "" : a.display_name;
      const vb = by === "role" ? b.job_title : by === "client" ? b.client_name ?? "" : b.display_name;
      const cmp = va.localeCompare(vb, undefined, { sensitivity: "base", numeric: true });
      return cmp !== 0 ? cmp * factor : a.display_name.localeCompare(b.display_name);
    });
  }, [filtered, sortBy, sortDir]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const clampedPage = Math.min(Math.max(page, 1), totalPages);
  const pageRows = sorted.slice((clampedPage - 1) * pageSize, clampedPage * pageSize);

  function toggleSort(column: SortBy) {
    if (sortBy === column) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortBy(column);
      setSortDir("asc");
    }
    setPage(1);
  }

  function openDetail(employeeId: string) {
    setSelectedId(employeeId);
    setDetail(null);
    setBalances([]);
    setRequests([]);
    setDetailError(null);

    if (!headers) return;
    Promise.all([
      api.getStaffDetail(headers, employeeId),
      api.getLeaveBalances(headers, employeeId),
      api.getLeaveRequests(headers, employeeId),
    ])
      .then(([d, b, r]) => {
        setDetail(d);
        setBalances(b);
        setRequests(r);
      })
      .catch((err) => setDetailError(err instanceof ApiError ? err.message : "Could not load employee details"));
  }

  if (authLoading || loading) {
    return <div className="mx-auto max-w-6xl px-6 py-10 text-sm text-slate-500">Loading assigned staff…</div>;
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

  if (error) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-10">
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-6 py-10">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Assigned Staff
      </h1>

      <div className="mt-4 flex flex-wrap gap-3">
        <input
          type="search"
          placeholder="Search…"
          aria-label="Search assigned staff"
          value={term}
          onChange={(e) => {
            setTerm(e.target.value);
            setPage(1);
          }}
          className="rounded-md border px-3 py-2 text-sm"
          style={{ borderColor: "var(--dt-border-medium)" }}
        />
        <select
          aria-label="Filter by role"
          value={roleFilter}
          onChange={(e) => {
            setRoleFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-md border px-3 py-2 text-sm"
          style={{ borderColor: "var(--dt-border-medium)" }}
        >
          <option value="">All roles</option>
          {roles.map((r) => (
            <option key={r} value={r}>
              {r}
            </option>
          ))}
        </select>
        {showClientContext && (
          <select
            aria-label="Filter by client"
            value={clientFilter}
            onChange={(e) => {
              setClientFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-md border px-3 py-2 text-sm"
            style={{ borderColor: "var(--dt-border-medium)" }}
          >
            <option value="">All clients</option>
            {clients.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        )}
      </div>

      {sorted.length === 0 ? (
        <div
          className="mt-6 rounded-lg border border-dashed p-8 text-center text-sm"
          style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-muted)" }}
        >
          No staff match the current filters.
        </div>
      ) : (
        <>
          <div className="mt-4 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
            <table className="w-full text-left text-sm">
              <thead style={{ background: "var(--dt-surface-50)" }}>
                <tr>
                  <SortableTh label="Name" column="name" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <SortableTh label="Role" column="role" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  {showClientContext && (
                    <SortableTh label="Client" column="client" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  )}
                </tr>
              </thead>
              <tbody>
                {pageRows.map((row) => (
                  <tr
                    key={row.employee_id}
                    onClick={() => openDetail(row.employee_id)}
                    className="cursor-pointer border-t hover:bg-slate-50"
                    style={{ borderColor: "var(--dt-border-base)" }}
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") openDetail(row.employee_id);
                    }}
                  >
                    <td className="px-4 py-3">{row.display_name}</td>
                    <td className="px-4 py-3">{row.job_title || "—"}</td>
                    {showClientContext && (
                      <td className="px-4 py-3">
                        {row.client_name || "—"}
                        {row.is_internal_bench && <BenchBadge />}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm">
            <div>
              Showing {(clampedPage - 1) * pageSize + 1}–{Math.min(clampedPage * pageSize, sorted.length)} of{" "}
              {sorted.length}
            </div>
            <div className="flex items-center gap-2">
              <select
                aria-label="Page size"
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="rounded-md border px-2 py-1"
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                {PAGE_SIZE_OPTIONS.map((size) => (
                  <option key={size} value={size}>
                    {size} / page
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={clampedPage <= 1}
                onClick={() => setPage(clampedPage - 1)}
                className="rounded-md border px-3 py-1 disabled:opacity-40"
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                Prev
              </button>
              <span>
                Page {clampedPage} of {totalPages}
              </span>
              <button
                type="button"
                disabled={clampedPage >= totalPages}
                onClick={() => setPage(clampedPage + 1)}
                className="rounded-md border px-3 py-1 disabled:opacity-40"
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}

      {selectedId && (
        <StaffDetailPanel
          detail={detail}
          balances={balances}
          requests={requests}
          error={detailError}
          onClose={() => setSelectedId(null)}
        />
      )}
    </div>
  );
}

function SortableTh({
  label,
  column,
  sortBy,
  sortDir,
  onSort,
}: {
  label: string;
  column: SortBy;
  sortBy: SortBy;
  sortDir: SortDir;
  onSort: (column: SortBy) => void;
}) {
  const active = sortBy === column;
  return (
    <th
      className="px-4 py-3 font-semibold"
      style={{ color: "var(--dt-text-secondary)" }}
      aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}
    >
      <button type="button" onClick={() => onSort(column)} className="flex items-center gap-1">
        {label}
        {active && <span aria-hidden="true">{sortDir === "asc" ? "▲" : "▼"}</span>}
      </button>
    </th>
  );
}

/** Explicit "Internal Bench" label - always driven by the server's is_internal_bench flag, never by matching a client name. */
function BenchBadge() {
  return (
    <span
      className="ml-1.5 inline-block rounded-full px-2 py-0.5 text-xs font-medium"
      style={{ background: "var(--dt-surface-100, #f3f4f6)", color: "var(--dt-text-secondary)" }}
    >
      Internal Bench
    </span>
  );
}

function StaffDetailPanel({
  detail,
  balances,
  requests,
  error,
  onClose,
}: {
  detail: StaffDetail | null;
  balances: LeaveBalance[];
  requests: LeaveRequestItem[];
  error: string | null;
  onClose: () => void;
}) {
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" role="dialog" aria-modal="true">
      <div className="h-full w-full max-w-md overflow-y-auto bg-white p-6 shadow-xl">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Employee details
          </h2>
          <button type="button" onClick={onClose} aria-label="Close" className="text-xl leading-none">
            ×
          </button>
        </div>

        {error && <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</div>}

        {!detail && !error && <div className="mt-4 text-sm text-slate-500">Loading…</div>}

        {detail && (
          <div className="mt-4 space-y-4 text-sm">
            <div>
              <div className="text-lg font-semibold">{detail.display_name}</div>
              <div style={{ color: "var(--dt-text-muted)" }}>{detail.job_title || "—"}</div>
            </div>
            <dl className="grid grid-cols-2 gap-2">
              <dt className="text-slate-500">Email</dt>
              <dd>{detail.work_email || "—"}</dd>
              <dt className="text-slate-500">Client</dt>
              <dd>
                {detail.client_relationships.length > 1 ? (
                  detail.client_relationships.map((r, i) => (
                    <span key={r.client_id}>
                      {i > 0 && ", "}
                      {r.client_name}
                      {r.is_internal_bench && <BenchBadge />}
                    </span>
                  ))
                ) : (
                  <>
                    {detail.client_name || "—"}
                    {detail.is_internal_bench && <BenchBadge />}
                  </>
                )}
              </dd>
              <dt className="text-slate-500">Work pattern</dt>
              <dd>{detail.work_pattern || "—"}</dd>
              <dt className="text-slate-500">Public holiday calendar</dt>
              <dd>{detail.public_holiday_calendar || "—"}</dd>
            </dl>

            <div>
              <h3 className="font-semibold">Leave balances</h3>
              {balances.length === 0 ? (
                <p className="mt-1 text-slate-500">No leave balance data.</p>
              ) : (
                <ul className="mt-1 space-y-1">
                  {balances.map((b, i) => (
                    <li key={i}>
                      {b.leave_type_name}: {b.balance} {b.units} (used {b.used_year_to_date} YTD)
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div>
              <h3 className="font-semibold">Leave requests</h3>
              {requests.length === 0 ? (
                <p className="mt-1 text-slate-500">No leave requests.</p>
              ) : (
                <ul className="mt-1 space-y-1">
                  {requests.map((r) => (
                    <li key={r.bamboo_request_id}>
                      {r.leave_type_name}: {r.start_date} – {r.end_date} ({r.amount} {r.units}, {r.status})
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
