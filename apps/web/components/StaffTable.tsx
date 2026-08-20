"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type LeaveBalance, type LeaveRequestItem, type Me, type StaffDetail, type StaffListItem } from "@/lib/api";
import { useIsMobile } from "@/lib/useIsMobile";
import { AuthErrorState } from "./AuthErrorState";
import { EmployeeAvatar } from "./ui/EmployeeAvatar";
import { BenchBadge, LeaveStatusBadge, NeedsReviewBadge, StatusBadge } from "./ui/Badge";
import { Combobox } from "./ui/Combobox";
import { EmptyState, ErrorState } from "./ui/EmptyState";
import { Pagination } from "./ui/Pagination";
import { SkeletonBlock, SkeletonTableRows } from "./ui/Skeleton";

type SortBy = "" | "name" | "role" | "client" | "dob";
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
  const activeRequestIdRef = useRef<string | null>(null);
  // Explicit click-away protected regions (desktop non-modal panel): a
  // click landing inside either of these never closes the panel, and a
  // click landing outside both AND outside the panel itself does. Kept
  // as two separate regions (not one "whole content column" boundary)
  // so blank whitespace between/around them still counts as a genuine
  // click-away.
  const tableRegionRef = useRef<HTMLDivElement>(null);
  const controlsRegionRef = useRef<HTMLDivElement>(null);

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
        ? `${r.display_name} ${r.job_title} ${r.client_name ?? ""} ${r.employee_number}`.toLowerCase()
        : `${r.display_name} ${r.job_title} ${r.employee_number}`.toLowerCase();
      return haystack.includes(q);
    });
  }, [rows, term, roleFilter, clientFilter, showClientContext]);

  const sorted = useMemo(() => {
    const by = sortBy || "name";
    const dir = sortBy ? sortDir : "asc";
    const factor = dir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      let cmp: number;
      if (by === "dob") {
        cmp = dobSortKey(a.date_of_birth) - dobSortKey(b.date_of_birth);
      } else {
        const va = by === "role" ? a.job_title : by === "client" ? a.client_name ?? "" : a.display_name;
        const vb = by === "role" ? b.job_title : by === "client" ? b.client_name ?? "" : b.display_name;
        cmp = va.localeCompare(vb, undefined, { sensitivity: "base", numeric: true });
      }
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
    activeRequestIdRef.current = employeeId;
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
        // Ignore a slow response for a row the user has since clicked away
        // from - without this, A's late-arriving fetch could overwrite B's
        // panel after a rapid A -> B -> C switch.
        if (activeRequestIdRef.current !== employeeId) return;
        setDetail(d);
        setBalances(b);
        setRequests(r);
      })
      .catch((err) => {
        if (activeRequestIdRef.current !== employeeId) return;
        setDetailError(err instanceof ApiError ? err.message : "Could not load team member details");
      });
  }

  function closeDetail() {
    activeRequestIdRef.current = null;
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

  const columnCount = (showClientContext ? 5 : 4);

  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Assigned Team
      </h1>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Team directory and contact details for everyone assigned to your account.
      </p>

      <div ref={controlsRegionRef}>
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
          <span aria-hidden="true" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Role
          </span>
          <Combobox
            label="Filter by role"
            value={roleFilter}
            onChange={(v) => {
              setRoleFilter(v);
              setPage(1);
            }}
            options={[{ value: "", label: "All roles" }, ...roles.map((r) => ({ value: r, label: r }))]}
            placeholder="All roles"
          />
        </div>
        {showClientContext && (
          <div>
            <span aria-hidden="true" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Client
            </span>
            <Combobox
              label="Filter by client"
              value={clientFilter}
              onChange={(v) => {
                setClientFilter(v);
                setPage(1);
              }}
              options={[{ value: "", label: "All clients" }, ...clients.map((c) => ({ value: c, label: c }))]}
              placeholder="All clients"
            />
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
      </div>

      <div ref={tableRegionRef}>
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
                      {row.employee_number && (
                        <span className="ml-1.5 font-normal" style={{ color: "var(--dt-text-muted)" }}>
                          #{row.employee_number}
                        </span>
                      )}
                    </p>
                    <p className="truncate text-sm" style={{ color: "var(--dt-text-muted)" }}>
                      {row.job_title || "—"}
                      {showClientContext && row.client_name ? ` · ${row.client_name}` : ""}
                    </p>
                    <div className="mt-1 flex items-center gap-1.5">
                      {row.classification === "internal_bench" && <BenchBadge />}
                      {row.classification === "needs_review" && <NeedsReviewBadge />}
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
                  <SortableTh label="DOB" column="dob" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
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
                          {row.employee_number && (
                            <span className="ml-1.5 font-normal" style={{ color: "var(--dt-text-muted)" }}>
                              #{row.employee_number}
                            </span>
                          )}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3">{row.job_title || "—"}</td>
                    {showClientContext && (
                      <td className="px-4 py-3">
                        {row.client_name || "—"}
                        {row.classification === "internal_bench" && <BenchBadge />}
                        {row.classification === "needs_review" && <NeedsReviewBadge />}
                      </td>
                    )}
                    <td className="px-4 py-3">{row.mobile_phone || "—"}</td>
                    <td className="px-4 py-3">
                      {row.date_of_birth ? (
                        <span aria-label={`Date of birth: ${formatDobShort(row.date_of_birth)}`}>
                          {formatDobShort(row.date_of_birth)}
                        </span>
                      ) : (
                        "—"
                      )}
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
      </div>

      {selectedId && (
        <StaffDetailPanel
          detail={detail}
          balances={balances}
          requests={requests}
          error={detailError}
          onClose={closeDetail}
          modal={isMobile}
          tableRegionRef={tableRegionRef}
          controlsRegionRef={controlsRegionRef}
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
      className="whitespace-nowrap px-4 py-3 font-semibold"
      style={{ color: "var(--dt-text-secondary)" }}
      aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}
    >
      <button type="button" onClick={() => onSort(column)} className="flex items-center gap-1">
        {label}
        <span
          aria-hidden="true"
          className="inline-block w-3 shrink-0 text-center"
          style={{ color: active ? "var(--dt-text-primary)" : "var(--dt-text-muted)" }}
        >
          {active ? (sortDir === "asc" ? "▲" : "▼") : "⇅"}
        </span>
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
  modal,
  tableRegionRef,
  controlsRegionRef,
}: {
  detail: StaffDetail | null;
  balances: LeaveBalance[];
  requests: LeaveRequestItem[];
  error: string | null;
  onClose: () => void;
  /** True only on mobile (<1024px), where a genuine full-screen modal
   *  drawer is appropriate. On desktop/tablet the panel is a non-modal
   *  docked aside so the table underneath stays fully clickable - fixes
   *  the "two clicks to switch rows" bug (a full-viewport backdrop was
   *  swallowing the first click on a different row before it could reach
   *  that row's own onClick handler). */
  modal: boolean;
  /** Explicit click-away protected regions (desktop only) - a click
   *  inside either one never closes the panel; a click outside both AND
   *  outside the panel itself does. */
  tableRegionRef: React.RefObject<HTMLDivElement | null>;
  controlsRegionRef: React.RefObject<HTMLDivElement | null>;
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
      if (!modal || e.key !== "Tab" || !panelRef.current) return;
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
  }, [onClose, modal]);

  // Click-away-to-close, desktop only (the mobile modal already has its
  // own full-screen backdrop onClick). Uses pointerdown (fires before
  // click, consistent mouse+touch ordering) and containment checks
  // against three explicit regions - the panel itself, the table/card
  // list, and the filters/search/sort/pagination controls - rather than
  // one broad "whole content column" boundary, so genuine blank
  // whitespace anywhere else in the page (below the table, beside cards,
  // page background) correctly closes the panel while a click on a row,
  // inside the panel, or on any control never does, regardless of
  // whether that control happens to be a link/input/native button.
  useEffect(() => {
    if (modal) return;
    function onPointerDown(e: PointerEvent) {
      const target = e.target as Node;
      if (panelRef.current?.contains(target)) return;
      if (tableRegionRef.current?.contains(target)) return;
      if (controlsRegionRef.current?.contains(target)) return;
      onClose();
    }
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [onClose, modal, tableRegionRef, controlsRegionRef]);

  const panel = (
    <div
      ref={panelRef}
      className={
        modal
          ? "flex h-full w-full max-w-md flex-col overflow-y-auto bg-white shadow-xl"
          : "flex h-full w-full max-w-md flex-col overflow-y-auto rounded-lg border bg-white shadow-lg"
      }
      style={modal ? undefined : { borderColor: "var(--dt-border-base)" }}
      onClick={(e) => e.stopPropagation()}
    >
      <div className="flex items-center justify-between border-b px-6 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Team member details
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
                <EmployeeAvatar employeeId={detail.employee_id} hasPhoto={detail.has_photo} name={detail.display_name} size="xl" />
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
                <DetailRow label="Employee ID" value={detail.employee_number || "—"} />
                <DetailRow label="Email" value={detail.work_email || "—"} />
                <DetailRow label="Phone" value={detail.mobile_phone || "—"} />
              </DetailSection>

              <DetailSection title="Personal">
                <DetailRow
                  label="Date of birth"
                  value={detail.date_of_birth ? formatDobShort(detail.date_of_birth) : "—"}
                />
                <DetailRow label="Hire date" value={detail.hire_date ? formatDate(detail.hire_date) : "—"} />
              </DetailSection>

              {detail.business_partner_name && (
                <DetailSection title="Business Partner">
                  <DetailRow label="Name" value={detail.business_partner_name} />
                </DetailSection>
              )}

              {/* Reporting Manager / Supervisor (BambooHR Reports To) -
                  a distinct relationship from Client Manager (per-client
                  engagement, sourced from Client Details). Never label
                  this section "Client Manager". */}
              {(detail.manager_name || detail.manager_email) && (
                <DetailSection title="Reporting Manager">
                  <DetailRow label="Name" value={detail.manager_name || "—"} />
                  <DetailRow label="Email" value={detail.manager_email || "—"} />
                  <DetailRow label="Employee ID" value={detail.manager_employee_number || "—"} />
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
                        {r.classification === "internal_bench" && <BenchBadge />}
                        {r.classification === "needs_review" && <NeedsReviewBadge />}
                      </li>
                    ))}
                  </ul>
                )}
                {detail.client_relationships.length > 1 && (
                  <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                    This team member is assigned to multiple clients you&apos;re authorized to view.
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
  );

  if (modal) {
    return (
      <div
        className="fixed inset-0 z-50 flex justify-end bg-black/30"
        role="dialog"
        aria-modal="true"
        aria-label="Team member details"
        onClick={onClose}
      >
        {panel}
      </div>
    );
  }

  // Non-modal: a docked side panel, not an overlay dialog. The table
  // beneath and to the left stays fully interactive so clicking a
  // different row switches the panel's contents in one click.
  return (
    <div
      className="fixed right-4 flex"
      role="region"
      aria-label="Team member details"
      style={{ top: "calc(var(--dt-header-height) + 0.5rem)", bottom: "0.5rem", zIndex: "var(--dt-z-panel)" }}
    >
      {panel}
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

// Privacy: date of birth is never shown with a year anywhere in this UI
// (table, mobile card, drawer, aria-labels) - only month and day.
function formatDobShort(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
}

// Sort key ignores year entirely so a December birthday doesn't sort after
// a January birthday just because the underlying year differs.
function dobSortKey(iso: string | null | undefined): number {
  if (!iso) return Number.POSITIVE_INFINITY;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return Number.POSITIVE_INFINITY;
  return d.getUTCMonth() * 31 + d.getUTCDate();
}
