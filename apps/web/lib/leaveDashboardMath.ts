import type { RecentRequestRow, TeamBalanceRow } from "./api";

/**
 * Leave Management Dashboard business logic, ported line-for-line from
 * legacy's dt.leave.js (DT.Portal.Modules.MIDashboard) - see
 * docs/qa/CORE_UI_PARITY.md "Leave" for the exact source citations. Kept as
 * pure functions, independent of React, so the parity math itself is
 * directly unit-testable.
 */

export function unitKind(units: string): "hours" | "days" | "other" {
  const u = (units || "").toLowerCase();
  if (u.includes("hour")) return "hours";
  if (u.includes("day")) return "days";
  return "other";
}

/** Hours are BambooHR's authoritative unit for this portal (backlog #3).
 *  A blank unit is treated as hours (the sync's own default). Any other
 *  unit is NEVER converted - there is no reliable per-employee hours-per-day
 *  (work patterns are free text, and part-time schedules differ) - so a
 *  non-hours value is excluded from hour totals and shown with its own
 *  unit instead. */
export function isHoursUnit(units: string): boolean {
  return !units || unitKind(units) === "hours";
}

/** The value in hours when it is already hours-denominated, otherwise null (never an assumed conversion). */
export function toHours(value: number, units: string): number | null {
  return isHoursUnit(units) ? value : null;
}

/** "7.50h" for hours; "2.00 days" (its own unit, unconverted) otherwise; "—" when BambooHR supplied no value. */
export function formatLeaveAmount(value: number | null | undefined, units: string, digits = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return isHoursUnit(units) ? `${value.toFixed(digits)}h` : `${value.toFixed(digits)} ${units}`;
}

/** Sum of the employee's hours-denominated current balances. */
export function totalBalanceHours(row: TeamBalanceRow): number {
  return row.balances.reduce((sum, b) => sum + (toHours(b.balance, b.units) ?? 0), 0);
}

export interface DashboardKpis {
  pendingCount: number;
  onLeaveToday: number;
  negativeBalance: number;
  activeTeamMembers: number;
  upcoming30: number;
  totalRequests: number;
  approvalRate: string;
  /** Average leave amount taken per request, in hours (BambooHR's request amount - backlog #3). */
  avgAmountHours: string;
  /** Average calendar-day span (start..end inclusive) - NOT leave taken; secondary context only. */
  avgSpanDays: string;
}

function startOfToday(): Date {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  return d;
}

export function computeKpis(requests: RecentRequestRow[], teamRows: TeamBalanceRow[]): DashboardKpis {
  const day0 = startOfToday();
  const day30 = new Date(day0);
  day30.setDate(day30.getDate() + 30);

  const totalRequests = requests.length;
  const approvedCount = requests.filter((r) => r.status === "approved").length;
  const deniedCount = requests.filter((r) => r.status === "denied").length;
  const pendingCount = requests.filter((r) => r.status === "requested").length;

  const totalDecided = approvedCount + deniedCount;
  const approvalRate = totalDecided > 0 ? ((approvedCount / totalDecided) * 100).toFixed(1) : "0.0";

  const onLeaveToday = requests.filter((r) => {
    if (r.status !== "approved") return false;
    const st = new Date(r.start_date);
    const en = new Date(r.end_date);
    return st <= day0 && en >= day0;
  }).length;

  const upcoming30 = requests.filter((r) => {
    if (r.status !== "approved") return false;
    const st = new Date(r.start_date);
    return st >= day0 && st <= day30;
  }).length;

  const totalSpan = requests.reduce((sum, r) => sum + (r.duration_days || 0), 0);
  const avgSpanDays = totalRequests > 0 ? (totalSpan / totalRequests).toFixed(1) : "0.0";
  const hourRequests = requests.filter((r) => isHoursUnit(r.units));
  const totalAmountHours = hourRequests.reduce((sum, r) => sum + (r.amount || 0), 0);
  const avgAmountHours = hourRequests.length > 0 ? (totalAmountHours / hourRequests.length).toFixed(1) : "0.0";

  const negativeBalanceEmployees = new Set(
    teamRows.filter((row) => row.balances.some((b) => b.balance < 0)).map((row) => row.employee_id)
  );

  return {
    pendingCount,
    onLeaveToday,
    negativeBalance: negativeBalanceEmployees.size,
    activeTeamMembers: teamRows.length,
    upcoming30,
    totalRequests,
    approvalRate,
    avgAmountHours,
    avgSpanDays,
  };
}

// Deterministic fallback palette + hash, ported from legacy's
// getTypeColor()/FALLBACK_COLORS - we have no synced ds_color field, so
// every type uses this path (an honest simplification, not a fabrication:
// the same type name always gets the same color, exactly like legacy's
// own fallback behavior for a type with no configured color).
const FALLBACK_COLORS = [
  "#4F46E5",
  "#06B6D4",
  "#22C55E",
  "#F59E0B",
  "#EF4444",
  "#A855F7",
  "#0EA5E9",
  "#14B8A6",
  "#F97316",
  "#84CC16",
];

