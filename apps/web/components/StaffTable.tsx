"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type LeaveBalance, type LeaveRequestItem, type Me, type StaffDetail, type StaffListItem } from "@/lib/api";
import { useIsMobile } from "@/lib/useIsMobile";
import { AuthErrorState } from "./AuthErrorState";
import { EmployeeAvatar } from "./ui/EmployeeAvatar";
import { BenchBadge, LeaveStatusBadge, StatusBadge } from "./ui/Badge";
import { EmptyState, ErrorState } from "./ui/EmptyState";
import { Pagination } from "./ui/Pagination";
import { SkeletonBlock, SkeletonTableRows } from "./ui/Skeleton";

type SortBy = "" | "name" | "role" | "client";
type SortDir = "asc" | "desc";

// Exact legacy option set (dt.assignedstaff.js #dtStaffPageSize).
const PAGE_SIZE_OPTIONS = [10, 20, 50, 100];

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])';

export function StaffTable() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();

  const [me, setMe] = useState<Me | null>(null);
  const [rows, setRows] = useState<StaffListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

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
  const lastTriggerRef = useRef<HTMLElement | null>(null);

  const isAdmin = me?.is_portal_admin ?? false;
  const isMobile = useIsMobile();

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
    setError(null);
    setAuthError(null);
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
  }, [headers, authLoading, reloadKey]);

  const roles = useMemo(() => Array.from(new Set(rows.map((r) => r.job_title || "-"))).sort(), [rows]);
  const clients = useMemo(() => Array.from(new Set(rows.map((r) => r.client_name || "-"))).sort(), [rows]);

  // A client selector/column is shown whenever the caller's own visible
  // data actually spans more than one client - not just for admins. A
  // Diji CS or Portal Admin with several client relationships needs the
  // same "which client is this" context a single-client user doesn't.
  const showClientContext = isAdmin || clients.length > 1;
  const hasActiveFilters = Boolean(term || roleFilter || clientFilter);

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

  function resetFilters() {
    setTerm("");
    setRoleFilter("");
    setClientFilter("");
    setPage(1);
  }

  function openDetail(employeeId: string, trigger: HTMLElement | null) {
    lastTriggerRef.current = trigger;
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

  function closeDetail() {
    setSelectedId(null);
    lastTriggerRef.current?.focus();
  }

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

  if (error) {
    return (
      <div className="mx-auto max-w-[1600px] px-4 py-10 sm:px-6 lg:px-8">
        <ErrorState message={error} onRetry={() => setReloadKey((k) => k + 1)} />
      </div>
    );
  }

  const columnCount = (showClientContext ? 6 : 5);

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Assigned Team
      </h1>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Team directory and contact details for everyone assigned to your account.
      </p>

      <div className="mt-4 flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor="staff-search" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Search
          </label>
          <input
            id="staff-search"
            type="search"
            placeholder={showClientContext ? "Search name, role or client…" : "Search name or role…"}
            aria-label="Search assigned staff"
            value={term}
            onChange={(e) => {
              setTerm(e.target.value);
              setPage(1);
            }}
            className="w-full min-w-0 max-w-full rounded-md border px-3 py-2 text-sm sm:w-auto"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </div>
        <div>
          <label htmlFor="staff-role-filter" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Role
          </label>
          <select
            id="staff-role-filter"
            aria-label="Filter by role"
            value={roleFilter}
            onChange={(e) => {
              setRoleFilter(e.target.value);
              setPage(1);
            }}
            className="w-full min-w-0 max-w-full rounded-md border px-3 py-2 text-sm sm:w-auto"
            style={{ borderColor: "var(--dt-border-medium)" }}
          >
            <option value="">All roles</option>
            {roles.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </div>
        {showClientContext && (
          <div>
            <label htmlFor="staff-client-filter" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Client
            </label>
            <select
              id="staff-client-filter"
              aria-label="Filter by client"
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
        {hasActiveFilters && (
          <button
            type="button"
            onClick={resetFilters}
            className="rounded-md border px-3 py-2 text-sm font-medium"
            style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
          >
            Reset filters
          </button>
        )}
      </div>

      {hasActiveFilters && !loading && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          <span>
            {sorted.length} result{sorted.length === 1 ? "" : "s"}
          </span>
          {term && <FilterChip label={`Search: "${term}"`} onClear={() => setTerm("")} />}
          {roleFilter && <FilterChip label={`Role: ${roleFilter}`} onClear={() => setRoleFilter("")} />}
          {clientFilter && <FilterChip label={`Client: ${clientFilter}`} onClear={() => setClientFilter("")} />}
        </div>
      )}

      {loading ? (
        <div className="mt-4 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
          <table className="w-full text-left text-sm">
            <tbody>
              <SkeletonTableRows columns={columnCount} />
            </tbody>
          </table>
        </div>
      ) : sorted.length === 0 ? (
        <div className="mt-6">
          <EmptyState
            title="No Active staff records found."
            subtitle={hasActiveFilters ? "Try clearing a filter or search term." : undefined}
          />
        </div>
      ) : isMobile ? (
        <>
          {/* Mobile card list */}
          <ul className="mt-4 space-y-3">
            {pageRows.map((row) => (
              <li key={row.employee_id}>
                <button
                  type="button"
                  onClick={(e) => openDetail(row.employee_id, e.currentTarget)}
                  className="dt-card flex w-full items-center gap-3 p-3 text-left"
                >
                  <EmployeeAvatar employeeId={row.employee_id} hasPhoto={row.has_photo} name={row.display_name} size="md" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium" style={{ color: "var(--dt-text-primary)" }}>
                      {row.display_name}
                    </p>
                    <p className="truncate text-sm" style={{ color: "var(--dt-text-muted)" }}>
                      {row.job_title || "—"}
                      {showClientContext && row.client_name ? ` · ${row.client_name}` : ""}
                    </p>
                    <div className="mt-1 flex items-center gap-1.5">
                      <StatusBadge status={row.status} />
                      {row.is_internal_bench && <BenchBadge />}
                    </div>
                  </div>
                </button>
              </li>
            ))}
          </ul>

          <MobilePaginationFooter
            page={clampedPage}
            pageSize={pageSize}
            totalPages={totalPages}
            totalCount={sorted.length}
            onPageChange={setPage}
            onPageSizeChange={(size) => {
              setPageSize(size);
              setPage(1);
            }}
          />
        </>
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
                  <th className="px-4 py-3 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>
                    Phone
                  </th>
                  <th className="px-4 py-3 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>
                    DOB
                  </th>
                  <th className="px-4 py-3 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>
                    Status
                  </th>
                </tr>
              </thead>
              <tbody>
                {pageRows.map((row) => (
                  <tr
                    key={row.employee_id}
                    onClick={(e) => openDetail(row.employee_id, e.currentTarget)}
                    className="cursor-pointer border-t hover:bg-orange-50"
                    style={{ borderColor: "var(--dt-border-base)" }}
                    tabIndex={0}
                    role="button"
                    aria-label={`View details for ${row.display_name}`}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") openDetail(row.employee_id, e.currentTarget);
                    }}
                  >
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <EmployeeAvatar employeeId={row.employee_id} hasPhoto={row.has_photo} name={row.display_name} size="sm" />
                        <span className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                          {row.display_name}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3">{row.job_title || "—"}</td>
                    {showClientContext && (
                      <td className="px-4 py-3">
                        {row.client_name || "—"}
                        {row.is_internal_bench && <BenchBadge />}
                      </td>
                    )}
                    <td className="px-4 py-3">{row.mobile_phone || "—"}</td>
                    <td className="px-4 py-3">{row.date_of_birth ? formatDate(row.date_of_birth) : "—"}</td>
                    <td className="px-4 py-3">
                      <StatusBadge status={row.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
            <div className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
              Showing {(clampedPage - 1) * pageSize + 1}–{Math.min(clampedPage * pageSize, sorted.length)} of{" "}
              {sorted.length}
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <select
                aria-label="Page size"
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value));
                  setPage(1);
                }}
                className="rounded-md border px-2 py-1 text-sm"
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                {PAGE_SIZE_OPTIONS.map((size) => (
                  <option key={size} value={size}>
                    {size} / page
                  </option>
                ))}
              </select>
              <Pagination page={clampedPage} totalPages={totalPages} onChange={setPage} windowSize={7} />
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
          onClose={closeDetail}
        />
      )}
    </div>
  );
}

