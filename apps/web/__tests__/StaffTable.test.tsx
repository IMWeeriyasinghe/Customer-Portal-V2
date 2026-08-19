import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const fakeAuthHeaders = { Authorization: "Bearer fake-token" };

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({
    headers: fakeAuthHeaders,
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
  { employee_id: "1", display_name: "Nadia Silva", job_title: "Engineer", status: "Active", client_id: "c1", client_name: "Acme Corp", is_internal_bench: false, mobile_phone: "+94 71 111 1111", date_of_birth: "1990-01-01", has_photo: false },
  { employee_id: "2", display_name: "Tharindu Perera", job_title: "Analyst", status: "Active", client_id: "c1", client_name: "Acme Corp", is_internal_bench: false, mobile_phone: "", date_of_birth: null, has_photo: false },
  { employee_id: "3", display_name: "Chamari Fernando", job_title: "Engineer", status: "Active", client_id: "c2", client_name: "Beta Logistics", is_internal_bench: false, mobile_phone: "", date_of_birth: null, has_photo: false },
];

const mockDetail = {
  employee_id: "1",
  display_name: "Nadia Silva",
  job_title: "Engineer",
  status: "Active",
  client_id: "c1",
  client_name: "Acme Corp",
  is_internal_bench: false,
  mobile_phone: "+94 71 111 1111",
  date_of_birth: "1990-01-01",
  has_photo: false,
  first_name: "Nadia",
  last_name: "Silva",
  work_email: "nadia@example.com",
  hire_date: "2020-01-01",
  work_pattern: "Standard",
  public_holiday_calendar: "Sri Lanka",
  manager_name: "",
  manager_email: "",
  business_partner_name: null,
  client_relationships: [{ client_id: "c1", client_name: "Acme Corp", is_internal_bench: false }],
};

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
  api: {
    getMe: vi.fn(),
    listStaff: vi.fn(),
    getStaffDetail: vi.fn(),
    getLeaveBalances: vi.fn(),
    getLeaveRequests: vi.fn(),
  },
}));

import { api } from "@/lib/api";
import { StaffTable } from "@/components/StaffTable";

describe("StaffTable", () => {
  beforeEach(() => {
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u1",
      email: "admin@example.com",
      display_name: "Admin",
      is_portal_admin: true,
      client_relationships: [],
      visible_client_count: 2,
      visible_employee_count: 3,
    });
    vi.mocked(api.listStaff).mockResolvedValue(mockStaff);
    vi.mocked(api.getStaffDetail).mockResolvedValue(mockDetail);
    vi.mocked(api.getLeaveBalances).mockResolvedValue([
      { leave_type_name: "Leave", as_of_date: "2026-08-18", balance: 40, used_year_to_date: 8, units: "hours" },
    ]);
    vi.mocked(api.getLeaveRequests).mockResolvedValue([]);
  });

  it("renders all visible staff rows for an admin, including the client column", async () => {
    render(<StaffTable />);

    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());
    expect(screen.getByText("Tharindu Perera")).toBeInTheDocument();
    expect(screen.getByText("Chamari Fernando")).toBeInTheDocument();
    expect(screen.getAllByText("Acme Corp").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Beta Logistics").length).toBeGreaterThan(0);
  });

  it("search narrows the visible rows without expanding beyond the fetched scope", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Search assigned staff"), "Chamari");

    expect(screen.queryByText("Nadia Silva")).not.toBeInTheDocument();
    expect(screen.getByText("Chamari Fernando")).toBeInTheDocument();
  });

  it("role filter narrows rows to the selected job title", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText("Filter by role"), "Analyst");

    expect(screen.queryByText("Nadia Silva")).not.toBeInTheDocument();
    expect(screen.getByText("Tharindu Perera")).toBeInTheDocument();
  });

  it("clicking a row opens the detail panel and loads leave data for that employee only", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));

    await waitFor(() => expect(screen.getByText("nadia@example.com")).toBeInTheDocument());
    expect(api.getStaffDetail).toHaveBeenCalledWith(fakeAuthHeaders, "1");
    expect(api.getLeaveBalances).toHaveBeenCalledWith(fakeAuthHeaders, "1");

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText((_, el) => el?.textContent === "40 hours")).toBeInTheDocument();
  });

  it("shows every authorized client relationship when an employee has more than one", async () => {
    vi.mocked(api.getStaffDetail).mockResolvedValue({
      ...mockDetail,
      client_relationships: [
        { client_id: "c1", client_name: "Acme Corp", is_internal_bench: false },
        { client_id: "c2", client_name: "Beta Logistics", is_internal_bench: false },
      ],
    });

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));

    const dialog = await screen.findByRole("dialog");
    await waitFor(() => expect(within(dialog).getByText(/Acme Corp/)).toBeInTheDocument());
    expect(within(dialog).getByText(/Beta Logistics/)).toBeInTheDocument();
  });

  it("shows a client selector for a non-admin user whose visible data spans multiple clients", async () => {
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u2",
      email: "cs@example.com",
      display_name: "CS Person",
      is_portal_admin: false,
      client_relationships: [
        { client_id: "c1", assignment_type: "DIJI_CS", manager_scope: null },
        { client_id: "c2", assignment_type: "DIJI_CS", manager_scope: null },
      ],
      visible_client_count: 2,
      visible_employee_count: 3,
    });

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    expect(screen.getByLabelText("Filter by client")).toBeInTheDocument();
  });

  it("does not show a client selector for a single-client user", async () => {
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u2",
      email: "cu@example.com",
      display_name: "Client User",
      is_portal_admin: false,
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_USER", manager_scope: null }],
      visible_client_count: 1,
      visible_employee_count: 2,
    });
    vi.mocked(api.listStaff).mockResolvedValue(mockStaff.filter((r) => r.client_id === "c1"));

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    expect(screen.queryByLabelText("Filter by client")).not.toBeInTheDocument();
  });

  it("labels an Internal Bench relationship explicitly, from the server flag", async () => {
    vi.mocked(api.getStaffDetail).mockResolvedValue({
      ...mockDetail,
      client_name: "Dijital Team",
      is_internal_bench: true,
      client_relationships: [{ client_id: "bench", client_name: "Dijital Team", is_internal_bench: true }],
    });

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));

    await waitFor(() => expect(screen.getByText("Internal Bench")).toBeInTheDocument());
  });

  it("shows a session-expired state (not a generic error) on a 401", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.listStaff).mockRejectedValue(new ApiError(401, "Token expired"));

    render(<StaffTable />);

    await waitFor(() => expect(screen.getByText(/session has expired/i)).toBeInTheDocument());
  });
});
