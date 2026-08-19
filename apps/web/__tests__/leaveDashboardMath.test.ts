import { describe, it, expect } from "vitest";
import {
  computeKpis,
  toHours,
  totalBalanceHours,
  buildDonuts,
  colorForType,
  defaultRecentRequestsView,
  requestsToCsv,
  teamBalancesToCsv,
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
    employee_name: "Nadia Silva",
    client_id: "c1",
    client_name: "Acme Corp",
    is_internal_bench: false,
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
    employee_name: "Nadia Silva",
    client_id: "c1",
    client_name: "Acme Corp",
    is_internal_bench: false,
    balances: [{ leave_type_name: "Leave", balance: 10, used_year_to_date: 5, units: "hours" }],
    ...overrides,
  };
}

describe("toHours / totalBalanceHours", () => {
  it("multiplies days by 8, leaves hours unchanged", () => {
    expect(toHours(2, "days")).toBe(16);
    expect(toHours(16, "hours")).toBe(16);
    expect(toHours(3, "other")).toBe(3);
  });

  it("sums every type's balance for an employee, converted to hours", () => {
    const row = makeTeamRow({
      balances: [
        { leave_type_name: "Leave", balance: 2, used_year_to_date: 0, units: "days" },
        { leave_type_name: "TOIL", balance: 4, used_year_to_date: 0, units: "hours" },
      ],
    });
    expect(totalBalanceHours(row)).toBe(20); // 2*8 + 4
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

  it("computes average duration over ALL requests regardless of status", () => {
    const requests = [
      makeRequest({ status: "approved", duration_days: 2 }),
      makeRequest({ status: "denied", duration_days: 4 }),
    ];
    expect(computeKpis(requests, []).avgDuration).toBe("3.0");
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
    expect(kpis.avgDuration).toBe("0.0");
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
  it("requestsToCsv includes the exact legacy header row and quotes fields", () => {
    const csv = requestsToCsv([makeRequest({ employee_name: 'Nadia "N" Silva' })]);
    expect(csv.split("\r\n")[0]).toBe('"Employee","Client","Type","Start","End","Duration","Status"');
    expect(csv).toContain('"Nadia ""N"" Silva"');
  });

  it("teamBalancesToCsv includes the exact legacy header row and an 'h' unit suffix", () => {
    const csv = teamBalancesToCsv([makeTeamRow({})]);
    expect(csv.split("\r\n")[0]).toBe('"Employee","Client","TotalBalanceHours","UnitSuffix"');
    expect(csv).toContain('"h"');
  });
});
