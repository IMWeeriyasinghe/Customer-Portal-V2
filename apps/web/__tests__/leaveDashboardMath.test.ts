import { describe, it, expect } from "vitest";
import {
  computeKpis,
  toHours,
  formatLeaveAmount,
  totalBalanceHours,
  buildDonuts,
  colorForType,
  defaultRecentRequestsView,
  requestsToCsv,
  teamBalancesToCsv,
  balanceSummaryByType,
  statusBreakdown,
  capacityPlanning30d,
  monthlyLeaveRequestTrend,
  clientRequestBreakdown,
  leaveTypeDistribution,
} from "@/lib/leaveDashboardMath";
import type { RecentRequestRow, TeamBalanceRow } from "@/lib/api";

const today = new Date();
function isoOffset(days: number): string {
  const d = new Date(today);
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function makeRequest(overrides: Partial<RecentRequestRow>): RecentRequestRow {
  return {
    employee_id: "e1",
    employee_number: "239",
    employee_name: "Nadia Silva",
    first_name: "Nadia",
    last_name: "Silva",
    preferred_name: "",
    has_photo: false,
    clients: [{ id: "c1", name: "Acme Corp" }],
    client_id: "c1",
    client_name: "Acme Corp",
    is_internal_bench: false, classification: "external" as const,
    leave_type_name: "Leave",
    bamboo_request_id: "r1",
    status: "approved",
    start_date: isoOffset(0),
    end_date: isoOffset(0),
    amount: 8,
    units: "hours",
    duration_days: 1,
    ...overrides,
  };
}

function makeTeamRow(overrides: Partial<TeamBalanceRow>): TeamBalanceRow {
  return {
    employee_id: "e1",
    employee_number: "239",
    employee_name: "Nadia Silva",
    first_name: "Nadia",
    last_name: "Silva",
    preferred_name: "",
    has_photo: false,
    clients: [{ id: "c1", name: "Acme Corp" }],
    client_id: "c1",
    client_name: "Acme Corp",
    is_internal_bench: false, classification: "external" as const,
    balances: [{ leave_type_name: "Leave", balance: 10, used_year_to_date: 5, units: "hours" }],
    ...overrides,
  };
}

describe("toHours / totalBalanceHours (backlog #3 - hours, never an assumed conversion)", () => {
  it("passes hours (or a blank unit) through and NEVER converts days with an assumed hours-per-day", () => {
    expect(toHours(16, "hours")).toBe(16);
    expect(toHours(16, "")).toBe(16);
    expect(toHours(2, "days")).toBeNull();
    expect(toHours(3, "other")).toBeNull();
  });

  it("sums only hours-denominated balances; a days-unit balance is excluded, not multiplied by 8", () => {
    const row = makeTeamRow({
      balances: [
        { leave_type_name: "Leave", balance: 2, used_year_to_date: 0, units: "days" },
        { leave_type_name: "TOIL", balance: 4, used_year_to_date: 0, units: "hours" },
      ],
    });
    expect(totalBalanceHours(row)).toBe(4);
  });
});

describe("formatLeaveAmount", () => {
  it("renders hours with an explicit h suffix", () => {
    expect(formatLeaveAmount(7.5, "hours")).toBe("7.50h");
    expect(formatLeaveAmount(-2, "hours")).toBe("-2.00h");
  });

  it("renders a missing BambooHR value as a dash, never 0", () => {
    expect(formatLeaveAmount(null, "hours")).toBe("—");
    expect(formatLeaveAmount(undefined, "hours")).toBe("—");
  });

  it("renders a non-hours value in its own unit, unconverted", () => {
    expect(formatLeaveAmount(2, "days")).toBe("2.00 days");
  });
});

describe("computeKpis", () => {
  it("counts requested as Pending, computes approval rate from approved/(approved+denied) only", () => {
    const requests = [
      makeRequest({ status: "approved" }),
      makeRequest({ status: "approved" }),
      makeRequest({ status: "denied" }),
      makeRequest({ status: "requested" }),
      makeRequest({ status: "canceled" }),
    ];
    const kpis = computeKpis(requests, []);
    expect(kpis.pendingCount).toBe(1);
    expect(kpis.totalRequests).toBe(5);
    // 2 approved / (2 approved + 1 denied) = 66.7%
    expect(kpis.approvalRate).toBe("66.7");
  });

  it("computes on-leave-today only for approved requests spanning today", () => {
    const requests = [
      makeRequest({ status: "approved", start_date: isoOffset(-2), end_date: isoOffset(2) }),
      makeRequest({ status: "requested", start_date: isoOffset(-2), end_date: isoOffset(2) }),
      makeRequest({ status: "approved", start_date: isoOffset(5), end_date: isoOffset(6) }),
    ];
    expect(computeKpis(requests, []).onLeaveToday).toBe(1);
  });

  it("computes upcoming-30-days only for approved requests starting within the window", () => {
    const requests = [
      makeRequest({ status: "approved", start_date: isoOffset(10), end_date: isoOffset(11) }),
      makeRequest({ status: "approved", start_date: isoOffset(45), end_date: isoOffset(46) }),
      makeRequest({ status: "denied", start_date: isoOffset(5), end_date: isoOffset(6) }),
    ];
    expect(computeKpis(requests, []).upcoming30).toBe(1);
  });

  it("computes average calendar span over ALL requests regardless of status", () => {
    const requests = [
      makeRequest({ status: "approved", duration_days: 2 }),
      makeRequest({ status: "denied", duration_days: 4 }),
    ];
    expect(computeKpis(requests, []).avgSpanDays).toBe("3.0");
  });

  it("computes average leave taken from the BambooHR request amount in hours, not the calendar span", () => {
    const requests = [
      // A 2-hour request spanning 1 calendar day, and a 3-day span (incl. a weekend) that took 16h.
      makeRequest({ amount: 2, units: "hours", duration_days: 1 }),
      makeRequest({ amount: 16, units: "hours", duration_days: 3 }),
      // A non-hours request is excluded from the hours average, never converted.
      makeRequest({ amount: 1, units: "days", duration_days: 1 }),
    ];
    expect(computeKpis(requests, []).avgAmountHours).toBe("9.0");
  });

  it("counts distinct employees with any negative-balance type, and total active team members", () => {
    const teamRows = [
      makeTeamRow({ employee_id: "e1", balances: [{ leave_type_name: "Leave", balance: -3, used_year_to_date: 0, units: "hours" }] }),
      makeTeamRow({ employee_id: "e2", balances: [{ leave_type_name: "Leave", balance: 10, used_year_to_date: 0, units: "hours" }] }),
    ];
    const kpis = computeKpis([], teamRows);
    expect(kpis.negativeBalance).toBe(1);
    expect(kpis.activeTeamMembers).toBe(2);
  });

  it("returns 0.0 approval rate and avg duration when there are zero requests", () => {
    const kpis = computeKpis([], []);
    expect(kpis.approvalRate).toBe("0.0");
    expect(kpis.avgSpanDays).toBe("0.0");
    expect(kpis.avgAmountHours).toBe("0.0");
  });
});

describe("buildDonuts", () => {
  it("computes percent as used / (used + max(0, balance)), converted to hours", () => {
    const row = makeTeamRow({
      balances: [{ leave_type_name: "Leave", balance: 10, used_year_to_date: 30, units: "hours" }],
    });
    const donuts = buildDonuts(row);
    expect(donuts[0].percent).toBeCloseTo(75, 5); // 30 / (30+10)
  });

  it("sorts by |used| descending and caps at 8", () => {
    const balances = Array.from({ length: 10 }, (_, i) => ({
      leave_type_name: `Type${i}`,
      balance: 1,
      used_year_to_date: i,
      units: "hours",
    }));
    const donuts = buildDonuts(makeTeamRow({ balances }));
    expect(donuts).toHaveLength(8);
    expect(donuts[0].typeName).toBe("Type9");
  });

  it("clamps percent to [0,100] and never divides by zero", () => {
    const row = makeTeamRow({ balances: [{ leave_type_name: "Leave", balance: 0, used_year_to_date: 0, units: "hours" }] });
    expect(buildDonuts(row)[0].percent).toBe(0);
  });
});

describe("colorForType", () => {
  it("is deterministic - same name always gets the same color", () => {
    expect(colorForType("Leave")).toBe(colorForType("Leave"));
  });
});

describe("defaultRecentRequestsView", () => {
  it("returns at most 50 rows, newest start_date first", () => {
    const requests = Array.from({ length: 60 }, (_, i) => makeRequest({ bamboo_request_id: `r${i}`, start_date: isoOffset(i - 30) }));
    const view = defaultRecentRequestsView(requests);
    expect(view).toHaveLength(50);
    expect(new Date(view[0].start_date).getTime()).toBeGreaterThanOrEqual(new Date(view[1].start_date).getTime());
  });
});

describe("CSV export", () => {
  it("requestsToCsv exports leave taken (Amount + Unit) and a clearly labelled calendar span, and quotes fields", () => {
    const csv = requestsToCsv([makeRequest({ employee_name: 'Nadia "N" Silva', amount: 7.5, duration_days: 1 })]);
    const [header, line] = csv.split("\r\n");
    expect(header).toBe('"Team Member","Client","Type","Start","End","Amount","Unit","Span (calendar days)","Status"');
    expect(line).toContain('"7.5","hours","1"');
    expect(csv).toContain('"Nadia ""N"" Silva"');
  });

  it("teamBalancesToCsv includes the exact legacy header row and an 'h' unit suffix", () => {
    const csv = teamBalancesToCsv([makeTeamRow({})]);
    expect(csv.split("\r\n")[0]).toBe('"Team Member","Client","TotalBalanceHours","UnitSuffix"');
    expect(csv).toContain('"h"');
  });

  it("teamBalancesToCsv exports every current client for a multi-client employee, comma-joined, never blank (Scenario 9)", () => {
    const csv = teamBalancesToCsv([
      makeTeamRow({
        employee_name: "Dual Client Employee",
        clients: [{ id: "c1", name: "Acme Corp" }, { id: "c2", name: "Beta Logistics" }],
        client_id: null,
        client_name: "Acme Corp, Beta Logistics",
      }),
    ]);
    expect(csv).toContain('"Acme Corp, Beta Logistics"');
  });

  it("teamBalancesToCsv marks a no-balance-data employee explicitly, never as a fabricated 0.00 (v2.12.1)", () => {
    const csv = teamBalancesToCsv([makeTeamRow({ employee_name: "No Balance Employee", balances: [] })]);
    expect(csv).toContain('"No leave balance available"');
    expect(csv).not.toContain('"0.00","h"');
  });

  it("requestsToCsv exports every current client for a multi-client employee, comma-joined, never blank (Scenario 9)", () => {
    const csv = requestsToCsv([
      makeRequest({
        employee_name: "Dual Client Employee",
        clients: [{ id: "c1", name: "Acme Corp" }, { id: "c2", name: "Beta Logistics" }],
        client_id: null,
        client_name: "Acme Corp, Beta Logistics",
      }),
    ]);
    expect(csv).toContain('"Acme Corp, Beta Logistics"');
  });
});

describe("Leave analytics widgets", () => {
  it("balanceSummaryByType sums hours-denominated balance/used across the whole team, per type (days excluded, never x8)", () => {
    const rows = [
      makeTeamRow({
        employee_id: "e1",
        balances: [{ leave_type_name: "Leave", balance: 10, used_year_to_date: 2, units: "hours" }],
      }),
      makeTeamRow({
        employee_id: "e2",
        balances: [{ leave_type_name: "Leave", balance: 1, used_year_to_date: 0.5, units: "days" }],
      }),
    ];
    const summary = balanceSummaryByType(rows);
    expect(summary).toHaveLength(1);
    // Only the hours-denominated row counts - the days row is never converted.
    expect(summary[0].totalBalanceHours).toBe(10);
    expect(summary[0].totalUsedHours).toBe(2);
  });

  it("balanceSummaryByType returns an empty list when there are no balances", () => {
    expect(balanceSummaryByType([])).toEqual([]);
  });

  it("statusBreakdown counts every status present, unfiltered", () => {
    const requests = [
      makeRequest({ status: "approved" }),
      makeRequest({ status: "approved" }),
      makeRequest({ status: "denied" }),
      makeRequest({ status: "canceled" }),
    ];
    const breakdown = statusBreakdown(requests);
    expect(breakdown.find((s) => s.status === "approved")?.count).toBe(2);
    expect(breakdown.find((s) => s.status === "denied")?.count).toBe(1);
    expect(breakdown.find((s) => s.status === "canceled")?.count).toBe(1);
  });

  it("capacityPlanning30d only counts approved requests and dedupes one employee per day", () => {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const requests = [
      // Same employee, two overlapping approved requests on today - must count once, not twice.
      makeRequest({ employee_id: "e1", status: "approved", start_date: isoOffset(0), end_date: isoOffset(2) }),
      makeRequest({ employee_id: "e1", status: "approved", start_date: isoOffset(1), end_date: isoOffset(1) }),
      // A pending request must not count toward capacity at all.
      makeRequest({ employee_id: "e2", status: "requested", start_date: isoOffset(0), end_date: isoOffset(0) }),
    ];
    const days = capacityPlanning30d(requests, today);
    expect(days).toHaveLength(30);
    expect(days[0].count).toBe(1);
    expect(days[1].count).toBe(1);
  });

  it("monthlyLeaveRequestTrend buckets by request start month over the trailing window", () => {
    const today = new Date();
    const points = monthlyLeaveRequestTrend(
      [makeRequest({ start_date: `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-01` })],
      3,
      today
    );
    expect(points).toHaveLength(3);
    expect(points[points.length - 1].count).toBe(1);
  });

  it("clientRequestBreakdown groups a null client under Internal Bench rather than dropping it", () => {
    const requests = [
      makeRequest({ client_name: "Acme Corp" }),
      makeRequest({ client_name: null }),
    ];
    const breakdown = clientRequestBreakdown(requests);
    expect(breakdown.find((c) => c.clientName === "Internal Bench")?.count).toBe(1);
    expect(breakdown.find((c) => c.clientName === "Acme Corp")?.count).toBe(1);
  });

  it("leaveTypeDistribution computes percent of total requests per type", () => {
    const requests = [
      makeRequest({ leave_type_name: "Leave" }),
      makeRequest({ leave_type_name: "Leave" }),
      makeRequest({ leave_type_name: "TOIL" }),
    ];
    const dist = leaveTypeDistribution(requests);
    const leave = dist.find((d) => d.typeName === "Leave");
    expect(leave?.count).toBe(2);
    expect(leave?.percent).toBeCloseTo(66.67, 1);
  });

  it("leaveTypeDistribution returns an empty list for zero requests, never divides by zero", () => {
    expect(leaveTypeDistribution([])).toEqual([]);
  });
});
