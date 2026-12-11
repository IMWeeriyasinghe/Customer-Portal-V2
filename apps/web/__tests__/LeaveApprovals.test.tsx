import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

let searchParams = new URLSearchParams();
vi.mock("next/navigation", () => ({ useSearchParams: () => searchParams }));

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({ headers: { Authorization: "Bearer fake-token" }, loading: false, mode: "msal" }),
}));

let mockMe: Record<string, unknown> | null = null;
vi.mock("@/lib/MeContext", () => ({ useMe: () => ({ me: mockMe, loading: false, error: null, refetchMe: () => {} }) }));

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
    getTeamBalances: vi.fn(),
    getRecentRequests: vi.fn(),
    listLeaveApprovals: vi.fn(),
    getLeaveApproval: vi.fn(),
    getLeaveApprovalCount: vi.fn(),
    listLeaveNotifications: vi.fn(() =>
      Promise.resolve({ enabled: true, read_only: false, preview: false, unread: 0, items: [] }),
    ),
    markLeaveNotificationsRead: vi.fn(() => Promise.resolve({ changed: 0, unread: 0 })),
    decideLeaveRequest: vi.fn(),
    checkLeaveDecisionStatus: vi.fn(),
    seedSyntheticLeaveApprovals: vi.fn(),
    removeSyntheticLeaveApprovals: vi.fn(),
  },
}));

import { api, ApiError, type LeaveApprovalList, type LeaveApprovalRow } from "@/lib/api";
import { LeaveView } from "@/components/LeaveView";
import { LeaveApprovalsPanel } from "@/components/leave/LeaveApprovalsPanel";
import { LeaveApprovalDashboardTile, LeaveApprovalNavBadge } from "@/components/leave/LeaveApprovalIndicators";
import { msalConfig } from "@/lib/msal";

const baseMe = {
  user_id: "u1",
  email: "cu@example.com",
  display_name: "Client User",
  is_portal_admin: false,
  client_relationships: [],
  visible_client_count: 1,
  represented_client_count: 1,
  visible_employee_count: 2,
  client_scope_kind: "assigned",
  is_business_partner: false,
  viewing_as: null,
  can_approve_leave: true,
};

function row(overrides: Partial<LeaveApprovalRow> = {}): LeaveApprovalRow {
  return {
    id: "r1",
    bamboo_request_id: "500",
    employee_id: "e1",
    employee_name: "Nadia Silva",
    client: { id: "c1", name: "Acme Corp" },
    leave_type: "Annual",
    start_date: "2027-01-10",
    end_date: "2027-01-11",
    amount: 2,
    units: "days",
    submitted_at: "2026-12-01T08:00:00Z",
    status: "requested",
    display_status: "pending_approval",
    request_version: "v1",
    can_act: true,
    decision: null,
    ...overrides,
  };
}

function list(rows: LeaveApprovalRow[], overrides: Partial<LeaveApprovalList> = {}): LeaveApprovalList {
  return {
    rows,
    total: rows.length,
    page: 1,
    page_size: 10,
    summary: { pending: rows.length, approved: 3, rejected: 1, history_window_days: 90 },
    read_only: false,
    is_global: false,
    clients: [{ id: "c1", name: "Acme Corp" }],
    leave_types: ["Annual"],
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  searchParams = new URLSearchParams();
  mockMe = { ...baseMe };
  vi.mocked(api.getTeamBalances).mockResolvedValue([]);
  vi.mocked(api.getRecentRequests).mockResolvedValue([]);
  vi.mocked(api.getLeaveApprovalCount).mockResolvedValue({ enabled: true, pending: 2 });
  vi.mocked(api.listLeaveApprovals).mockResolvedValue(list([row()]));
});