export function colorForType(typeName: string): string {
  let hash = 0;
  for (let i = 0; i < typeName.length; i++) {
    hash = (hash * 31 + typeName.charCodeAt(i)) >>> 0;
  }
  return FALLBACK_COLORS[hash % FALLBACK_COLORS.length];
}

export interface DonutDatum {
  typeName: string;
  usedHours: number;
  balanceHours: number;
  percent: number;
  color: string;
}

/** One donut per hours-denominated leave type for the selected employee, sorted by |used| descending (legacy's own sort), capped to 8. */
export function buildDonuts(row: TeamBalanceRow): DonutDatum[] {
  return row.balances
    .filter((b) => isHoursUnit(b.units))
    .map((b) => {
      const usedHours = b.used_year_to_date;
      const balanceHours = b.balance;
      const denom = Math.max(0, usedHours + Math.max(0, balanceHours));
      const percent = denom > 0 ? Math.min(100, Math.max(0, (usedHours / denom) * 100)) : 0;
      return { typeName: b.leave_type_name, usedHours, balanceHours, percent, color: colorForType(b.leave_type_name) };
    })
    .sort((a, b) => Math.abs(b.usedHours) - Math.abs(a.usedHours))
    .slice(0, 8);
}

export const STATUS_FILTER_OPTIONS = ["approved", "requested", "denied", "canceled", "superceded"] as const;

/** Legacy's default Recent Requests view: the 50 latest-starting requests, newest first (dropped once any sort/filter is applied). */
export function defaultRecentRequestsView(requests: RecentRequestRow[]): RecentRequestRow[] {
  return [...requests].sort((a, b) => b.start_date.localeCompare(a.start_date)).slice(0, 50);
}

function buildCsv(headers: string[], rows: (string | number)[][]): string {
  const quote = (v: string | number) => `"${String(v).replace(/"/g, '""')}"`;
  return [headers.map(quote).join(","), ...rows.map((r) => r.map(quote).join(","))].join("\r\n");
}

export function requestsToCsv(requests: RecentRequestRow[]): string {
  return buildCsv(
    ["Team Member", "Client", "Type", "Start", "End", "Amount", "Unit", "Span (calendar days)", "Status"],
    requests.map((r) => [
      r.employee_name,
      r.client_name ?? "",
      r.leave_type_name,
      formatShortDate(r.start_date),
      formatShortDate(r.end_date),
      r.amount,
      isHoursUnit(r.units) ? "hours" : r.units,
      r.duration_days,
      r.status,
    ])
  );
}

export function teamBalancesToCsv(rows: TeamBalanceRow[]): string {
  return buildCsv(
    ["Team Member", "Client", "TotalBalanceHours", "UnitSuffix"],
    rows.map((r) => [
      r.employee_name,
      r.client_name ?? "",
      // An employee with no LeaveBalanceSnapshot at all gets an explicit
      // marker here too - never a "0.00" that reads as a real zero balance.
      r.balances.length === 0 ? "No leave balance available" : totalBalanceHours(r).toFixed(2),
      r.balances.length === 0 ? "" : "h",
    ])
  );
}

// ---------------------------------------------------------------------
// Analytics widgets (UAT remediation Gate 3 item 7) - the 6 legacy
// aggregate widgets docs/qa/CORE_UI_PARITY.md previously documented as
// deliberately not rebuilt. Each is a pure client-side aggregation over
// the same already-scope-authorized teamRows/requests the page already
// has in memory (no new backend endpoints), exactly as that doc's own
// "reasonable fast-follow" note describes. Source records/statuses/date
// windows/units/multi-client treatment/empty-state behavior for each are
// documented alongside the corresponding UI section in LeaveView.tsx and
// in docs/qa/CORE_UI_PARITY.md.

export interface TypeBalanceSummary {
  typeName: string;
  totalBalanceHours: number;
  totalUsedHours: number;
  color: string;
}

/** Balance Summary by Leave Type: team-wide total balance/used, in hours
 *  (deliberately corrected from legacy's own hours/days inconsistency in
 *  this one widget - docs/qa/CORE_UI_PARITY.md - to match the Team table's
 *  and donuts' hours convention everywhere else on this page). Source:
 *  teamRows (every visible team member's current balance snapshot).
 *  Multi-client team members contribute their own balances once each,
 *  same as the Team Balances table itself - no fan-out. */
