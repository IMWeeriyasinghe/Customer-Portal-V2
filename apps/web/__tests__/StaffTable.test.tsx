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
  { employee_id: "1", assignment_id: "a1", employee_number: "239", display_name: "Nadia Silva", first_name: "Nadia", last_name: "Silva", preferred_name: "", job_title: "Engineer", status: "Active", client_id: "c1", client_name: "Acme Corp", is_internal_bench: false, classification: "external" as const, mobile_phone: "+94 71 111 1111", date_of_birth: "1990-01-01", has_photo: false, employment_lifecycle_state: "ACTIVE" as const, hire_date: null },
  { employee_id: "2", assignment_id: "a2", employee_number: "240", display_name: "Tharindu Perera", first_name: "Tharindu", last_name: "Perera", preferred_name: "", job_title: "Analyst", status: "Active", client_id: "c1", client_name: "Acme Corp", is_internal_bench: false, classification: "external" as const, mobile_phone: "", date_of_birth: null, has_photo: false, employment_lifecycle_state: "ACTIVE" as const, hire_date: null },
  { employee_id: "3", assignment_id: "a3", employee_number: "241", display_name: "Chamari Fernando", first_name: "Chamari", last_name: "Fernando", preferred_name: "", job_title: "Engineer", status: "Active", client_id: "c2", client_name: "Beta Logistics", is_internal_bench: false, classification: "external" as const, mobile_phone: "", date_of_birth: null, has_photo: false, employment_lifecycle_state: "ACTIVE" as const, hire_date: null },
];