function MobilePaginationFooter({
  page,
  pageSize,
  totalPages,
  totalCount,
  onPageChange,
  onPageSizeChange,
}: {
  page: number;
  pageSize: number;
  totalPages: number;
  totalCount: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
}) {
  return (
    <div className="mt-4 flex flex-col gap-3">
      <div className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, totalCount)} of {totalCount}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <select
          aria-label="Page size"
          value={pageSize}
          onChange={(e) => onPageSizeChange(Number(e.target.value))}
          className="rounded-md border px-2 py-1 text-sm"
          style={{ borderColor: "var(--dt-border-medium)" }}
        >
          {PAGE_SIZE_OPTIONS.map((size) => (
            <option key={size} value={size}>
              {size} / page
            </option>
          ))}
        </select>
        <Pagination page={page} totalPages={totalPages} onChange={onPageChange} windowSize={5} />
      </div>
    </div>
  );
}

function FilterChip({ label, onClear }: { label: string; onClear: () => void }) {
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full px-2.5 py-1"
      style={{ background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)" }}
    >
      {label}
      <button type="button" onClick={onClear} aria-label={`Clear ${label}`} className="font-bold leading-none">
        ×
      </button>
    </span>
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
  const panelRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeButtonRef.current?.focus();
  }, []);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key !== "Tab" || !panelRef.current) return;
      const focusable = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
        (el) => el.offsetParent !== null
      );
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/30"
      role="dialog"
      aria-modal="true"
      aria-label="Employee details"
      onClick={onClose}
    >
      <div
        ref={panelRef}
        className="flex h-full w-full max-w-md flex-col overflow-y-auto bg-white shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b px-6 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Employee details
          </h2>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-full p-1 text-xl leading-none hover:bg-(--dt-surface-100)"
          >
            ×
          </button>
        </div>

        <div className="flex-1 px-6 py-4">
          {error && <ErrorState message={error} />}

          {!detail && !error && (
            <div className="space-y-3">
              <div className="flex items-center gap-3">
                <SkeletonBlock className="h-16 w-16 rounded-full" />
                <div className="flex-1 space-y-2">
                  <SkeletonBlock className="h-5 w-2/3" />
                  <SkeletonBlock className="h-4 w-1/3" />
                </div>
              </div>
              <SkeletonBlock className="h-24 w-full" />
              <SkeletonBlock className="h-24 w-full" />
            </div>
          )}

          {detail && (
            <div className="space-y-6 text-sm">
              <div className="flex items-center gap-4">
                <EmployeeAvatar employeeId={detail.employee_id} hasPhoto={detail.has_photo} name={detail.display_name} size="lg" />
                <div>
                  <div className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                    {detail.display_name}
                  </div>
                  <div style={{ color: "var(--dt-text-muted)" }}>{detail.job_title || "—"}</div>
                  <div className="mt-1">
                    <StatusBadge status={detail.status} />
                  </div>
                </div>
              </div>

              <DetailSection title="Contact">
                <DetailRow label="Email" value={detail.work_email || "—"} />
                <DetailRow label="Phone" value={detail.mobile_phone || "—"} />
              </DetailSection>

              <DetailSection title="Personal">
                <DetailRow label="Date of birth" value={detail.date_of_birth ? formatDate(detail.date_of_birth) : "—"} />
                <DetailRow label="Hire date" value={detail.hire_date ? formatDate(detail.hire_date) : "—"} />
              </DetailSection>

              {detail.business_partner_name && (
                <DetailSection title="Business Partner">
                  <DetailRow label="Name" value={detail.business_partner_name} />
                </DetailSection>
              )}

              {(detail.manager_name || detail.manager_email) && (
                <DetailSection title="Client Manager">
                  <DetailRow label="Name" value={detail.manager_name || "—"} />
                  <DetailRow label="Email" value={detail.manager_email || "—"} />
                </DetailSection>
              )}

              <DetailSection title="Client relationship(s)">
                {detail.client_relationships.length === 0 ? (
                  <p style={{ color: "var(--dt-text-muted)" }}>No authorized client relationship.</p>
                ) : (
                  <ul className="space-y-2">
                    {detail.client_relationships.map((r) => (
                      <li key={r.client_id} className="flex items-center justify-between">
                        <span>{r.client_name}</span>
                        {r.is_internal_bench && <BenchBadge />}
                      </li>
                    ))}
                  </ul>
                )}
                {detail.client_relationships.length > 1 && (
                  <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                    This employee is assigned to multiple clients you&apos;re authorized to view.
                  </p>
                )}
              </DetailSection>

              <DetailSection title="Work details">
                <DetailRow label="Work pattern" value={detail.work_pattern || "—"} />
                <DetailRow label="Public holiday calendar" value={detail.public_holiday_calendar || "—"} />
              </DetailSection>

              <DetailSection title="Leave balances">
                {balances.length === 0 ? (
                  <p style={{ color: "var(--dt-text-muted)" }}>No leave balance data.</p>
                ) : (
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {balances.map((b, i) => (
                      <div
                        key={i}
                        className="rounded-lg border p-3"
                        style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}
                      >
                        <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                          {b.leave_type_name}
                        </p>
                        <p className="mt-1 text-lg font-bold" style={{ color: "var(--dt-text-primary)" }}>
                          {b.balance} <span className="text-xs font-normal">{b.units}</span>
                        </p>
                        <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                          Used {b.used_year_to_date} {b.units} YTD · as of {formatDate(b.as_of_date)}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </DetailSection>

              <DetailSection title="Leave request history">
                {requests.length === 0 ? (
                  <p style={{ color: "var(--dt-text-muted)" }}>No leave requests.</p>
                ) : (
                  <ul className="space-y-2">
                    {requests.map((r) => (
                      <li
                        key={r.bamboo_request_id}
                        className="flex items-center justify-between rounded-lg border p-2.5"
                        style={{ borderColor: "var(--dt-border-base)" }}
                      >
                        <div>
                          <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                            {r.leave_type_name}
                          </p>
                          <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                            {formatDate(r.start_date)} – {formatDate(r.end_date)} · {r.amount} {r.units}
                          </p>
                        </div>
                        <LeaveStatusBadge status={r.status} />
                      </li>
                    ))}
                  </ul>
                )}
              </DetailSection>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function DetailSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h3 className="text-xs font-bold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
        {title}
      </h3>
      <div className="mt-2">{children}</div>
    </div>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--dt-border-base)" }}>
      <span style={{ color: "var(--dt-text-muted)" }}>{label}</span>
      <span style={{ color: "var(--dt-text-primary)" }}>{value}</span>
    </div>
  );
}

function formatDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
