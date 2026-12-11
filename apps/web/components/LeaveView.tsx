"use client";

import { HelpLink } from "@/components/help/HelpLink";
import { useEffect, useMemo, useRef, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { useMe } from "@/lib/MeContext";
import { api, ApiError, type RecentRequestRow, type TeamBalanceRow } from "@/lib/api";
import { usePrefersReducedMotion } from "@/lib/usePrefersReducedMotion";
import {
  balanceSummaryByType,
  buildDonuts,
  capacityPlanning30d,
  clientRequestBreakdown,
  colorForType,
  computeKpis,
  defaultRecentRequestsView,
  downloadCsv,
  leaveTypeDistribution,
  monthlyLeaveRequestTrend,
  requestsToCsv,
  STATUS_FILTER_OPTIONS,
  statusBreakdown,
  teamBalancesToCsv,
  formatLeaveAmount,
  totalBalanceHours,
} from "@/lib/leaveDashboardMath";
import { AuthErrorState } from "./AuthErrorState";
import { EmployeeAvatar } from "./ui/EmployeeAvatar";
import { LeaveStatusBadge } from "./ui/Badge";
import { Combobox, CONTROL_HEIGHT_CLS } from "./ui/Combobox";
import { AnalyticsIcon, RequestsIcon, TeamMemberIcon } from "./leaveIcons";
import { EmptyState, ErrorState } from "./ui/EmptyState";
import { Pagination } from "./ui/Pagination";
import { SkeletonBlock } from "./ui/Skeleton";
import { LeaveApprovalsPanel } from "./leave/LeaveApprovalsPanel";
import { RequestApprovalDrawer } from "./leave/RequestApprovalDrawer";
import { ApprovalSourceCell, approverText, ORIGIN_LABEL, SyntheticBadge } from "./leave/ApprovalProvenance";
import { useUrlSubtab } from "@/lib/useUrlSubtab";
import { useIsMobile } from "@/lib/useIsMobile";
import { canShowLeaveApprovals, useLeaveApprovalCount } from "@/lib/useLeaveApprovalCount";
import { useLeaveNotifications } from "@/lib/useLeaveNotifications";

const LEAVE_TABS = ["overview", "approvals"] as const;
type LeaveTab = (typeof LEAVE_TABS)[number];

type TeamSortBy = "name" | "client" | "total";
type ReqSortBy = "name" | "client" | "type" | "start" | "end" | "amount" | "duration" | "status" | "approval";

// v2.29.0 Approval Source filter. "none" = pending / cancelled (no decision).
const APPROVAL_SOURCE_OPTIONS = [
  { value: "", label: "All sources" },
  { value: "customer_portal", label: ORIGIN_LABEL.customer_portal },
  { value: "bamboohr", label: ORIGIN_LABEL.bamboohr },
  { value: "unverified", label: ORIGIN_LABEL.unverified },
  { value: "none", label: "No decision yet" },
];
type SortDir = "asc" | "desc";

const PAGE_SIZE_OPTIONS = [10, 25, 50, 100];

const LEAVE_UI_STYLES = `
  .leave-alive {
    --leave-orange: #f97316;
    --leave-orange-deep: #c2410c;
    --leave-amber: #fbbf24;
    --leave-coral: #fb7185;
    --leave-teal: #14b8a6;
    --leave-blue: #3b82f6;
    position: relative;
  }

  .leave-alive .leave-hero {
    position: relative;
    overflow: hidden;
    padding: 1.4rem;
    border: 1px solid rgba(249, 115, 22, .16);
    border-radius: 1.25rem;
    background:
      radial-gradient(circle at 88% 18%, rgba(251, 191, 36, .20), transparent 18rem),
      linear-gradient(120deg, rgba(255,255,255,.96), rgba(255,247,237,.92));
    box-shadow: 0 22px 60px rgba(124, 45, 18, .075);
  }

  .leave-alive .leave-hero::after {
    content: "";
    position: absolute;
    inset: 0;
    pointer-events: none;
    background: linear-gradient(105deg, transparent 20%, rgba(255,255,255,.75) 42%, transparent 62%);
    transform: translateX(-120%);
    animation: leave-sheen 10s ease-in-out infinite;
  }

  .leave-alive .leave-kicker {
    display: inline-flex;
    align-items: center;
    gap: .45rem;
    margin-bottom: .45rem;
    color: var(--leave-orange-deep);
    font-size: .68rem;
    font-weight: 800;
    letter-spacing: .15em;
    text-transform: uppercase;
  }

  .leave-alive .leave-live-dot {
    width: .48rem;
    height: .48rem;
    border-radius: 999px;
    background: var(--leave-orange);
    box-shadow: 0 0 0 0 rgba(249, 115, 22, .34);
    animation: leave-pulse 2.4s ease-out infinite;
  }

  .leave-alive .leave-hero-title {
    font-size: clamp(1.45rem, 2.4vw, 2.15rem);
    letter-spacing: -.035em;
  }

  .leave-alive .leave-hero-title span {
    background: linear-gradient(95deg, var(--leave-orange-deep), var(--leave-orange) 50%, #d29b00);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
  }

  .leave-alive .leave-actions { position: relative; z-index: 2; }
  .leave-alive .leave-action {
    min-height: 2.45rem;
    border-radius: .78rem;
    transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease;
  }
  .leave-alive .leave-action:hover:not(:disabled) { transform: translateY(-2px); }
  .leave-alive .leave-action-primary {
    background: linear-gradient(100deg, var(--leave-orange-deep), var(--leave-orange) 60%, #e7a80c) !important;
    box-shadow: 0 10px 24px rgba(234, 88, 12, .19);
  }
  .leave-alive .leave-action-primary:hover:not(:disabled) { box-shadow: 0 14px 30px rgba(234, 88, 12, .26); }

  .leave-alive .leave-summary {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: .75rem;
  }

  .leave-alive .leave-summary-chip {
    position: relative;
    overflow: hidden;
    min-height: 4.4rem;
    border-radius: 1rem;
    background: linear-gradient(145deg, rgba(255,255,255,.98), rgba(255,250,245,.92));
    box-shadow: 0 12px 35px rgba(124, 45, 18, .055);
    transition: transform 180ms ease, box-shadow 180ms ease;
    animation: leave-rise 560ms both;
    animation-delay: var(--leave-delay, 0ms);
  }
  .leave-alive .leave-summary-chip::after {
    content: "";
    position: absolute;
    right: -1.25rem;
    bottom: -1.5rem;
    width: 4rem;
    height: 4rem;
    border: 1px solid color-mix(in srgb, var(--chip-accent, var(--leave-orange)) 35%, transparent);
    border-radius: 999px;
  }
  .leave-alive .leave-summary-chip:hover { transform: translateY(-3px); box-shadow: 0 17px 42px rgba(124, 45, 18, .09); }

  .leave-alive .leave-section-title { margin-bottom: .2rem; letter-spacing: -.02em; }
  .leave-alive .leave-section-line {
    width: 3.2rem;
    height: .18rem;
    margin-top: .55rem;
    border-radius: 999px;
    background: linear-gradient(90deg, var(--leave-orange), var(--leave-amber), transparent);
  }

  .leave-alive .dt-card {
    border-color: rgba(124, 45, 18, .11);
    border-radius: 1rem;
    box-shadow: 0 14px 40px rgba(88, 40, 14, .055);
    transition: box-shadow 220ms ease, border-color 220ms ease;
  }
  .leave-alive .dt-card:hover { border-color: rgba(249, 115, 22, .20); box-shadow: 0 18px 46px rgba(88, 40, 14, .075); }

  .leave-alive input, .leave-alive select { transition: border-color 160ms ease, box-shadow 160ms ease; }
  .leave-alive input:focus, .leave-alive select:focus {
    outline: none;
    border-color: rgba(249, 115, 22, .65) !important;
    box-shadow: 0 0 0 3px rgba(249, 115, 22, .12);
  }

  .leave-alive tbody tr { transition: background 150ms ease, transform 150ms ease; }
  .leave-alive tbody tr:hover { background: rgba(255, 247, 237, .82); }

  .leave-alive .leave-donut {
    box-shadow: 0 0 0 7px rgba(249,115,22,.035), 0 9px 22px rgba(124,45,18,.08);
    animation: leave-donut-in 800ms cubic-bezier(.2,.8,.2,1) both;
  }
  .leave-alive .leave-donut-card { background: linear-gradient(145deg, #fff, #fffaf5); transition: transform 180ms ease; }
  .leave-alive .leave-donut-card:hover { transform: translateY(-3px); }

  .leave-alive .leave-analytics-grid > * { animation: leave-rise 620ms both; }
  .leave-alive .leave-analytics-grid > *:nth-child(2) { animation-delay: 70ms; }
  .leave-alive .leave-analytics-grid > *:nth-child(3) { animation-delay: 140ms; }
  .leave-alive .leave-analytics-grid > *:nth-child(4) { animation-delay: 210ms; }
  .leave-alive .leave-analytics-grid > *:nth-child(5) { animation-delay: 280ms; }
  .leave-alive .leave-analytics-grid > *:nth-child(6) { animation-delay: 350ms; }

  .leave-alive .leave-bar-track { background: linear-gradient(90deg, rgba(249,115,22,.06), rgba(251,191,36,.09)); }
  .leave-alive .leave-bar-fill {
    position: relative;
    overflow: hidden;
    background: linear-gradient(90deg, color-mix(in srgb, var(--bar-color) 82%, #fff), var(--bar-color)) !important;
    transform-origin: left;
    animation: leave-grow-x 850ms cubic-bezier(.2,.8,.2,1) both;
  }
  .leave-alive .leave-bar-fill::after {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(90deg, transparent, rgba(255,255,255,.55), transparent);
    transform: translateX(-110%);
    animation: leave-bar-shimmer 4.8s ease-in-out infinite;
  }

  .leave-alive .leave-capacity-bar, .leave-alive .leave-trend-bar {
    transform-origin: bottom;
    animation: leave-grow-y 720ms cubic-bezier(.2,.8,.2,1) both;
    transition: filter 160ms ease, transform 160ms ease;
  }
  .leave-alive .leave-capacity-bar:hover, .leave-alive .leave-trend-bar:hover { filter: saturate(1.18) brightness(1.03); transform: scaleY(1.04); }

  @keyframes leave-pulse { 70%, 100% { box-shadow: 0 0 0 9px rgba(249,115,22,0); } }
  @keyframes leave-sheen { 0%, 70% { transform: translateX(-120%); } 88%, 100% { transform: translateX(120%); } }
  @keyframes leave-rise { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
  @keyframes leave-grow-x { from { transform: scaleX(0); } to { transform: scaleX(1); } }
  @keyframes leave-grow-y { from { opacity: .35; transform: scaleY(.08); } to { opacity: 1; transform: scaleY(1); } }
  @keyframes leave-donut-in { from { opacity: .2; transform: rotate(-45deg) scale(.88); } to { opacity: 1; transform: none; } }
  @keyframes leave-bar-shimmer { 0%, 62% { transform: translateX(-110%); } 90%, 100% { transform: translateX(110%); } }

  @media (max-width: 1024px) { .leave-alive .leave-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  @media (max-width: 640px) {
    .leave-alive .leave-hero { padding: 1.1rem; }
    .leave-alive .leave-summary { grid-template-columns: 1fr; }
    .leave-alive .leave-summary-chip { min-height: auto; }
  }
  @media (prefers-reduced-motion: reduce) {
    .leave-alive *, .leave-alive *::before, .leave-alive *::after {
      animation-duration: .01ms !important;
      animation-iteration-count: 1 !important;
      scroll-behavior: auto !important;
      transition-duration: .01ms !important;
    }
  }
`;

/**
 * The real Leave Management Dashboard (docs/qa/CORE_UI_PARITY.md "Leave"),
 * replacing the earlier dropdown-first single-employee view. Reproduces
 * legacy's dt.leave.js structure: KPI row, a Team Balances table with a
 * donut-chart drill-down, and a Recent Requests table that shows data for
 * every visible employee immediately - never gated behind a selection.
 * Two bulk endpoints (GET /leave/team-balances, GET /leave/recent-requests)
 * back the whole page - no per-employee requests.
 */
export function LeaveView() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();
  const { me } = useMe();
  // Team Member Leave Approval (v2.28.0): the tab exists only when the API
  // says this (real, non-View-As) user may approve leave.
  const showApprovals = canShowLeaveApprovals(me);
  const approvalCount = useLeaveApprovalCount();
  const { unread: approvalNew } = useLeaveNotifications();
  const [requestedTab, setTab] = useUrlSubtab<LeaveTab>("tab", LEAVE_TABS, "overview");
  const tab: LeaveTab = showApprovals ? requestedTab : "overview";

  const [teamRows, setTeamRows] = useState<TeamBalanceRow[]>([]);
  const [requests, setRequests] = useState<RecentRequestRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  // Bounded by default (backend's default recent window) - the full,
  // ever-growing history is an explicit opt-in (RecentRequestsSection's
  // "Load full history" action) since fetching it unconditionally hit
  // 880KB/7.8s live on Dev's current data volume.
  const [fullHistory, setFullHistory] = useState(false);
  const [loadingFullHistory, setLoadingFullHistory] = useState(false);

  useEffect(() => {
    if (authLoading || !headers) {
      if (!authLoading) setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setAuthError(null);
    Promise.all([api.getTeamBalances(headers), api.getRecentRequests(headers, fullHistory ? 0 : undefined)])
      .then(([balances, reqs]) => {
        if (cancelled) return;
        setTeamRows(balances);
        setRequests(reqs);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) setAuthError(err);
        else setError(err instanceof ApiError ? err.message : "Could not load the leave dashboard");
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
          setLoadingFullHistory(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [headers, authLoading, reloadKey, fullHistory]);

  // "all" = Portal Administrator or Organisation-wide Viewer - both see
  // every external client's leave data, so both want the client column
  // (see StaffTable.tsx for the same rationale).
  const isAdmin = me?.client_scope_kind === "all";
  const clientNames = useMemo(
    () => Array.from(new Set([...teamRows.map((r) => r.client_name), ...requests.map((r) => r.client_name)].filter((c): c is string => !!c))).sort(),
    [teamRows, requests]
  );
  const showClientContext = isAdmin || clientNames.length > 1;

  // v2.30.0: synthetic DEV test requests are listed (labelled) in Recent
  // Requests but never counted in the figures, analytics or the export.
  const genuineRequests = useMemo(() => requests.filter((r) => !r.synthetic), [requests]);
  const syntheticCount = requests.length - genuineRequests.length;
  const kpis = useMemo(() => computeKpis(genuineRequests, teamRows), [genuineRequests, teamRows]);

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
    <div className="leave-alive mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <style>{LEAVE_UI_STYLES}</style>
      <div className="leave-hero flex flex-wrap items-center justify-between gap-5">
        <div>
          <p className="leave-kicker"><span className="leave-live-dot" aria-hidden="true" /> Workforce visibility</p>
          <h1 className="leave-hero-title font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Leave Management <span>Dashboard</span>
          </h1>
          <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }} data-testid="leave-hero-subtitle">
            {/* v2.28.0: approvers (never during View-As - canShowLeaveApprovals is
                false there) can act on pending requests; everyone else is read-only. */}
            {showApprovals
              ? "Leave balances and request history for the team assigned to you. You can approve or reject pending leave requests in Leave Approvals."
              : "Leave balances and request history for the team assigned to you. Read-only."}
          </p>
        </div>
        <div className="leave-actions flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setReloadKey((k) => k + 1)}
            className="leave-action rounded-md border px-3 py-1.5 text-sm font-medium"
            style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
          >
            ↻ Refresh
          </button>
          <button
            type="button"
            disabled={genuineRequests.length === 0}
            onClick={() =>
              downloadCsv(`leave_mi_dashboard_${new Date().toISOString().slice(0, 10)}.csv`, requestsToCsv(genuineRequests))
            }
            className="leave-action leave-action-primary rounded-md px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40"
            style={{ background: "var(--dt-brand-red)" }}
          >
            ⬇ Export Report
          </button>
        </div>
      </div>

      {showApprovals && (
        <div role="tablist" aria-label="Leave sections" className="mt-5 flex gap-2">
          {(
            [
              ["overview", "Overview"],
              ["approvals", "Leave Approvals"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              role="tab"
              id={`leave-tab-${value}`}
              aria-selected={tab === value}
              aria-controls={`leave-panel-${value}`}
              onClick={() => setTab(value)}
              className="inline-flex items-center gap-2 rounded-full border px-4 py-1.5 text-sm font-medium"
              style={
                tab === value
                  ? { background: "var(--dt-pill-active-bg)", borderColor: "var(--dt-pill-active-border)", color: "var(--dt-pill-active-text)" }
                  : { borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }
              }
            >
              {label}
              {value === "approvals" && approvalCount > 0 && (
                <span
                  className="rounded-full px-1.5 text-[11px] font-semibold"
                  style={{ background: "var(--dt-status-danger-bg)", color: "var(--dt-status-danger-text)" }}
                >
                  <span aria-hidden="true">{approvalCount > 99 ? "99+" : approvalCount} pending</span>
                  <span className="sr-only">, {approvalCount} pending</span>
                </span>
              )}
              {value === "approvals" && approvalNew > 0 && (
                <span
                  data-testid="leave-approvals-new-count"
                  className="rounded-full px-1.5 text-[11px] font-semibold"
                  style={{ background: "var(--dt-brand-orange)", color: "#fff" }}
                >
                  <span aria-hidden="true">{approvalNew > 99 ? "99+" : approvalNew} new</span>
                  <span className="sr-only">, {approvalNew} new</span>
                </span>
              )}
            </button>
          ))}
        </div>
      )}

      {tab === "approvals" ? (
        <div role="tabpanel" id="leave-panel-approvals" aria-labelledby="leave-tab-approvals">
          <LeaveApprovalsPanel />
        </div>
      ) : loading ? (
        <div className="mt-6 space-y-4">
          <div className="flex flex-wrap gap-2">
            {Array.from({ length: 8 }).map((_, i) => (
              <SkeletonBlock key={i} className="h-9 w-28" />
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
        <div
          id="leave-panel-overview"
          role={showApprovals ? "tabpanel" : undefined}
          aria-labelledby={showApprovals ? "leave-tab-overview" : undefined}
        >
          <CompactSummaryStrip kpis={kpis} />
          {syntheticCount > 0 && (
            <p
              data-testid="synthetic-excluded-note"
              className="mt-2 rounded-md border border-dashed px-3 py-1.5 text-xs"
              style={{ borderColor: "var(--dt-brand-orange)", color: "var(--dt-text-secondary)" }}
            >
              {syntheticCount} synthetic test {syntheticCount === 1 ? "request is" : "requests are"} listed in Recent Requests
              but not counted in these figures, balances, analytics or the export.
            </p>
          )}
          <TeamBalancesSection rows={teamRows} showClientContext={showClientContext} kpis={kpis} />
          <RecentRequestsSection
            rows={requests}
            showClientContext={showClientContext}
            fullHistory={fullHistory}
            loadingFullHistory={loadingFullHistory}
            onLoadFullHistory={() => {
              setLoadingFullHistory(true);
              setFullHistory(true);
            }}
          />
          <AnalyticsSection teamRows={teamRows} requests={genuineRequests} />
        </div>
      )}
    </div>
  );
}

// ---------------- Compact summary strip ----------------
// Replaces the old full-height KPI card grid, which pushed the two
// operational tables (Leave Balance by Team Member, Recent Requests)
// below the fold - the business-preferred order puts those two first
// (UAT remediation Gate 3 item 2). Same computeKpis() formulas, just a
// single-row band of small chips instead of eight large cards.

function CompactSummaryStrip({ kpis }: { kpis: ReturnType<typeof computeKpis> }) {
  const chips: { value: string | number; label: string; accent?: string }[] = [
    { value: kpis.pendingCount, label: "Pending", accent: "#ffc107" },
    { value: kpis.onLeaveToday, label: "On leave today", accent: "#0dcaf0" },
    { value: kpis.upcoming30, label: "Upcoming (30d)" },
    { value: kpis.negativeBalance, label: "Negative balance", accent: "#dc3545" },
    { value: kpis.activeTeamMembers, label: "Active team members" },
    { value: kpis.totalRequests, label: "Total requests", accent: "#0d6efd" },
    { value: `${kpis.approvalRate}%`, label: "Approval rate", accent: "#198754" },
    { value: `${kpis.avgAmountHours}h`, label: `Avg leave taken (span ${kpis.avgSpanDays} cal. days)` },
  ];
  return (
    <div className="leave-summary mt-6" role="group" aria-label="Leave summary">
      {chips.map((c, index) => (
        <div
          key={c.label}
          className="dt-card leave-summary-chip flex items-center gap-3 px-4 py-3"
          style={{
            borderLeft: `3px solid ${c.accent ?? "var(--leave-orange)"}`,
            "--chip-accent": c.accent ?? "var(--leave-orange)",
            "--leave-delay": `${index * 45}ms`,
          } as React.CSSProperties}
        >
          <span className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {c.value}
          </span>
          <span className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            {c.label}
          </span>
        </div>
      ))}
    </div>
  );
}

// ---------------- Team Balances + drill-down ----------------

function TeamBalancesSection({
  rows,
  showClientContext,
  kpis,
}: {
  rows: TeamBalanceRow[];
  showClientContext: boolean;
  kpis: ReturnType<typeof computeKpis>;
}) {
  const [search, setSearch] = useState("");
  const [clientFilter, setClientFilter] = useState("");
  const [sortBy, setSortBy] = useState<TeamSortBy>("name");
  const [sortDir, setSortDir] = useState<SortDir>("asc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const clients = useMemo(() => Array.from(new Set(rows.flatMap((r) => r.clients.map((c) => c.name)))).sort(), [rows]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (clientFilter && !r.clients.some((c) => c.name === clientFilter)) return false;
      if (q) {
        // Match the rendered name plus the raw legal + preferred names, so
        // a person shown by their Preferred Name is still found by their
        // legal first/last/full name (and vice versa), and by Employee ID.
        const haystack = `${r.employee_name} ${r.first_name} ${r.last_name} ${r.preferred_name} ${r.employee_number}`.toLowerCase();
        if (!haystack.includes(q)) return false;
      }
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
      <div>
        <h2 className="leave-section-title flex items-center gap-2 text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          <TeamMemberIcon />
          Leave Balances by Team Member
        </h2>
        <HelpLink article="leave-balances" about="Leave balances" />
        <div className="leave-section-line" aria-hidden="true" />
      </div>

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
                className={`${CONTROL_HEIGHT_CLS} w-full min-w-0 max-w-full rounded-md border px-3 text-sm sm:w-56`}
                style={{ borderColor: "var(--dt-border-medium)" }}
              />
            </div>
            {showClientContext && (
              <div>
                <span aria-hidden="true" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
                  Client
                </span>
                <Combobox
                  label="Filter team balances by client"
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
            {(search || clientFilter) && (
              <button
                type="button"
                onClick={() => {
                  setSearch("");
                  setClientFilter("");
                  setPage(1);
                }}
                className={`${CONTROL_HEIGHT_CLS} rounded-md border px-3 text-sm font-medium`}
                style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
              >
                Clear
              </button>
            )}
            <button
              type="button"
              disabled={sorted.length === 0}
              onClick={() => downloadCsv(`employee_leave_balances_${new Date().toISOString().slice(0, 10)}.csv`, teamBalancesToCsv(sorted))}
              className={`${CONTROL_HEIGHT_CLS} ml-auto rounded-md border px-3 text-sm font-medium disabled:opacity-40`}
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
            <div className="mt-4 max-h-[460px] overflow-auto rounded-lg border" data-tour="leave-balances" style={{ borderColor: "var(--dt-border-base)" }}>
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
                          <EmployeeAvatar employeeId={row.employee_id} hasPhoto={row.has_photo} name={row.employee_name} size="sm" />
                          <span className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                            {row.employee_name || "—"}
                          </span>
                        </div>
                      </td>
                      {showClientContext && <td className="px-3 py-2">{row.client_name || "—"}</td>}
                      <td className="px-3 py-2 font-medium">
                        {row.balances.length === 0 ? (
                          <span className="font-normal italic" style={{ color: "var(--dt-text-muted)" }}>
                            No leave balance available
                          </span>
                        ) : (
                          `${totalBalanceHours(row).toFixed(2)}h`
                        )}
                      </td>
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

        <div className="dt-card flex min-h-105 flex-col p-4 lg:col-span-5">
          {!selectedRow ? <BalanceDrilldownEmptyState kpis={kpis} /> : <EmployeeBreakdown row={selectedRow} />}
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
    <th
      className="whitespace-nowrap px-3 py-2 font-semibold"
      style={{ color: "var(--dt-text-secondary)" }}
      aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}
    >
      <button type="button" onClick={() => onSort(column)} className="flex items-center gap-1">
        {label}
        <SortIcon active={active} dir={sortDir} />
      </button>
    </th>
  );
}

/** Fixed-width icon slot so a header's rendered width never changes
 *  between not-sorted/asc/desc states - a conditionally-rendered
 *  indicator span was exactly what made column widths shift on repeated
 *  sort clicks. A visible neutral glyph (not near-invisible) marks an
 *  inactive-but-sortable column; the real ▲/▼ marks the active one. */
function SortIcon({ active, dir }: { active: boolean; dir: SortDir }) {
  return (
    <span
      aria-hidden="true"
      className="inline-block w-3 shrink-0 text-center"
      style={{ color: active ? "var(--dt-text-primary)" : "var(--dt-text-muted)" }}
    >
      {active ? (dir === "asc" ? "▲" : "▼") : "⇅"}
    </span>
  );
}

function BalanceDrilldownEmptyState({ kpis }: { kpis: ReturnType<typeof computeKpis> }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center text-center">
      <div
        className="mb-3 flex h-14 w-14 items-center justify-center rounded-full text-2xl"
        style={{ background: "var(--dt-surface-100)" }}
        aria-hidden="true"
      >
        👤
      </div>
      <p className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Select a team member
      </p>
      <p className="mt-1 max-w-xs text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Click a row on the left to see their total balance, balance by leave type, usage, and a chart breakdown.
      </p>
      <div className="mt-5 grid w-full max-w-xs grid-cols-2 gap-2 text-left">
        <div className="rounded-lg border p-2.5" style={{ borderColor: "var(--dt-border-base)" }}>
          <p className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {kpis.activeTeamMembers}
          </p>
          <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Team members with balances
          </p>
        </div>
        <div className="rounded-lg border p-2.5" style={{ borderColor: "var(--dt-border-base)" }}>
          <p className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {kpis.negativeBalance}
          </p>
          <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            With a negative balance
          </p>
        </div>
      </div>
    </div>
  );
}

function EmployeeBreakdown({ row }: { row: TeamBalanceRow }) {
  const donuts = useMemo(() => buildDonuts(row), [row]);
  const total = totalBalanceHours(row);

  return (
    <div>
      <div className="flex items-center gap-3">
        <EmployeeAvatar employeeId={row.employee_id} hasPhoto={row.has_photo} name={row.employee_name} size="md" />
        <div>
          <p className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {row.employee_name || "—"}
          </p>
          <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            {row.employee_number && <>Employee ID: {row.employee_number} · </>}
            Client: {row.client_name || "—"} · Types: {row.balances.length}
          </p>
        </div>
        <p className="ml-auto text-lg font-bold" style={{ color: "var(--dt-text-primary)" }}>
          {row.balances.length === 0 ? (
            <span className="text-sm font-normal italic" style={{ color: "var(--dt-text-muted)" }}>
              No leave balance available
            </span>
          ) : (
            `${total.toFixed(2)}h`
          )}
        </p>
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3">
        {donuts.map((d) => (
          <div key={d.typeName} className="leave-donut-card flex flex-col items-center rounded-lg border p-3 text-center" style={{ borderColor: "var(--dt-border-base)" }}>
            <div
              className="leave-donut relative flex h-20 w-20 items-center justify-center rounded-full"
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
              <th className="px-2 py-1.5 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Accrued</th>
              <th className="px-2 py-1.5 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Taken</th>
              <th className="px-2 py-1.5 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Scheduled</th>
              <th className="px-2 py-1.5 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Current Balance</th>
              <th className="px-2 py-1.5 font-semibold" style={{ color: "var(--dt-text-secondary)" }}>Available Balance</th>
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
                  <td className="px-2 py-1.5">{formatLeaveAmount(b.time_accrued, b.units)}</td>
                  <td className="px-2 py-1.5">{formatLeaveAmount(b.used_year_to_date, b.units)}</td>
                  <td className="px-2 py-1.5">{formatLeaveAmount(b.time_scheduled, b.units)}</td>
                  <td className="px-2 py-1.5 font-semibold">{formatLeaveAmount(b.balance, b.units)}</td>
                  <td className="px-2 py-1.5">{formatLeaveAmount(b.available_balance, b.units)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------- Recent Requests ----------------

function RecentRequestsSection({
  rows,
  showClientContext,
  fullHistory,
  loadingFullHistory,
  onLoadFullHistory,
}: {
  rows: RecentRequestRow[];
  showClientContext: boolean;
  fullHistory: boolean;
  loadingFullHistory: boolean;
  onLoadFullHistory: () => void;
}) {
  const [search, setSearch] = useState("");
  const [clientFilter, setClientFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [detail, setDetail] = useState<RecentRequestRow | null>(null);
  const [sortBy, setSortBy] = useState<ReqSortBy | null>(null);
  const [sortDir, setSortDir] = useState<SortDir>("asc");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const clients = useMemo(() => Array.from(new Set(rows.flatMap((r) => r.clients.map((c) => c.name)))).sort(), [rows]);
  const types = useMemo(() => Array.from(new Set(rows.map((r) => r.leave_type_name))).sort(), [rows]);

  const hasActiveFilters = Boolean(search || clientFilter || typeFilter || statusFilter || sourceFilter);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows.filter((r) => {
      if (clientFilter && !r.clients.some((c) => c.name === clientFilter)) return false;
      if (typeFilter && r.leave_type_name !== typeFilter) return false;
      if (statusFilter && r.status.toLowerCase() !== statusFilter) return false;
      if (sourceFilter && (r.approval?.origin ?? "none") !== sourceFilter) return false;
      if (q) {
        // Match the rendered name plus the raw legal + preferred names, so
        // a person shown by their Preferred Name is still found by their
        // legal first/last/full name (and vice versa), and by Employee ID.
        // v2.29.0: also the approver's name, when the API shows it to this viewer.
        const haystack = `${r.employee_name} ${r.first_name} ${r.last_name} ${r.preferred_name} ${r.employee_number} ${r.approval?.approver_name ?? ""}`.toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });
  }, [rows, search, clientFilter, typeFilter, statusFilter, sourceFilter]);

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
          case "amount":
            return r.amount;
          case "duration":
            return r.duration_days;
          case "status":
            return r.status;
          case "approval":
            return r.approval ? `${r.approval.origin_label} ${approverText(r.approval)}` : "";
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

  // v2.30.0 mobile fix: the table is ~1,175px wide. On a narrow screen a
  // horizontal scroll position (e.g. after reading the Approval Source
  // column) used to survive filtering/paging, leaving only "—" and a small
  // button in view - Recent Requests looked blank. Phones now get cards
  // (below md) and the table's scroll position is reset on every change.
  const tableScrollRef = useRef<HTMLDivElement>(null);
  // Only one layout is rendered (md = 768px), so assistive technology never
  // meets the same request twice.
  const wide = !useIsMobile(768);
  useEffect(() => {
    if (tableScrollRef.current) {
      tableScrollRef.current.scrollLeft = 0;
      tableScrollRef.current.scrollTop = 0;
    }
  }, [search, clientFilter, typeFilter, statusFilter, sourceFilter, sortBy, sortDir, clampedPage, pageSize]);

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
    setSourceFilter("");
    setPage(1);
  }

  return (
    <section className="mt-8" aria-label="Recent leave requests">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="leave-section-title flex items-center gap-2 text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            <RequestsIcon />
            Recent Requests
          </h2>
          <div className="leave-section-line" aria-hidden="true" />
        </div>
        {!fullHistory && (
          <button
            type="button"
            onClick={onLoadFullHistory}
            disabled={loadingFullHistory}
            className="rounded-md border px-3 py-1.5 text-sm font-medium disabled:opacity-50"
            style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
          >
            {loadingFullHistory ? "Loading…" : "Showing last 90 days · Load full history"}
          </button>
        )}
      </div>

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
              placeholder="Name or approver…"
              className={`${CONTROL_HEIGHT_CLS} w-full min-w-0 max-w-full rounded-md border px-3 text-sm sm:w-56`}
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
          </div>
          {showClientContext && (
            <div>
              <span aria-hidden="true" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
                Client
              </span>
              <Combobox
                label="Filter requests by client"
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
          <div>
            <span aria-hidden="true" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Type
            </span>
            <Combobox
              label="Filter by leave type"
              value={typeFilter}
              onChange={(v) => {
                setTypeFilter(v);
                setPage(1);
              }}
              options={[{ value: "", label: "All types" }, ...types.map((t) => ({ value: t, label: t }))]}
              placeholder="All types"
            />
          </div>
          <div>
            <span aria-hidden="true" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Status
            </span>
            <Combobox
              label="Filter by status"
              value={statusFilter}
              onChange={(v) => {
                setStatusFilter(v);
                setPage(1);
              }}
              options={[
                { value: "", label: "All statuses" },
                ...STATUS_FILTER_OPTIONS.map((s) => ({ value: s, label: s.charAt(0).toUpperCase() + s.slice(1) })),
              ]}
              placeholder="All statuses"
            />
          </div>
          <div>
            <span aria-hidden="true" className="mb-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
              Approval Source
            </span>
            <Combobox
              label="Filter by approval source"
              value={sourceFilter}
              onChange={(v) => {
                setSourceFilter(v);
                setPage(1);
              }}
              options={APPROVAL_SOURCE_OPTIONS}
              placeholder="All sources"
            />
          </div>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={resetFilters}
              className={`${CONTROL_HEIGHT_CLS} rounded-md border px-3 text-sm font-medium`}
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
          <>
          {!wide && (
          <ul className="mt-4 space-y-2" aria-label="Recent leave requests" data-testid="recent-requests-cards">
            {pageRows.map((r) => (
              <li
                key={r.bamboo_request_id}
                className="rounded-lg border p-3"
                style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-white)" }}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="break-words text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                      {r.employee_name || "—"}
                    </p>
                    {showClientContext && r.client_name && (
                      <p className="break-words text-xs" style={{ color: "var(--dt-text-muted)" }}>{r.client_name}</p>
                    )}
                    {r.synthetic && !r.approval && (
                      <div className="mt-1">
                        <SyntheticBadge short />
                      </div>
                    )}
                  </div>
                  <LeaveStatusBadge status={r.status} />
                </div>
                <p className="mt-2 text-sm" style={{ color: "var(--dt-text-primary)" }}>
                  <span className="font-medium">{r.leave_type_name}</span>
                  {" · "}
                  <span className="font-medium">{formatLeaveAmount(r.amount, r.units)}</span>
                </p>
                <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                  {formatDate(r.start_date)}
                  {r.end_date !== r.start_date ? ` – ${formatDate(r.end_date)}` : ""} · {r.duration_days} calendar{" "}
                  {r.duration_days === 1 ? "day" : "days"}
                </p>
                {r.approval && (
                  <div className="mt-2">
                    <ApprovalSourceCell approval={r.approval} />
                  </div>
                )}
                {r.request_id && (
                  <button
                    type="button"
                    onClick={() => setDetail(r)}
                    className="mt-2 min-h-10 w-full rounded-md border px-3 py-2 text-sm font-semibold"
                    style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
                    aria-label={`View details and history for ${r.employee_name}`}
                  >
                    Details
                  </button>
                )}
              </li>
            ))}
          </ul>
          )}
          {wide && (
          <div
            ref={tableScrollRef}
            className="mt-4 max-h-[460px] overflow-auto rounded-lg border"
            style={{ borderColor: "var(--dt-border-base)" }}
          >
            <table className="w-full text-left text-sm">
              <thead className="sticky top-0" style={{ background: "var(--dt-surface-50)" }}>
                <tr>
                  <ReqSortTh label="Team Member" column="name" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  {showClientContext && <ReqSortTh label="Client" column="client" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />}
                  <ReqSortTh label="Type" column="type" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="Start Date" column="start" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="End Date" column="end" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="Amount" column="amount" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="Span (calendar days)" column="duration" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="Status" column="status" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <ReqSortTh label="Approval Source / By" column="approval" sortBy={sortBy} sortDir={sortDir} onSort={toggleSort} />
                  <th className="px-3 py-2"><span className="sr-only">Details</span></th>
                </tr>
              </thead>
              <tbody>
                {pageRows.map((r) => (
                  <tr key={r.bamboo_request_id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                    <td className="px-3 py-2">
                      {r.employee_name || "—"}
                      {r.synthetic && !r.approval && (
                        <div className="mt-0.5">
                          <SyntheticBadge short />
                        </div>
                      )}
                    </td>
                    {showClientContext && <td className="px-3 py-2">{r.client_name || "—"}</td>}
                    <td className="px-3 py-2">{r.leave_type_name}</td>
                    <td className="px-3 py-2">{formatDate(r.start_date)}</td>
                    <td className="px-3 py-2">{formatDate(r.end_date)}</td>
                    <td className="px-3 py-2 font-medium">{formatLeaveAmount(r.amount, r.units)}</td>
                    <td className="px-3 py-2" style={{ color: "var(--dt-text-muted)" }}>{r.duration_days}</td>
                    <td className="px-3 py-2">
                      <LeaveStatusBadge status={r.status} />
                    </td>
                    <td className="px-3 py-2">
                      <ApprovalSourceCell approval={r.approval} />
                    </td>
                    <td className="px-3 py-2 text-right">
                      {r.request_id && (
                        <button
                          type="button"
                          onClick={() => setDetail(r)}
                          className="rounded-md border px-2 py-0.5 text-xs font-semibold"
                          style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
                          aria-label={`View approval history for ${r.employee_name}`}
                        >
                          History
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          )}
          </>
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
      {detail && (
        <RequestApprovalDrawer
          row={detail}
          status={<LeaveStatusBadge status={detail.status} />}
          onClose={() => setDetail(null)}
        />
      )}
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
    <th
      className="whitespace-nowrap px-3 py-2 font-semibold"
      style={{ color: "var(--dt-text-secondary)" }}
      aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}
    >
      <button type="button" onClick={() => onSort(column)} className="flex items-center gap-1">
        {label}
        <SortIcon active={active} dir={sortDir} />
      </button>
    </th>
  );
}

// ---------------- Analytics (below the operational tables) ----------------
// The 6 legacy aggregate widgets (docs/qa/CORE_UI_PARITY.md previously
// documented these as deliberately not rebuilt). Pure client-side
// aggregations over data the page already has - see
// lib/leaveDashboardMath.ts for the exact source/status/date-window/unit
// documentation per widget. Deliberately placed below Team Balances and
// Recent Requests (business-preferred order, UAT remediation).

function AnalyticsSection({ teamRows, requests }: { teamRows: TeamBalanceRow[]; requests: RecentRequestRow[] }) {
  const { me } = useMe();
  const balanceByType = useMemo(() => balanceSummaryByType(teamRows), [teamRows]);
  const statusCounts = useMemo(() => statusBreakdown(requests), [requests]);
  const capacity = useMemo(() => capacityPlanning30d(requests), [requests]);
  const trend = useMemo(() => monthlyLeaveRequestTrend(requests), [requests]);
  const clientCounts = useMemo(() => clientRequestBreakdown(requests), [requests]);
  const typeDistribution = useMemo(() => leaveTypeDistribution(requests), [requests]);
  // Client Breakdown only earns its place when the caller's EFFECTIVE
  // authorized/represented client scope spans more than one client - a
  // one-client Client Manager (or a Business Partner whose employees all
  // sit at a single represented client) gets nothing from a "breakdown"
  // of exactly one bar. Uses the caller's own scope from /me, never the
  // total number of clients in the database (Portal Admin's
  // visible_client_count is already every active client, so this widget
  // naturally still shows for Admin without special-casing). Applied to
  // every non-admin role consistently, not just Client Manager.
  const effectiveClientCount = me
    ? me.client_scope_kind === "employee"
      ? me.represented_client_count
      : me.visible_client_count
    : 0;
  const showClientBreakdown = effectiveClientCount > 1;

  return (
    <section className="mt-8" aria-label="Leave analytics">
      <div>
        <h2 className="leave-section-title flex items-center gap-2 text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          <AnalyticsIcon />
          Analytics
        </h2>
        <div className="leave-section-line" aria-hidden="true" />
      </div>
      <div className="leave-analytics-grid mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <AnalyticsCard title="Balance Summary by Leave Type" empty={balanceByType.length === 0}>
          <BarList
            items={balanceByType.map((t) => ({
              label: t.typeName,
              value: t.totalBalanceHours,
              color: t.color,
              formatted: `${t.totalBalanceHours.toFixed(1)}h balance · ${t.totalUsedHours.toFixed(1)}h used`,
            }))}
          />
        </AnalyticsCard>

        <AnalyticsCard title="Request Status Breakdown" empty={statusCounts.length === 0}>
          <BarList
            items={statusCounts.map((s) => ({
              label: s.status.charAt(0).toUpperCase() + s.status.slice(1),
              value: s.count,
              color: colorForType(s.status),
              formatted: String(s.count),
            }))}
          />
        </AnalyticsCard>

        <AnalyticsCard
          title="Capacity Planning (next 30 days)"
          empty={capacity.every((d) => d.count === 0)}
          subtitle="Distinct team members with an approved request overlapping each day."
        >
          <CapacityStrip days={capacity} />
        </AnalyticsCard>

        <AnalyticsCard title="Monthly Leave Request Trend" empty={trend.every((m) => m.count === 0)}>
          <TrendBars points={trend} />
        </AnalyticsCard>

        {showClientBreakdown && (
          <AnalyticsCard title="Client Breakdown" empty={clientCounts.length === 0}>
            <BarList
              items={clientCounts.map((c) => ({
                label: c.clientName,
                value: c.count,
                color: colorForType(c.clientName),
                formatted: String(c.count),
              }))}
            />
          </AnalyticsCard>
        )}

        <AnalyticsCard title="Leave Type Distribution" empty={typeDistribution.length === 0}>
          <BarList
            items={typeDistribution.map((t) => ({
              label: t.typeName,
              value: t.percent,
              color: t.color,
              formatted: `${t.count} (${t.percent.toFixed(0)}%)`,
            }))}
          />
        </AnalyticsCard>
      </div>
    </section>
  );
}

function AnalyticsCard({
  title,
  subtitle,
  empty,
  children,
}: {
  title: string;
  subtitle?: string;
  empty: boolean;
  children: React.ReactNode;
}) {
  const reducedMotion = usePrefersReducedMotion();
  return (
    <div className={`dt-card p-4 ${reducedMotion ? "" : "dt-rise-in"}`}>
      <h3 className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        {title}
      </h3>
      {subtitle && (
        <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {subtitle}
        </p>
      )}
      <div className="mt-3">
        {empty ? (
          <p className="py-6 text-center text-sm" style={{ color: "var(--dt-text-muted)" }}>
            No data for this view.
          </p>
        ) : (
          children
        )}
      </div>
    </div>
  );
}

function BarList({ items }: { items: { label: string; value: number; color: string; formatted: string }[] }) {
  const max = Math.max(1, ...items.map((i) => Math.abs(i.value)));
  return (
    <ul className="space-y-2">
      {items.slice(0, 8).map((item) => (
        <li key={item.label} title={`${item.label}: ${item.formatted}`}>
          <div className="mb-1 flex items-center justify-between text-xs">
            <span className="flex items-center gap-1.5 font-medium" style={{ color: "var(--dt-text-primary)" }}>
              <span aria-hidden="true" className="inline-block h-2 w-2 shrink-0 rounded-full" style={{ background: item.color }} />
              {item.label}
            </span>
            <span style={{ color: "var(--dt-text-muted)" }}>{item.formatted}</span>
          </div>
          <div className="leave-bar-track h-2.5 w-full overflow-hidden rounded-full">
            <div
              className="leave-bar-fill h-full rounded-full"
              style={{
                width: `${Math.min(100, (Math.abs(item.value) / max) * 100)}%`,
                "--bar-color": item.color,
              } as React.CSSProperties}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

function CapacityStrip({ days }: { days: { date: string; count: number }[] }) {
  const max = Math.max(1, ...days.map((d) => d.count));
  return (
    <div className="flex items-end gap-1" style={{ height: "80px" }} role="img" aria-label="Approved absences over the next 30 days">
      {days.map((d) => (
        <div
          key={d.date}
          title={`${formatDate(d.date)}: ${d.count} on approved leave`}
          className="leave-capacity-bar flex-1 rounded-t-md"
          style={{
            height: `${Math.max(4, (d.count / max) * 100)}%`,
            background: d.count > 0 ? "linear-gradient(180deg, #fbbf24, #f97316)" : "var(--dt-surface-100)",
          }}
        />
      ))}
    </div>
  );
}

function TrendBars({ points }: { points: { month: string; count: number }[] }) {
  const max = Math.max(1, ...points.map((p) => p.count));
  return (
    <div className="flex items-end justify-between gap-2" style={{ height: "100px" }}>
      {points.map((p) => (
        <div key={p.month} className="flex flex-1 flex-col items-center gap-1" title={`${p.month}: ${p.count} requests`}>
          <div
            className="leave-trend-bar w-full rounded-t-md"
            style={{
              height: `${Math.max(4, (p.count / max) * 80)}px`,
              background: "linear-gradient(180deg, #fb7185 0%, #f97316 54%, #c2410c 100%)",
            }}
          />
          <span className="text-[10px]" style={{ color: "var(--dt-text-muted)" }}>
            {p.month.slice(5)}
          </span>
        </div>
      ))}
    </div>
  );
}

function formatDate(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
