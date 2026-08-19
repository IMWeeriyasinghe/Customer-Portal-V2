import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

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

const mockStaff = [
  { employee_id: "1", display_name: "Nadia Silva", job_title: "Engineer", status: "Active", client_id: "c1", client_name: "Acme Corp", is_internal_bench: false },
  { employee_id: "2", display_name: "Tharindu Perera", job_title: "Analyst", status: "Active", client_id: "c1", client_name: "Acme Corp", is_internal_bench: false },
];

const mockBalances = [
  { leave_type_name: "Leave", as_of_date: "2026-08-18", balance: 40, used_year_to_date: 8, units: "hours" },
  { leave_type_name: "Time Off in Lieu (TOIL)", as_of_date: "2026-08-18", balance: 0, used_year_to_date: 0, units: "hours" },
];

const mockRequests = [
  { leave_type_name: "Leave", bamboo_request_id: "req-1", status: "approved", start_date: "2026-09-01", end_date: "2026-09-03", amount: 24, units: "hours" },
  { leave_type_name: "Leave", bamboo_request_id: "req-2", status: "requested", start_date: "2026-10-01", end_date: "2026-10-01", amount: 8, units: "hours" },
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
    listStaff: vi.fn(),
    getLeaveBalances: vi.fn(),
    getLeaveRequests: vi.fn(),
  },
}));

import { api } from "@/lib/api";
import { LeaveView } from "@/components/LeaveView";

describe("LeaveView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getLeaveBalances).mockResolvedValue(mockBalances);
    vi.mocked(api.getLeaveRequests).mockResolvedValue(mockRequests);
  });

  it("auto-selects the employee when exactly one is visible, and shows their balances", async () => {
    vi.mocked(api.listStaff).mockResolvedValue([mockStaff[0]]);

    render(<LeaveView />);

    await waitFor(() => expect(screen.getByText("Leave balances")).toBeInTheDocument());
    expect(screen.getAllByText("Nadia Silva").length).toBeGreaterThan(0);
    expect(screen.getByText("40")).toBeInTheDocument();
    expect(screen.getByText("Time Off in Lieu (TOIL)")).toBeInTheDocument();
  });

  it("requires an explicit selection when more than one employee is visible", async () => {
    vi.mocked(api.listStaff).mockResolvedValue(mockStaff);

    render(<LeaveView />);

    await waitFor(() => expect(screen.getByLabelText("Select employee")).toBeInTheDocument());
    expect(screen.getByText("Select an employee to view their leave.")).toBeInTheDocument();
    expect(api.getLeaveBalances).not.toHaveBeenCalled();
  });

  it("selecting an employee loads and shows their leave request history with status badges", async () => {
    vi.mocked(api.listStaff).mockResolvedValue(mockStaff);

    render(<LeaveView />);
    await waitFor(() => expect(screen.getByLabelText("Select employee")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Select employee"), "1");

    await waitFor(() => expect(api.getLeaveRequests).toHaveBeenCalledWith(expect.anything(), "1"));
    await waitFor(() => expect(screen.getByText("Leave request history")).toBeInTheDocument());
    const table = within(screen.getByRole("table"));
    expect(table.getByText("approved")).toBeInTheDocument();
    expect(table.getByText("requested")).toBeInTheDocument();
  });

  it("filtering by status narrows the request list without losing other requests permanently", async () => {
    vi.mocked(api.listStaff).mockResolvedValue([mockStaff[0]]);

    render(<LeaveView />);
    await waitFor(() => expect(screen.getByText("Leave request history")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Filter by status"), "approved");

    let table = within(screen.getByRole("table"));
    expect(table.getByText("approved")).toBeInTheDocument();
    expect(table.queryByText("requested")).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Filter by status"), "");
    table = within(screen.getByRole("table"));
    expect(table.getByText("requested")).toBeInTheDocument();
  });

  it("shows an empty state when the selected employee has no leave requests", async () => {
    vi.mocked(api.listStaff).mockResolvedValue([mockStaff[0]]);
    vi.mocked(api.getLeaveRequests).mockResolvedValue([]);

    render(<LeaveView />);

    await waitFor(() => expect(screen.getByText("No leave requests for this employee.")).toBeInTheDocument());
  });

  it("shows an empty state when the caller has no assigned staff at all", async () => {
    vi.mocked(api.listStaff).mockResolvedValue([]);

    render(<LeaveView />);

    await waitFor(() => expect(screen.getByText("No assigned staff to show leave for.")).toBeInTheDocument());
  });

  it("shows a retry-capable error state when the staff list fails to load", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.listStaff).mockRejectedValue(new ApiError(500, "Server error"));

    render(<LeaveView />);

    await waitFor(() => expect(screen.getByText("Server error")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("never leaks another employee's leave data when switching selection", async () => {
    vi.mocked(api.listStaff).mockResolvedValue(mockStaff);

    render(<LeaveView />);
    await waitFor(() => expect(screen.getByLabelText("Select employee")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Select employee"), "1");
    await waitFor(() => expect(screen.getByText("Leave request history")).toBeInTheDocument());

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(api.getLeaveBalances).toHaveBeenLastCalledWith(expect.anything(), "1");
    expect(api.getLeaveRequests).toHaveBeenLastCalledWith(expect.anything(), "1");
  });
});
