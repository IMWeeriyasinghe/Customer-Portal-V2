import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

// LeaveView keeps its tab (Overview / Leave Approvals) in the URL (v2.28.0).
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams() }));

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({
    headers: { Authorization: "Bearer fake-token" },
    loading: false,
    mode: "msal",
    error: null,
    devAuthAvailable: false,
    devEmail: null,
    selectDevIdentity: vi.fn(),
    entraConfigured: true,
  }),
}));

const mockTeamBalances = [
  {
    employee_id: "1",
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
    balances: [
      {
        leave_type_name: "Leave", balance: 40, used_year_to_date: 8, units: "hours",
        as_of_date: "2026-08-18", time_accrued: 52.5, available_balance: 36, time_scheduled: 4,
      },
      // TOIL synced before the accrual fields existed - must render "—", never 0.
      { leave_type_name: "TOIL", balance: -5, used_year_to_date: 2, units: "hours" },
    ],
  },
  {
    employee_id: "2",
    employee_number: "240",
    employee_name: "Tharindu Perera",
    first_name: "Tharindu",
    last_name: "Perera",
    preferred_name: "",
    has_photo: false,
    clients: [{ id: "c1", name: "Acme Corp" }],
    client_id: "c1",
    client_name: "Acme Corp",
    is_internal_bench: false, classification: "external" as const,
    balances: [{ leave_type_name: "Leave", balance: 16, used_year_to_date: 0, units: "hours" }],
  },
];

const mockRequests = [
  {
    employee_id: "1",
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
    bamboo_request_id: "req-1",
    status: "approved",
    start_date: "2026-09-01",
    end_date: "2026-09-02",
    amount: 16,
    units: "hours",
    duration_days: 2,
  },
  {
    employee_id: "2",
    employee_number: "240",
    employee_name: "Tharindu Perera",
    first_name: "Tharindu",
    last_name: "Perera",
    preferred_name: "",
    has_photo: false,
    clients: [{ id: "c1", name: "Acme Corp" }],
    client_id: "c1",
    client_name: "Acme Corp",
    is_internal_bench: false, classification: "external" as const,
    leave_type_name: "TOIL",
    bamboo_request_id: "req-2",
    status: "requested",
    start_date: "2026-10-01",
    end_date: "2026-10-01",
    amount: 8,
    units: "hours",
    duration_days: 1,
  },
];

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    errorCode: string;
    constructor(status: number, message: string, errorCode = "unknown") {
      super(message);
      this.status = status;
      this.errorCode = errorCode;
    }
  },
  api: {
    getMe: vi.fn(),
    getTeamBalances: vi.fn(),
    getRecentRequests: vi.fn(),
  },
}));

import { api } from "@/lib/api";
import { LeaveView } from "@/components/LeaveView";
import { MeProvider } from "@/lib/MeContext";