describe("Leave Approvals tab visibility", () => {
  it("shows the Leave Approvals tab when the user can approve leave", async () => {
    render(<LeaveView />);
    expect(await screen.findByRole("tab", { name: /Leave Approvals/ })).toBeInTheDocument();
  });

  it("hides the tab without the capability", async () => {
    mockMe = { ...baseMe, can_approve_leave: false };
    render(<LeaveView />);
    await screen.findByRole("heading", { name: "Leave Management Dashboard" });
    expect(screen.queryByRole("tab", { name: /Leave Approvals/ })).not.toBeInTheDocument();
  });

  it("hides the tab and every actionable indicator during View-As", async () => {
    mockMe = { ...baseMe, viewing_as: { session_id: "s" } };
    searchParams = new URLSearchParams("tab=approvals");
    render(
      <>
        <LeaveView />
        <LeaveApprovalNavBadge collapsed={false} />
        <LeaveApprovalDashboardTile />
      </>,
    );
    await screen.findByRole("heading", { name: "Leave Management Dashboard" });
    expect(screen.queryByRole("tab", { name: /Leave Approvals/ })).not.toBeInTheDocument();
    expect(screen.queryByTestId("leave-approval-nav-badge")).not.toBeInTheDocument();
    expect(screen.queryByTestId("leave-approval-dashboard-tile")).not.toBeInTheDocument();
    expect(api.getLeaveApprovalCount).not.toHaveBeenCalled();
    expect(api.listLeaveApprovals).not.toHaveBeenCalled();
  });

  it("describes the page by capability: approvers can act, others and View-As are read-only", async () => {
    const { unmount } = render(<LeaveView />);
    expect(await screen.findByTestId("leave-hero-subtitle")).toHaveTextContent(/approve or reject pending leave requests/);
    expect(screen.getByTestId("leave-hero-subtitle")).not.toHaveTextContent(/Read-only/);
    unmount();

    for (const me of [{ ...baseMe, can_approve_leave: false }, { ...baseMe, viewing_as: { session_id: "s" } }]) {
      mockMe = me;
      const view = render(<LeaveView />);
      expect(await screen.findByTestId("leave-hero-subtitle")).toHaveTextContent(/Read-only\./);
      expect(screen.getByTestId("leave-hero-subtitle")).not.toHaveTextContent(/approve or reject/);
      view.unmount();
    }
  });

  it("opens the approvals tab from ?tab=approvals", async () => {
    searchParams = new URLSearchParams("tab=approvals");
    render(<LeaveView />);
    expect(await screen.findByRole("heading", { name: "Team Member Leave Approval" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Leave Approvals/ })).toHaveAttribute("aria-selected", "true");
  });
});

describe("Indicators", () => {
  it("shows the nav badge and dashboard tile with the pending count", async () => {
    render(
      <>
        <LeaveApprovalNavBadge collapsed={false} />
        <LeaveApprovalDashboardTile />
      </>,
    );
    expect(await screen.findByTestId("leave-approval-nav-badge")).toHaveTextContent("2");
    const tile = screen.getByTestId("leave-approval-dashboard-tile");
    expect(tile).toHaveAttribute("href", "/leave?tab=approvals");
    expect(tile).toHaveTextContent("2 leave requests are waiting for your approval");
  });

  it("shows nothing when there is nothing pending", async () => {
    vi.mocked(api.getLeaveApprovalCount).mockResolvedValue({ enabled: true, pending: 0 });
    render(<LeaveApprovalDashboardTile />);
    await waitFor(() => expect(api.getLeaveApprovalCount).toHaveBeenCalled());
    expect(screen.queryByTestId("leave-approval-dashboard-tile")).not.toBeInTheDocument();
  });
});