const mockDetail = {
  employee_id: "1",
  employee_number: "239",
  display_name: "Nadia Silva",
  job_title: "Engineer",
  status: "Active",
  client_id: "c1",
  client_name: "Acme Corp",
  is_internal_bench: false, classification: "external" as const,
  mobile_phone: "+94 71 111 1111",
  date_of_birth: "1990-01-01",
  has_photo: false,
  first_name: "Nadia",
  last_name: "Silva",
  preferred_name: "",
  work_email: "nadia@example.com",
  hire_date: "2020-01-01",
  work_pattern: "Standard",
  public_holiday_calendar: "Sri Lanka",
  manager_name: "",
  manager_email: "",
  manager_employee_number: "",
  bamboo_employee_id: "366",
  manager_bamboo_id: "",
  employment_lifecycle_state: "ACTIVE" as const,
  assignment_id: "a1",
  client_relationships: [{ client_id: "c1", client_name: "Acme Corp", is_internal_bench: false, classification: "external" as const, assignment_id: "a1" }],
  client_managers: [],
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
      represented_client_count: 2,
      visible_employee_count: 3,
      client_scope_kind: "all", is_business_partner: false, viewing_as: null,
    });
    vi.mocked(api.listStaff).mockResolvedValue(mockStaff);
    vi.mocked(api.getStaffDetail).mockResolvedValue(mockDetail);
    vi.mocked(api.getLeaveBalances).mockResolvedValue([
      {
        leave_type_name: "Leave", as_of_date: "2026-08-18", balance: 40, used_year_to_date: 8, units: "hours",
        time_accrued: 52.5, available_balance: 36, time_scheduled: 4, balance_effective_date: "2026-08-01",
      },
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

  it("shows one row per employee-client assignment for a multi-client employee (Task 5)", async () => {
    vi.mocked(api.listStaff).mockResolvedValue([
      ...mockStaff,
      { employee_id: "1", assignment_id: "a1b", employee_number: "239", display_name: "Nadia Silva", first_name: "Nadia", last_name: "Silva", preferred_name: "", job_title: "Engineer", status: "Active", client_id: "c2", client_name: "Beta Logistics", is_internal_bench: false, classification: "external" as const, mobile_phone: "", date_of_birth: null, has_photo: false, employment_lifecycle_state: "ACTIVE" as const, hire_date: null },
    ]);

    render(<StaffTable />);
    await waitFor(() => expect(screen.getAllByText("Nadia Silva")).toHaveLength(2));

    // Duplicate employee names are acceptable/required here - each row
    // still carries its own distinct client.
    expect(screen.getAllByText("Acme Corp").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Beta Logistics").length).toBeGreaterThan(0);
  });

  it("shows a Future Starter indicator and lets it be filtered (Task 4)", async () => {
    vi.mocked(api.listStaff).mockResolvedValue([
      ...mockStaff,
      {
        employee_id: "4", assignment_id: null, employee_number: "", display_name: "Future Person",
        first_name: "Future", last_name: "Person", preferred_name: "",
        job_title: "", status: "Inactive", client_id: null, client_name: null, is_internal_bench: false,
        classification: "external" as const, mobile_phone: "", date_of_birth: null, has_photo: false,
        employment_lifecycle_state: "FUTURE_STARTER" as const, hire_date: "2026-09-15",
      },
    ]);

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Future Person")).toBeInTheDocument());
    expect(screen.getByText("Future Starter")).toBeInTheDocument();
    expect(screen.getByText(/Starts/)).toBeInTheDocument();
    expect(screen.getByText("Not yet available")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByLabelText("Filter by employment status"));
    await user.click(await screen.findByRole("option", { name: /Future Starter/ }));

    expect(screen.queryByText("Nadia Silva")).not.toBeInTheDocument();
    expect(screen.getByText("Future Person")).toBeInTheDocument();
  });

  it("search narrows the visible rows without expanding beyond the fetched scope", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Search assigned staff"), "Chamari");

    expect(screen.queryByText("Nadia Silva")).not.toBeInTheDocument();
    expect(screen.getByText("Chamari Fernando")).toBeInTheDocument();
  });

  it("renders a surname-equal-preferred employee as the server-resolved legal name and keeps them searchable by legal first/last name", async () => {
    // Server resolves preferred 'Afra' == last 'Afra' -> 'Mohamed Afra'
    // (never 'Afra Afra'). The client only renders that string; this guards
    // that the on-page filter still matches the legal first and last names.
    vi.mocked(api.listStaff).mockResolvedValue([
      { employee_id: "9", assignment_id: "a9", employee_number: "299", display_name: "Mohamed Afra", first_name: "Mohamed", last_name: "Afra", preferred_name: "Afra", job_title: "Engineer", status: "Active", client_id: "c1", client_name: "Acme Corp", is_internal_bench: false, classification: "external" as const, mobile_phone: "", date_of_birth: null, has_photo: false, employment_lifecycle_state: "ACTIVE" as const, hire_date: null },
      ...mockStaff,
    ]);

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Mohamed Afra")).toBeInTheDocument());
    expect(screen.queryByText("Afra Afra")).not.toBeInTheDocument();

    const user = userEvent.setup();
    const box = screen.getByLabelText("Search assigned staff");

    await user.type(box, "mohamed");
    expect(screen.getByText("Mohamed Afra")).toBeInTheDocument();
    expect(screen.queryByText("Nadia Silva")).not.toBeInTheDocument();

    await user.clear(box);
    await user.type(box, "afra");
    expect(screen.getByText("Mohamed Afra")).toBeInTheDocument();
  });

  it("role filter narrows rows to the selected job title", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    const roleFilter = screen.getByLabelText("Filter by role");
    await user.click(roleFilter);
    await user.click(await screen.findByRole("option", { name: "Analyst" }));

    expect(screen.queryByText("Nadia Silva")).not.toBeInTheDocument();
    expect(screen.getByText("Tharindu Perera")).toBeInTheDocument();
  });

  it("clicking a row opens the detail panel and loads leave data for that employee only", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));

    await waitFor(() => expect(screen.getByText("nadia@example.com")).toBeInTheDocument());
    expect(api.getStaffDetail).toHaveBeenCalledWith(fakeAuthHeaders, "1", "c1");
    expect(api.getLeaveBalances).toHaveBeenCalledWith(fakeAuthHeaders, "1");

    // jsdom's default viewport is desktop-width, so the detail panel
    // renders as a non-modal docked region here, not a dialog (fixes the
    // "two clicks to switch rows" bug - the panel no longer captures
    // clicks on the table behind it at desktop widths).
    const panel = screen.getByRole("region", { name: "Team member details" });
    expect(within(panel).getByText((_, el) => el?.textContent === "40.00h current balance")).toBeInTheDocument();
    // Backlog #2: BambooHR accrual metrics, all in hours (backlog #3).
    expect(within(panel).getByText("52.50h")).toBeInTheDocument(); // Accrued
    expect(within(panel).getByText("8.00h")).toBeInTheDocument(); // Taken
    expect(within(panel).getByText("4.00h")).toBeInTheDocument(); // Scheduled
    expect(within(panel).getByText("36.00h")).toBeInTheDocument(); // Available
    expect(within(panel).queryByText(/adjust/i)).not.toBeInTheDocument();
  });

  it("clicking a different row switches the panel in one click, A to B to C", async () => {
    vi.mocked(api.getStaffDetail).mockImplementation(async (_headers, id) => ({
      ...mockDetail,
      employee_id: id,
      display_name: mockStaff.find((r) => r.employee_id === id)!.display_name,
    }));

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));
    await waitFor(() => expect(api.getStaffDetail).toHaveBeenCalledWith(fakeAuthHeaders, "1", "c1"));

    await user.click(screen.getByText("Tharindu Perera"));
    await waitFor(() => expect(api.getStaffDetail).toHaveBeenCalledWith(fakeAuthHeaders, "2", "c1"));

    await user.click(screen.getByText("Chamari Fernando"));
    await waitFor(() => expect(api.getStaffDetail).toHaveBeenCalledWith(fakeAuthHeaders, "3", "c2"));

    const panel = screen.getByRole("region", { name: "Team member details" });
    await waitFor(() => expect(within(panel).getByText("Chamari Fernando")).toBeInTheDocument());
  });

  it("clicking genuine empty space closes the panel", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));
    await waitFor(() => expect(screen.getByRole("region", { name: "Team member details" })).toBeInTheDocument());

    // The outer page heading is outside the table region, the controls
    // region, and the panel itself - genuine empty space.
    await user.click(screen.getByRole("heading", { name: "Assigned Team" }));

    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Team member details" })).not.toBeInTheDocument()
    );
  });

  it("positions the desktop detail panel below the shared header-height token, never overlapping it", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));
    const panel = await screen.findByRole("region", { name: "Team member details" });

    expect(panel.style.top).toBe("calc(var(--dt-header-height) + 0.5rem)");
    expect(panel.style.zIndex).toBe("var(--dt-z-panel)");
  });

  it("clicking inside the detail panel does not close it", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));
    const panel = await screen.findByRole("region", { name: "Team member details" });
    await waitFor(() => expect(within(panel).getByText("nadia@example.com")).toBeInTheDocument());

    await user.click(within(panel).getByText("Nadia Silva"));

    expect(screen.getByRole("region", { name: "Team member details" })).toBeInTheDocument();
  });

  it("clicking a search/filter control does not close the panel", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));
    await waitFor(() => expect(screen.getByRole("region", { name: "Team member details" })).toBeInTheDocument());

    await user.click(screen.getByLabelText("Search assigned staff"));

    expect(screen.getByRole("region", { name: "Team member details" })).toBeInTheDocument();
  });

  it("Escape still closes the panel", async () => {
    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));
    await waitFor(() => expect(screen.getByRole("region", { name: "Team member details" })).toBeInTheDocument());

    await user.keyboard("{Escape}");

    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Team member details" })).not.toBeInTheDocument()
    );
  });

  it("a late-arriving response for a previously-selected row never overwrites the currently-selected one", async () => {
    let resolveNadia!: (value: typeof mockDetail) => void;
    vi.mocked(api.getStaffDetail).mockImplementation(async (_headers, id) => {
      if (id === "1") {
        return new Promise((resolve) => {
          resolveNadia = resolve;
        });
      }
      return { ...mockDetail, employee_id: id, display_name: "Tharindu Perera" };
    });

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva")); // A - fetch never resolves yet
    await user.click(screen.getByText("Tharindu Perera")); // B - resolves immediately

    const panel = await screen.findByRole("region", { name: "Team member details" });
    await waitFor(() => expect(within(panel).getByText("Tharindu Perera")).toBeInTheDocument());

    // A's late response now arrives - must not overwrite B's panel.
    resolveNadia({ ...mockDetail, employee_id: "1", display_name: "Nadia Silva" });
    await new Promise((r) => setTimeout(r, 0));

    expect(within(panel).getByText("Tharindu Perera")).toBeInTheDocument();
  });

  it("scopes the detail panel to only the selected row's own client relationship (Task 6)", async () => {
    vi.mocked(api.getStaffDetail).mockResolvedValue({
      ...mockDetail,
      client_relationships: [
        { client_id: "c1", client_name: "Acme Corp", is_internal_bench: false, classification: "external" as const, assignment_id: "a1" },
      ],
    });

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));

    const panel = await screen.findByRole("region", { name: "Team member details" });
    await waitFor(() => expect(within(panel).getByText(/Acme Corp/)).toBeInTheDocument());
    // Never shows a relationship it wasn't scoped to.
    expect(within(panel).queryByText(/Beta Logistics/)).not.toBeInTheDocument();

    // The row's own client_id was passed through to the detail fetch.
    expect(api.getStaffDetail).toHaveBeenCalledWith(fakeAuthHeaders, "1", "c1");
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
      represented_client_count: 2,
      visible_employee_count: 3,
      client_scope_kind: "assigned", is_business_partner: false, viewing_as: null,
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
      represented_client_count: 1,
      visible_employee_count: 2,
      client_scope_kind: "client", is_business_partner: false, viewing_as: null,
    });
    vi.mocked(api.listStaff).mockResolvedValue(mockStaff.filter((r) => r.client_id === "c1"));

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    expect(screen.queryByLabelText("Filter by client")).not.toBeInTheDocument();
  });

  it("shows a Dijital Team/Internal Bench client name plainly, with no classification badge (Task 2)", async () => {
    vi.mocked(api.getStaffDetail).mockResolvedValue({
      ...mockDetail,
      client_name: "Internal Bench",
      is_internal_bench: true, classification: "internal_bench" as const,
      client_relationships: [
        { client_id: "bench", client_name: "Internal Bench", is_internal_bench: true, classification: "internal_bench" as const, assignment_id: "a1" },
      ],
    });

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));

    const panel = await screen.findByRole("region", { name: "Team member details" });
    await waitFor(() => expect(within(panel).getByText("Internal Bench")).toBeInTheDocument());
    // No separate "Internal Bench" badge redundantly next to the client
    // name - just the one plain client-name value (Task 2).
    expect(within(panel).getAllByText("Internal Bench")).toHaveLength(1);
  });

  it("never shows a Needs Review badge in the panel, even for an unreconciled legacy relationship", async () => {
    vi.mocked(api.getStaffDetail).mockResolvedValue({
      ...mockDetail,
      client_name: "Dijital Team",
      is_internal_bench: false, classification: "needs_review" as const,
      client_relationships: [
        { client_id: "legacy", client_name: "Dijital Team", is_internal_bench: false, classification: "needs_review" as const, assignment_id: "a1" },
      ],
    });

    render(<StaffTable />);
    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Nadia Silva"));

    const panel = await screen.findByRole("region", { name: "Team member details" });
    await waitFor(() => expect(within(panel).getByText("Dijital Team")).toBeInTheDocument());
    expect(within(panel).queryByText("Needs Review")).not.toBeInTheDocument();
    expect(within(panel).queryByText("Internal Bench")).not.toBeInTheDocument();
  });

  it("shows a session-expired state (not a generic error) on a 401", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.listStaff).mockRejectedValue(new ApiError(401, "Token expired"));

    render(<StaffTable />);

    await waitFor(() => expect(screen.getByText(/session has expired/i)).toBeInTheDocument());
  });

  describe("detail panel - Assigned Client Manager section", () => {
    async function openNadiaPanel() {
      render(<StaffTable />);
      await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());
      await userEvent.setup().click(screen.getByText("Nadia Silva"));
      return screen.findByRole("region", { name: "Team member details" });
    }

    it("uses the singular heading and shows the one linked manager", async () => {
      vi.mocked(api.getStaffDetail).mockResolvedValue({
        ...mockDetail,
        client_managers: [{ id: "m1", name: "Detail Panel Manager A", email: "cm.detail.a@example.com", phone: "+94 71 000 0010" }],
      });

      const panel = await openNadiaPanel();
      await waitFor(() => expect(within(panel).getByText("Assigned Client Manager")).toBeInTheDocument());
      expect(within(panel).queryByText("Assigned Client Managers")).not.toBeInTheDocument();
      expect(within(panel).getByText("Detail Panel Manager A")).toBeInTheDocument();
      expect(within(panel).getByText(/cm\.detail\.a@example\.com/)).toBeInTheDocument();
    });

    it("uses the plural heading and lists every linked manager", async () => {
      vi.mocked(api.getStaffDetail).mockResolvedValue({
        ...mockDetail,
        client_managers: [
          { id: "m1", name: "Detail Panel Manager A", email: "cm.detail.a@example.com", phone: "" },
          { id: "m2", name: "Detail Panel Manager B", email: "cm.detail.b@example.com", phone: "" },
        ],
      });

      const panel = await openNadiaPanel();
      await waitFor(() => expect(within(panel).getByText("Assigned Client Managers")).toBeInTheDocument());
      expect(within(panel).getByText("Detail Panel Manager A")).toBeInTheDocument();
      expect(within(panel).getByText("Detail Panel Manager B")).toBeInTheDocument();
    });

    it("shows the empty state when no manager is linked", async () => {
      vi.mocked(api.getStaffDetail).mockResolvedValue({ ...mockDetail, client_managers: [] });

      const panel = await openNadiaPanel();
      await waitFor(() => expect(within(panel).getByText("No Client Manager assigned")).toBeInTheDocument());
      // Singular heading label is still rendered; plural is not.
      expect(within(panel).getByText("Assigned Client Manager")).toBeInTheDocument();
      expect(within(panel).queryByText("Assigned Client Managers")).not.toBeInTheDocument();
    });
  });
});