export function balanceSummaryByType(teamRows: TeamBalanceRow[]): TypeBalanceSummary[] {
  const byType = new Map<string, { balance: number; used: number }>();
  for (const row of teamRows) {
    for (const b of row.balances) {
      if (!isHoursUnit(b.units)) continue;
      const entry = byType.get(b.leave_type_name) ?? { balance: 0, used: 0 };
      entry.balance += b.balance;
      entry.used += b.used_year_to_date;
      byType.set(b.leave_type_name, entry);
    }
  }
  return Array.from(byType.entries())
    .map(([typeName, v]) => ({
      typeName,
      totalBalanceHours: v.balance,
      totalUsedHours: v.used,
      color: colorForType(typeName),
    }))
    .sort((a, b) => b.totalBalanceHours - a.totalBalanceHours);
}

export interface StatusCount {
  status: string;
  count: number;
}

/** Status Breakdown: request count by status. Source: requests, every
 *  status present (approved/requested/denied/canceled/superceded) -
 *  nothing excluded, unlike the KPI strip's approval-rate math. */
export function statusBreakdown(requests: RecentRequestRow[]): StatusCount[] {
  const byStatus = new Map<string, number>();
  for (const r of requests) {
    byStatus.set(r.status, (byStatus.get(r.status) ?? 0) + 1);
  }
  return Array.from(byStatus.entries())
    .map(([status, count]) => ({ status, count }))
    .sort((a, b) => b.count - a.count);
}

export interface CapacityDay {
  date: string; // yyyy-mm-dd
  count: number;
}

/** Capacity Planning (next 30 days): how many distinct team members have
 *  an *approved* request overlapping each of the next 30 days - only
 *  "approved" counts as upcoming absence (same rule as the upcoming30
 *  KPI). A team member with two overlapping approved requests on the
 *  same day is counted once for that day, not once per request. Source:
 *  requests; date window: today through today+29 inclusive. */
export function capacityPlanning30d(requests: RecentRequestRow[], today: Date = startOfToday()): CapacityDay[] {
  const approved = requests.filter((r) => r.status === "approved");
  const days: CapacityDay[] = [];
  for (let i = 0; i < 30; i++) {
    const d = new Date(today);
    d.setDate(d.getDate() + i);
    const iso = toIsoDate(d);
    const onLeave = new Set<string>();
    for (const r of approved) {
      if (r.start_date <= iso && r.end_date >= iso) onLeave.add(r.employee_id);
    }
    days.push({ date: iso, count: onLeave.size });
  }
  return days;
}

export interface MonthlyTrendPoint {
  month: string; // yyyy-mm
  count: number;
}

/** Monthly Leave Request Trend: request count per calendar month
 *  (by start_date), trailing `months` months including the current one.
 *  Source: requests, every status (a raw volume trend, not an
 *  approved-only measure). */
export function monthlyLeaveRequestTrend(requests: RecentRequestRow[], months = 6, today: Date = startOfToday()): MonthlyTrendPoint[] {
  const buckets: MonthlyTrendPoint[] = [];
  for (let i = months - 1; i >= 0; i--) {
    const d = new Date(today.getFullYear(), today.getMonth() - i, 1);
    buckets.push({ month: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`, count: 0 });
  }
  const index = new Map(buckets.map((b) => [b.month, b]));
  for (const r of requests) {
    const key = r.start_date.slice(0, 7);
    const bucket = index.get(key);
    if (bucket) bucket.count += 1;
  }
  return buckets;
}

export interface ClientRequestCount {
  clientName: string;
  count: number;
}

/** Client Breakdown: request volume by client. Source: requests; a
 *  request with no client (Internal Bench) is grouped under "Internal
 *  Bench" rather than dropped. Non-admin scope already only ever sees
 *  their own clients' requests, so this degrades gracefully rather than
 *  needing an admin-only code path. */
export function clientRequestBreakdown(requests: RecentRequestRow[]): ClientRequestCount[] {
  const byClient = new Map<string, number>();
  for (const r of requests) {
    const name = r.client_name ?? "Internal Bench";
    byClient.set(name, (byClient.get(name) ?? 0) + 1);
  }
  return Array.from(byClient.entries())
    .map(([clientName, count]) => ({ clientName, count }))
    .sort((a, b) => b.count - a.count);
}

export interface TypeDistributionSlice {
  typeName: string;
  count: number;
  percent: number;
  color: string;
}

/** Leave Type Distribution: proportion of total requests by leave type.
 *  Source: requests, every status (request volume, not balance). */
export function leaveTypeDistribution(requests: RecentRequestRow[]): TypeDistributionSlice[] {
  const byType = new Map<string, number>();
  for (const r of requests) {
    byType.set(r.leave_type_name, (byType.get(r.leave_type_name) ?? 0) + 1);
  }
  const total = requests.length;
  return Array.from(byType.entries())
    .map(([typeName, count]) => ({
      typeName,
      count,
      percent: total > 0 ? (count / total) * 100 : 0,
      color: colorForType(typeName),
    }))
    .sort((a, b) => b.count - a.count);
}

function toIsoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function formatShortDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  return `${dd}/${mm}/${d.getFullYear()}`;
}

export function downloadCsv(filename: string, csv: string): void {
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
