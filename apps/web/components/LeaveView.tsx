"use client";

import { useEffect, useMemo, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type LeaveBalance, type LeaveRequestItem, type StaffListItem } from "@/lib/api";
import { AuthErrorState } from "./AuthErrorState";
import { Avatar } from "./ui/Avatar";
import { BenchBadge, LeaveStatusBadge, StatusBadge } from "./ui/Badge";
import { EmptyState, ErrorState } from "./ui/EmptyState";
import { SkeletonBlock, SkeletonCard } from "./ui/Skeleton";

/**
 * Leave is a top-level tab in the legacy portal (docs/CORE_UI_PARITY.md).
 * The legacy "Leave MI" is a cross-team reporting dashboard with 8 KPIs
 * and several aggregate breakdowns - deliberately NOT reproduced here
 * (see docs/CORE_UI_PARITY.md's scope decision: no aggregate backend
 * endpoint exists, and an N+1 fetch across every visible employee would
 * be exactly the kind of unsupported/invented functionality this pass
 * avoids). Instead this reproduces the real, currently-supported journey:
 * pick an authorized employee, see their leave balances and request
 * history - both already backed by GET /staff/{id}/leave-balances and
 * GET /staff/{id}/leave-requests.
 */
export function LeaveView() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();

  const [staff, setStaff] = useState<StaffListItem[]>([]);
  const [staffLoading, setStaffLoading] = useState(true);
  const [staffError, setStaffError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [selectedId, setSelectedId] = useState<string>("");
  const [balances, setBalances] = useState<LeaveBalance[] | null>(null);
  const [requests, setRequests] = useState<LeaveRequestItem[] | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");

  useEffect(() => {
    if (authLoading) return;

    let cancelled = false;
    if (!headers) {
      setStaffLoading(false);
      return;
    }

    setStaffLoading(true);
    setStaffError(null);
    setAuthError(null);
    api
      .listStaff(headers)
      .then((rows) => {
        if (cancelled) return;
        setStaff(rows);
        if (rows.length === 1) setSelectedId(rows[0].employee_id);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(err);
        } else {
          setStaffError(err instanceof ApiError ? err.message : "Could not load your assigned staff list");
        }
      })
      .finally(() => {
        if (!cancelled) setStaffLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [headers, authLoading, reloadKey]);

  useEffect(() => {
    if (!selectedId || !headers) {
      setBalances(null);
      setRequests(null);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    setDetailError(null);
    Promise.all([api.getLeaveBalances(headers, selectedId), api.getLeaveRequests(headers, selectedId)])
      .then(([b, r]) => {
        if (cancelled) return;
        setBalances(b);
        setRequests(r);
      })
      .catch((err) => {
        if (cancelled) return;
        setDetailError(err instanceof ApiError ? err.message : "Could not load leave data for this employee");
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId, headers]);

  const selectedEmployee = staff.find((s) => s.employee_id === selectedId) ?? null;

  // The detail-fetch effect flips detailLoading a tick after selectedId is
  // set (effects run after commit), so there's a render frame where
  // selectedId is already truthy but detailLoading/balances/requests still
  // hold their pre-fetch values. Treat that frame as loading too, otherwise
  // the empty state flashes before the real fetch even starts.
  const isDetailLoading = detailLoading || (!!selectedId && balances === null && requests === null && !detailError);

  const requestTypes = useMemo(
    () => Array.from(new Set((requests ?? []).map((r) => r.leave_type_name))).sort(),
    [requests]
  );
  const filteredRequests = useMemo(() => {
    return (requests ?? [])
      .filter((r) => !statusFilter || r.status.toLowerCase() === statusFilter)
      .filter((r) => !typeFilter || r.leave_type_name === typeFilter)
      .sort((a, b) => b.start_date.localeCompare(a.start_date));
  }, [requests, statusFilter, typeFilter]);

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
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Leave
      </h1>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Leave balances and request history for the staff assigned to you. Read-only.
      </p>

      {staffLoading ? (
        <div className="mt-4 space-y-3">
          <SkeletonBlock className="h-10 w-72" />
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
          </div>
        </div>
      ) : staffError ? (
        <div className="mt-4">
          <ErrorState message={staffError} onRetry={() => setReloadKey((k) => k + 1)} />
        </div>
      ) : staff.length === 0 ? (
        <div className="mt-6">
          <EmptyState title="No assigned staff to show leave for." subtitle="Once you're assigned to a client with staff, their leave will appear here." />
        </div>
      ) : (
        <>
          <div className="mt-4">
            <label htmlFor="leave-employee-select" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Employee
            </label>
            <select
              id="leave-employee-select"
              aria-label="Select employee"
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              className="w-full max-w-md rounded-md border px-3 py-2 text-sm"
              style={{ borderColor: "var(--dt-border-medium)" }}
            >
              <option value="">Select an employee…</option>
              {staff.map((s) => (
                <option key={s.employee_id} value={s.employee_id}>
                  {s.display_name}
                  {s.client_name ? ` — ${s.client_name}` : ""}
                </option>
              ))}
            </select>
          </div>

          {!selectedId ? (
            <div className="mt-6">
              <EmptyState title="Select an employee to view their leave." />
            </div>
          ) : isDetailLoading ? (
            <div className="mt-6 space-y-4">
              <SkeletonBlock className="h-16 w-full max-w-md" />
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <SkeletonCard />
                <SkeletonCard />
              </div>
              <SkeletonBlock className="h-48 w-full" />
            </div>
          ) : detailError ? (
            <div className="mt-6">
              <ErrorState message={detailError} onRetry={() => setSelectedId((id) => id)} />
            </div>
          ) : (
            <div className="mt-6 space-y-6">
              {selectedEmployee && (
                <div className="flex items-center gap-3">
                  <Avatar name={selectedEmployee.display_name} size="md" />
                  <div>
                    <p className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                      {selectedEmployee.display_name}
                    </p>
                    <div className="flex flex-wrap items-center gap-1.5 text-sm" style={{ color: "var(--dt-text-muted)" }}>
                      {selectedEmployee.client_name || "No current client"}
                      {selectedEmployee.is_internal_bench && <BenchBadge />}
                      <StatusBadge status={selectedEmployee.status} />
                    </div>
                  </div>
                </div>
              )}

              <section aria-label="Leave balances">
                <h2 className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                  Leave balances
                </h2>
                {!balances || balances.length === 0 ? (
                  <div className="mt-2">
                    <EmptyState title="No leave balance data for this employee." />
                  </div>
                ) : (
                  <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-3">
                    {balances.map((b, i) => (
                      <div key={i} className="dt-card p-4">
                        <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                          {b.leave_type_name}
                        </p>
                        <p className="mt-1 text-2xl font-bold" style={{ color: "var(--dt-text-primary)" }}>
                          {b.balance} <span className="text-sm font-normal">{b.units}</span>
                        </p>
                        <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                          available
                        </p>
                        <div className="mt-3 border-t pt-2 text-xs" style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-muted)" }}>
                          Used {b.used_year_to_date} {b.units} YTD
                          <br />
                          as of {formatDate(b.as_of_date)}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section aria-label="Leave request history">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                    Leave request history
                  </h2>
                  {requests && requests.length > 0 && (
                    <span className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                      {filteredRequests.length} of {requests.length}
                    </span>
                  )}
                </div>

                {requests && requests.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-3">
                    <select
                      aria-label="Filter by status"
                      value={statusFilter}
                      onChange={(e) => setStatusFilter(e.target.value)}
                      className="rounded-md border px-2 py-1.5 text-sm"
                      style={{ borderColor: "var(--dt-border-medium)" }}
                    >
                      <option value="">All statuses</option>
                      {Array.from(new Set(requests.map((r) => r.status.toLowerCase()))).map((s) => (
                        <option key={s} value={s}>
                          {s.charAt(0).toUpperCase() + s.slice(1)}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Filter by leave type"
                      value={typeFilter}
                      onChange={(e) => setTypeFilter(e.target.value)}
                      className="rounded-md border px-2 py-1.5 text-sm"
                      style={{ borderColor: "var(--dt-border-medium)" }}
                    >
                      <option value="">All types</option>
                      {requestTypes.map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                {!requests || requests.length === 0 ? (
                  <div className="mt-2">
                    <EmptyState title="No leave requests for this employee." />
                  </div>
                ) : filteredRequests.length === 0 ? (
                  <div className="mt-2">
                    <EmptyState title="No requests match the current filters." />
                  </div>
                ) : (
                  <div className="mt-2 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
                    <table className="w-full text-left text-sm">
                      <thead style={{ background: "var(--dt-surface-50)" }}>
                        <tr>
                          <th className="px-4 py-2 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Type</th>
                          <th className="px-4 py-2 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Start</th>
                          <th className="px-4 py-2 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>End</th>
                          <th className="px-4 py-2 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Amount</th>
                          <th className="px-4 py-2 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredRequests.map((r) => (
                          <tr key={r.bamboo_request_id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                            <td className="px-4 py-2">{r.leave_type_name}</td>
                            <td className="px-4 py-2">{formatDate(r.start_date)}</td>
                            <td className="px-4 py-2">{formatDate(r.end_date)}</td>
                            <td className="px-4 py-2">
                              {r.amount} {r.units}
                            </td>
                            <td className="px-4 py-2">
                              <LeaveStatusBadge status={r.status} />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function formatDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