describe("LeaveApprovalsPanel", () => {
  it("renders summary chips, the table and status badges", async () => {
    render(<LeaveApprovalsPanel />);
    const table = await screen.findByRole("table");
    expect(within(table).getByText("Nadia Silva")).toBeInTheDocument();
    expect(within(table).getByText("Pending approval")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Approved 3/ })).toBeInTheDocument();
    expect(screen.getByText(/last 90 days/)).toBeInTheDocument();
  });

  it("changing a status filter requests page 1 of that status", async () => {
    const user = userEvent.setup();
    render(<LeaveApprovalsPanel />);
    await screen.findByRole("table");
    await user.click(screen.getByRole("button", { name: /Rejected 1/ }));
    await waitFor(() =>
      expect(api.listLeaveApprovals).toHaveBeenLastCalledWith(
        expect.anything(),
        expect.objectContaining({ status: "rejected", page: 1 }),
      ),
    );
  });

  it("paginates 10 per page", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(list([row()], { total: 23 }));
    render(<LeaveApprovalsPanel />);
    await screen.findByText(/23 requests · page 1 of 3/);
    const pager = screen.getByRole("navigation", { name: "Pagination" });
    await user.click(within(pager).getByRole("button", { name: "2" }));
    await waitFor(() =>
      expect(api.listLeaveApprovals).toHaveBeenLastCalledWith(expect.anything(), expect.objectContaining({ page: 2 })),
    );
  });

  it("approves once after confirmation and sends the reviewed version and note", async () => {
    const user = userEvent.setup();
    vi.mocked(api.decideLeaveRequest).mockResolvedValue({
      state: "confirmed",
      code: null,
      message: "Leave request approved. BambooHR has been updated.",
      request: row({ display_status: "approved", status: "approved", can_act: false }),
    });
    render(<LeaveApprovalsPanel />);
    await user.click(await screen.findByRole("button", { name: "Review leave request for Nadia Silva" }));
    const drawer = screen.getByRole("dialog");
    await user.type(within(drawer).getByLabelText(/Note to BambooHR/), "Enjoy");
    await user.click(within(drawer).getByRole("button", { name: "Approve" }));
    const confirm = screen.getByRole("alertdialog");
    expect(confirm).toHaveTextContent("final");
    await user.click(within(confirm).getByRole("button", { name: "Yes, approve" }));
    await waitFor(() => expect(api.decideLeaveRequest).toHaveBeenCalledTimes(1));
    expect(api.decideLeaveRequest).toHaveBeenCalledWith(expect.anything(), "r1", {
      decision: "approve",
      request_version: "v1",
      note: "Enjoy",
    });
    expect(await screen.findByText("Leave request approved. BambooHR has been updated.")).toBeInTheDocument();
  });

  it("cancelling the confirmation sends nothing", async () => {
    const user = userEvent.setup();
    render(<LeaveApprovalsPanel />);
    await user.click(await screen.findByRole("button", { name: "Review leave request for Nadia Silva" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Reject" }));
    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Cancel" }));
    expect(api.decideLeaveRequest).not.toHaveBeenCalled();
  });

  it("shows a conflict error and never retries the POST", async () => {
    const user = userEvent.setup();
    vi.mocked(api.decideLeaveRequest).mockRejectedValue(
      new ApiError(409, "This request has already been handled in BambooHR.", "unknown"),
    );
    render(<LeaveApprovalsPanel />);
    await user.click(await screen.findByRole("button", { name: "Review leave request for Nadia Silva" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Yes, approve" }));
    expect((await screen.findAllByText("This request has already been handled in BambooHR.")).length).toBeGreaterThan(0);
    expect(api.decideLeaveRequest).toHaveBeenCalledTimes(1);
  });

  it("confirmation pending offers Check status (a read) instead of resubmitting", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(
      list([row({ display_status: "confirmation_pending", can_act: false })]),
    );
    vi.mocked(api.checkLeaveDecisionStatus).mockResolvedValue(
      row({ display_status: "approved", status: "approved", can_act: false }),
    );
    render(<LeaveApprovalsPanel />);
    await user.click(await screen.findByRole("button", { name: "View leave request for Nadia Silva" }));
    const drawer = screen.getByRole("dialog");
    expect(within(drawer).queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Check status" }));
    expect(api.checkLeaveDecisionStatus).toHaveBeenCalledWith(expect.anything(), "r1");
    expect(await screen.findByText("Status updated: Approved.")).toBeInTheDocument();
  });

  it("read-only responses show no decision controls", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(list([row({ can_act: false })], { read_only: true }));
    render(<LeaveApprovalsPanel />);
    expect(await screen.findByText(/Read-only while viewing as another user/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "View leave request for Nadia Silva" }));
    expect(within(screen.getByRole("dialog")).queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("opens the request from an email deep link", async () => {
    searchParams = new URLSearchParams("tab=approvals&request=r9");
    vi.mocked(api.getLeaveApproval).mockResolvedValue(row({ id: "r9", employee_name: "Chamari Fernando" }));
    render(<LeaveApprovalsPanel />);
    expect(await screen.findByRole("dialog", { name: /Chamari Fernando/ })).toBeInTheDocument();
    expect(api.getLeaveApproval).toHaveBeenCalledWith(expect.anything(), "r9");
  });

  it("Super Administrator view shows every authorised client and '-' when none", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(
      list(
        [
          row({
            clients: [
              { id: "c1", name: "Acme Corp" },
              { id: "c2", name: "Beta Logistics" },
            ],
          }),
          row({ id: "r2", employee_name: "Tharindu Perera", client: null, clients: [] }),
        ],
        { is_global: true },
      ),
    );
    render(<LeaveApprovalsPanel />);
    expect(await screen.findByText("Acme Corp +1")).toBeInTheDocument();
    expect(screen.getByText("Acme Corp +1")).toHaveAttribute("title", "Acme Corp, Beta Logistics");
    const tharinduRow = screen.getByText("Tharindu Perera").closest("tr") as HTMLElement;
    expect(within(tharinduRow).getByText("-")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Review leave request for Nadia Silva" }));
    const dialog = screen.getByRole("dialog");
    const requestInfo = within(dialog).getByTestId("drawer-request");
    expect(within(requestInfo).getByText("Clients")).toBeInTheDocument();
    expect(within(requestInfo).getByText("Acme Corp, Beta Logistics")).toBeInTheDocument();
  });

  it("never names the portal user when the actor is unconfirmed", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(
      list([
        row({
          status: "approved",
          display_status: "approved",
          can_act: false,
          decision: {
            decision: "approve",
            state: "confirmed",
            actor_name: null,
            decided_at: "2026-12-02T10:00:00Z",
            source: "bamboohr_sync",
            error_code: null,
            outcome_confirmed: true,
            actor_confirmed: false,
            portal_attempted: true,
          },
        }),
      ]),
    );
    render(<LeaveApprovalsPanel />);
    await user.click(await screen.findByRole("button", { name: "View leave request for Nadia Silva" }));
    const dialog = screen.getByRole("dialog");
    // v2.30.0: observed via sync - never "decided in BambooHR", never the portal user.
    expect(within(dialog).getByText("Observed via BambooHR sync — approval source unverified")).toBeInTheDocument();
    expect(within(dialog).queryByText(/In the portal/)).not.toBeInTheDocument();
    expect(within(dialog).queryByText(/Decided in BambooHR|In BambooHR/)).not.toBeInTheDocument();
  });

  it("shows an empty state when nothing is pending", async () => {
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(list([]));
    render(<LeaveApprovalsPanel />);
    expect(await screen.findByText("No leave requests are waiting for approval")).toBeInTheDocument();
  });
});

describe("Sign-in return URL", () => {
  it("MSAL returns to the requested page (deep link) after sign-in", () => {
    // navigateToLoginRequestUrl defaults to true; it must not be disabled, or
    // the email link /leave?tab=approvals&request=<id> would land on the root.
    expect((msalConfig.auth as { navigateToLoginRequestUrl?: boolean }).navigateToLoginRequestUrl).not.toBe(false);
  });
});

describe("Synthetic test data controls (non-production)", () => {
  const synthetic = () => list([row()], { synthetic_enabled: true, writeback_enabled: false } as Partial<LeaveApprovalList>);

  it("shows Load / Remove only to administrators when synthetic data is enabled, and loads on click", async () => {
    const user = userEvent.setup();
    mockMe = { ...baseMe, roles: ["portal_super_administrator"] };
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(synthetic());
    vi.mocked(api.seedSyntheticLeaveApprovals).mockResolvedValue({
      client_id: "s1", client_name: "[Synthetic] Leave Approval Demo", employees: 8, requests: 26, created: true,
    });
    render(<LeaveApprovalsPanel />);
    const controls = await screen.findByTestId("synthetic-controls");
    await user.click(within(controls).getByRole("button", { name: "Load synthetic test data" }));
    expect(api.seedSyntheticLeaveApprovals).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(/Synthetic test data loaded: 26 requests/)).toBeInTheDocument();
  });

  it("is hidden for a client user, when synthetic data is off, and during View-As", async () => {
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(synthetic());
    const { unmount } = render(<LeaveApprovalsPanel />);
    await screen.findByText(/Nadia Silva/);
    expect(screen.queryByTestId("synthetic-controls")).not.toBeInTheDocument();
    unmount();

    mockMe = { ...baseMe, roles: ["portal_administrator"] };
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(list([row()]));
    const second = render(<LeaveApprovalsPanel />);
    await screen.findByText(/Nadia Silva/);
    expect(screen.queryByTestId("synthetic-controls")).not.toBeInTheDocument();
    second.unmount();

    mockMe = { ...baseMe, roles: ["portal_administrator"], viewing_as: { session_id: "s" } };
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(synthetic());
    render(<LeaveApprovalsPanel />);
    await screen.findByText(/Nadia Silva/);
    expect(screen.queryByTestId("synthetic-controls")).not.toBeInTheDocument();
  });
});