describe("LeaveView (Leave Management Dashboard)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u1",
      email: "admin@example.com",
      display_name: "Admin",
      is_portal_admin: true,
      client_relationships: [],
      visible_client_count: 1,
      represented_client_count: 1,
      visible_employee_count: 2,
      client_scope_kind: "all", is_business_partner: false, viewing_as: null,
    });
    vi.mocked(api.getTeamBalances).mockResolvedValue(mockTeamBalances);
    vi.mocked(api.getRecentRequests).mockResolvedValue(mockRequests);
  });

  it("shows the dashboard heading, summary strip, team balances and recent requests immediately - no employee selection required", async () => {
    render(<LeaveView />);

    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Leave Management Dashboard" })).toBeInTheDocument()
    );
    expect(screen.queryByLabelText("Select employee")).not.toBeInTheDocument();

    expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Tharindu Perera").length).toBeGreaterThan(0);

    // Compact summary strip (KPIs) computed and rendered without any user interaction.
    expect(screen.getByText("Pending")).toBeInTheDocument();
    expect(screen.getByText("Total requests")).toBeInTheDocument();
  });

  it("selecting a team-member row shows their donut/type-level breakdown", async () => {
    render(<LeaveView />);
    await waitFor(() => expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0));

    expect(screen.getByText("Select a team member")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /View leave breakdown for Nadia Silva/i }));

    await waitFor(() => expect(screen.queryByText("Select a team member")).not.toBeInTheDocument());
    expect(screen.getAllByText("Leave").length).toBeGreaterThan(0);
    expect(screen.getAllByText("TOIL").length).toBeGreaterThan(0);
  });

  it("the breakdown shows BambooHR's Accrued/Taken/Scheduled/Current/Available in hours, and a dash for unsynced values (backlog #2/#3)", async () => {
    render(<LeaveView />);
    await waitFor(() => expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0));
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /View leave breakdown for Nadia Silva/i }));

    for (const header of ["Accrued", "Taken", "Scheduled", "Current Balance", "Available Balance"]) {
      expect(screen.getByRole("columnheader", { name: header })).toBeInTheDocument();
    }
    expect(screen.queryByRole("columnheader", { name: /adjust|policy/i })).not.toBeInTheDocument();

    const leaveRow = screen.getAllByRole("row").find((r) => within(r).queryByText("52.50h"))!;
    expect(within(leaveRow).getByText("8.00h")).toBeInTheDocument();
    expect(within(leaveRow).getByText("4.00h")).toBeInTheDocument();
    expect(within(leaveRow).getByText("40.00h")).toBeInTheDocument();
    expect(within(leaveRow).getByText("36.00h")).toBeInTheDocument();

    const toilRow = screen.getAllByRole("row").find((r) => within(r).queryByText("-5.00h"))!;
    expect(within(toilRow).getAllByText("—")).toHaveLength(3);
    expect(within(toilRow).queryByText("0.00h")).not.toBeInTheDocument();
  });

  it("Recent Requests shows leave taken as the BambooHR amount in hours, with the calendar span labelled separately (backlog #3)", async () => {
    render(<LeaveView />);
    await waitFor(() => expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0));

    expect(screen.getByRole("columnheader", { name: /^Amount/ })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: /Span \(calendar days\)/ })).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: /^Duration/ })).not.toBeInTheDocument();
    // Nadia's request: 16h taken over a 2-calendar-day span.
    const requestRow = screen
      .getAllByRole("row")
      .find((r) => within(r).queryByText("Nadia Silva") && within(r).queryByText("16.00h"))!;
    expect(within(requestRow).getByText("2")).toBeInTheDocument();
    expect(screen.queryByText("2d")).not.toBeInTheDocument();
    // KPI: average leave taken in hours ((16 + 8) / 2), not average calendar days.
    expect(screen.getByText("12.0h")).toBeInTheDocument();
  });

  it("searching the team balances table narrows the rows", async () => {
    render(<LeaveView />);
    await waitFor(() => expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0));

    const balancesSection = screen.getByRole("region", { name: "Leave balances by team member" });
    const user = userEvent.setup();
    await user.type(within(balancesSection).getByLabelText("Search team members"), "Tharindu");

    expect(within(balancesSection).queryByText("Nadia Silva")).not.toBeInTheDocument();
    expect(within(balancesSection).getByText("Tharindu Perera")).toBeInTheDocument();
  });

  it("filtering recent requests by status narrows the table", async () => {
    render(<LeaveView />);
    await waitFor(() => expect(screen.getByText(/Recent Requests/)).toBeInTheDocument());

    const recentSection = screen.getByRole("region", { name: "Recent leave requests" });
    expect(within(recentSection).getByText("Tharindu Perera")).toBeInTheDocument();
    expect(within(recentSection).getAllByText("Nadia Silva").length).toBeGreaterThan(0);

    const user = userEvent.setup();
    const statusFilter = screen.getByLabelText("Filter by status");
    await user.click(statusFilter);
    await user.click(await screen.findByRole("option", { name: "Requested" }));

    // Only Tharindu's "requested" row should remain in the Recent Requests table.
    expect(within(recentSection).queryAllByText("Nadia Silva")).toHaveLength(0);
    expect(within(recentSection).getByText("Tharindu Perera")).toBeInTheDocument();
  });

  it("filtering team balances by client matches an employee assigned to ANY of their current clients (Scenario 8)", async () => {
    vi.mocked(api.getTeamBalances).mockResolvedValue([
      ...mockTeamBalances,
      {
        employee_id: "3",
        employee_number: "241",
        employee_name: "Dual Client Employee",
        first_name: "Dual",
        last_name: "Client",
        preferred_name: "",
        has_photo: false,
        clients: [
          { id: "c1", name: "Acme Corp" },
          { id: "c2", name: "Beta Logistics" },
        ],
        client_id: null,
        client_name: "Acme Corp, Beta Logistics",
        is_internal_bench: false,
        classification: "external" as const,
        balances: [{ leave_type_name: "Leave", balance: 80, used_year_to_date: 0, units: "hours" }],
      },
    ]);
    render(<LeaveView />);
    await waitFor(() => expect(screen.getAllByText("Dual Client Employee").length).toBeGreaterThan(0));

    const balancesSection = screen.getByRole("region", { name: "Leave balances by team member" });
    const user = userEvent.setup();

    // Filtering by the SECOND of the dual employee's two current clients
    // (one neither single-client employee belongs to) must still keep them
    // visible - a multi-client employee matches on ANY current client, not
    // just a "primary" one.
    await user.click(within(balancesSection).getByLabelText("Filter team balances by client"));
    await user.click(await screen.findByRole("option", { name: "Beta Logistics" }));
    expect(within(balancesSection).getByText("Dual Client Employee")).toBeInTheDocument();
    // Nadia/Tharindu (Acme Corp only) are correctly excluded by the Beta Logistics filter.
    expect(within(balancesSection).queryByText("Nadia Silva")).not.toBeInTheDocument();
  });

  // LeaveView/AnalyticsSection read `me` via lib/MeContext's useMe(), which
  // only ever has real data inside a <MeProvider> - the other tests in
  // this file never wrap one, so `me` is always the context's null
  // default there (irrelevant to what they assert). These three tests
  // specifically exercise `me`-driven behaviour, so they wrap explicitly
  // and wait for the mocked api.getMe() to actually resolve before
  // asserting on its effect.
  it("hides the Client Breakdown widget for a one-client effective scope (Dev derived-access UX corrections, Issue 4)", async () => {
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u2", email: "cm@example.com", display_name: "CM", is_portal_admin: false,
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_MANAGER", manager_scope: "TEAM_SCOPED" }],
      visible_client_count: 1, represented_client_count: 1, visible_employee_count: 2,
      client_scope_kind: "client", is_business_partner: false, viewing_as: null,
    });
    render(<MeProvider><LeaveView /></MeProvider>);
    await waitFor(() => expect(api.getMe).toHaveBeenCalled());
    await waitFor(() => expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0));
    expect(screen.queryByText("Client Breakdown")).not.toBeInTheDocument();
  });

  it("shows the Client Breakdown widget once effective scope spans more than one client", async () => {
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u3", email: "cm2@example.com", display_name: "CM2", is_portal_admin: false,
      client_relationships: [
        { client_id: "c1", assignment_type: "CLIENT_MANAGER", manager_scope: "TEAM_SCOPED" },
        { client_id: "c2", assignment_type: "CLIENT_MANAGER", manager_scope: "TEAM_SCOPED" },
      ],
      visible_client_count: 2, represented_client_count: 2, visible_employee_count: 2,
      client_scope_kind: "client", is_business_partner: false, viewing_as: null,
    });
    render(<MeProvider><LeaveView /></MeProvider>);
    await waitFor(() => expect(screen.getByText("Client Breakdown")).toBeInTheDocument());
  });

  it("hides the Client Breakdown widget for a Business Partner with a single represented client", async () => {
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u4", email: "bp@example.com", display_name: "BP", is_portal_admin: false,
      client_relationships: [], visible_client_count: 0, represented_client_count: 1,
      visible_employee_count: 2, client_scope_kind: "employee", is_business_partner: true, viewing_as: null,
    });
    render(<MeProvider><LeaveView /></MeProvider>);
    await waitFor(() => expect(api.getMe).toHaveBeenCalled());
    await waitFor(() => expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0));
    expect(screen.queryByText("Client Breakdown")).not.toBeInTheDocument();
  });

  it("shows an empty state when there is no team balance data at all", async () => {
    vi.mocked(api.getTeamBalances).mockResolvedValue([]);
    render(<LeaveView />);
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Leave Management Dashboard" })).toBeInTheDocument()
    );
    expect(screen.getAllByText("No rows.").length).toBeGreaterThan(0);
  });

  it("shows a retry-capable error state when the dashboard fails to load", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.getTeamBalances).mockRejectedValue(new ApiError(500, "Server error"));

    render(<LeaveView />);

    await waitFor(() => expect(screen.getByText("Server error")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("shows 'No leave balance available' for an in-scope employee with no balance data, never a fabricated 0.00h (v2.12.1)", async () => {
    vi.mocked(api.getTeamBalances).mockResolvedValue([
      ...mockTeamBalances,
      {
        employee_id: "4",
        employee_number: "242",
        employee_name: "No Balance Employee",
        first_name: "No",
        last_name: "Balance",
        preferred_name: "",
        has_photo: false,
        clients: [{ id: "c1", name: "Acme Corp" }],
        client_id: "c1",
        client_name: "Acme Corp",
        is_internal_bench: false,
        classification: "external" as const,
        balances: [],
      },
    ]);
    render(<LeaveView />);
    await waitFor(() => expect(screen.getAllByText("No Balance Employee").length).toBeGreaterThan(0));

    const balancesSection = screen.getByRole("region", { name: "Leave balances by team member" });
    // Exactly the one no-data employee gets the explicit marker - the two
    // employees with real balances keep showing their real totals, unaffected.
    expect(within(balancesSection).getAllByText("No leave balance available")).toHaveLength(1);
  });

  it("Export Report and Export Leave Balances buttons are present and enabled once data loads", async () => {
    render(<LeaveView />);
    await waitFor(() => expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0));

    expect(screen.getByRole("button", { name: /Export Report/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Export Leave Balances/ })).toBeEnabled();
  });

  it("Refresh re-fetches the dashboard data", async () => {
    render(<LeaveView />);
    await waitFor(() => expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0));

    // headers is a fresh object identity every render (lib/useAuth.ts), so
    // the fetch effect can legitimately fire more than once on mount alone -
    // this asserts Refresh causes at least one additional fetch beyond
    // whatever the initial load already triggered, not an exact count.
    const callsBeforeRefresh = vi.mocked(api.getTeamBalances).mock.calls.length;
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Refresh/ }));

    await waitFor(() => expect(vi.mocked(api.getTeamBalances).mock.calls.length).toBeGreaterThan(callsBeforeRefresh));
  });
});
