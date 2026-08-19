import type { RecentRequestRow, TeamBalanceRow } from "./api";

/**
 * Leave Management Dashboard business logic, ported line-for-line from
 * legacy's dt.leave.js (DT.Portal.Modules.MIDashboard) - see
 * docs/CORE_UI_PARITY.md "Leave" for the exact source citations. Kept as
 * pure functions, independent of React, so the parity math itself is
 * directly unit-testable.
 */

export const TEAM_HOURS_PER_DAY = 8;

export function unitKind(units: string): "hours" | "days" | "other" {
  const u = (units || "").toLowerCase();
  if (u.includes("hour")) return "hours";
  if (u.includes("day")) return "days";
  return "other";
}

/** Converts a days-denominated value to hours (×8); hours (or unrecognized units) pass through unchanged. */
export function toHours(value: number, units: string): number {
  return unitKind(units) === "days" ? value * TEAM_HOURS_PER_DAY : value;
}

export function totalBalanceHours(row: TeamBalanceRow): number {
  return row.balances.reduce((sum, b) => sum + toHours(b.balance, b.units), 0);
}

export interface DashboardKpis {
  pendingCount: number;
  onLeaveToday: number;
  negativeBalance: number;
  activeTeamMembers: number;
  upcoming30: number;
  totalRequests: number;
  approvalRate: string;
  avgDuration: string;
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

  const totalDuration = requests.reduce((sum, r) => sum + (r.duration_days || 0), 0);
  const avgDuration = totalRequests > 0 ? (totalDuration / totalRequests).toFixed(1) : "0.0";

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
    avgDuration,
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

/** One donut per leave type for the selected employee, sorted by |used| descending (legacy's own sort), capped to 8. */
export function buildDonuts(row: TeamBalanceRow): DonutDatum[] {
  return row.balances
    .map((b) => {
      const usedHours = toHours(b.used_year_to_date, b.units);
      const balanceHours = toHours(b.balance, b.units);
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
    ["Employee", "Client", "Type", "Start", "End", "Duration", "Status"],
    requests.map((r) => [
      r.employee_name,
      r.client_name ?? "",
      r.leave_type_name,
      formatShortDate(r.start_date),
      formatShortDate(r.end_date),
      r.duration_days,
      r.status,
    ])
  );
}

export function teamBalancesToCsv(rows: TeamBalanceRow[]): string {
  return buildCsv(
    ["Employee", "Client", "TotalBalanceHours", "UnitSuffix"],
    rows.map((r) => [r.employee_name, r.client_name ?? "", totalBalanceHours(r).toFixed(2), "h"])
  );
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
