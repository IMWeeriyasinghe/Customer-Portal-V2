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
    getRequestApprovalHistory: vi.fn(),
  },
}));

import { api, type ApprovalProvenance, type LeaveApprovalList, type LeaveApprovalRow, type RecentRequestRow } from "@/lib/api";
import { LeaveView } from "@/components/LeaveView";
import { LeaveApprovalsPanel } from "@/components/leave/LeaveApprovalsPanel";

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


const portal: ApprovalProvenance = {
  origin: "customer_portal",
  origin_label: "Customer Portal",
  decision: "approve",
  approver_name: "Casey Approver",
  approver_email: null,
  approver_role: null,
  approver_note: "Enjoy",
  decided_at: "2026-12-02T10:00:00Z",
  confirmation: "confirmed",
  synthetic: false,
  synthetic_label: "",
};

function recent(overrides: Partial<RecentRequestRow> = {}): RecentRequestRow {
  return {
    employee_id: "e1",
    employee_number: "1",
    employee_name: "Nadia Silva",
    first_name: "Nadia",
    last_name: "Silva",
    preferred_name: "",
    has_photo: false,
    clients: [{ id: "c1", name: "Acme Corp" }],
    client_id: "c1",
    client_name: "Acme Corp",
    is_internal_bench: false,
    classification: "external",
    leave_type_name: "Annual",
    bamboo_request_id: "500",
    status: "approved",
    start_date: "2026-12-01",
    end_date: "2026-12-02",
    amount: 2,
    units: "days",
    duration_days: 2,
    request_id: "lr1",
    approval: portal,
    ...overrides,
  } as RecentRequestRow;
}

beforeEach(() => {
  vi.clearAllMocks();
  searchParams = new URLSearchParams();
  mockMe = { ...baseMe };
  vi.mocked(api.getTeamBalances).mockResolvedValue([]);
  vi.mocked(api.getLeaveApprovalCount).mockResolvedValue({ enabled: true, pending: 0 });
  vi.mocked(api.getRecentRequests).mockResolvedValue([
    recent(),
    recent({ bamboo_request_id: "501", employee_name: "Tharindu Perera", first_name: "Tharindu", last_name: "Perera",
      request_id: "lr2", approval: { ...portal, origin: "unverified", origin_label: "Approval source unverified", approver_name: null, approver_note: "", confirmation: "unavailable" } }),
    recent({ bamboo_request_id: "502", employee_name: "Ishara Fernando", first_name: "Ishara", last_name: "Fernando",
      request_id: "lr3", status: "requested", approval: null }),
  ]);
  vi.mocked(api.getRequestApprovalHistory).mockResolvedValue([
    { at: "2026-12-01T08:00:00Z", kind: "submitted", label: "Submitted in BambooHR", available: true },
    { at: "2026-12-02T10:00:00Z", kind: "portal_decision", label: "Approval submitted in the Customer Portal", available: true, actor_name: "Casey Approver" },
    { at: null, kind: "synced_decision", label: "Decision seen by BambooHR sync - approver information unavailable", available: false, actor_unavailable_reason: "Approver information unavailable" },
  ]);
  vi.mocked(api.listLeaveApprovals).mockResolvedValue(list([row()]));
});

describe("Recent Requests approval provenance", () => {
  it("shows the compact Approval Source / By cell; pending shows no approver", async () => {
    render(<LeaveView />);
    expect(await screen.findByRole("button", { name: /Approval Source \/ By/ })).toBeInTheDocument();
    expect(screen.getAllByTestId("approval-origin").map((e) => e.textContent)).toEqual(
      expect.arrayContaining(["Customer Portal", expect.stringContaining("Approval source unverified")]),
    );
    expect(screen.getByText("Casey Approver")).toBeInTheDocument();
    expect(screen.getByText("Approver information unavailable")).toBeInTheDocument();
    const pendingRow = screen.getByText("Ishara Fernando").closest("tr")!;
    expect(within(pendingRow).queryByTestId("approval-origin")).toBeNull();
  });

  it("filters by approval source and searches by approver name", async () => {
    const user = userEvent.setup();
    render(<LeaveView />);
    await screen.findByText("Casey Approver");
    const search = screen.getByRole("searchbox", { name: "Search recent requests" });
    await user.type(search, "casey");
    expect(screen.getByText("Nadia Silva")).toBeInTheDocument();
    expect(screen.queryByText("Tharindu Perera")).toBeNull();
    await user.clear(search);
    await user.click(screen.getByRole("combobox", { name: "Filter by approval source" }));
    await user.click(await screen.findByRole("option", { name: "Approval source unverified" }));
    await waitFor(() => expect(screen.queryByText("Nadia Silva")).toBeNull());
    expect(screen.getByText("Tharindu Perera")).toBeInTheDocument();
  });

  it("opens a details drawer with chronological history marking unavailable information", async () => {
    const user = userEvent.setup();
    render(<LeaveView />);
    await user.click(await screen.findByRole("button", { name: "View approval history for Nadia Silva" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByTestId("provenance-details")).toHaveTextContent("Approved by");
    expect(within(dialog).getByText("Enjoy")).toBeInTheDocument();
    const history = await within(dialog).findByTestId("approval-history");
    const items = within(history).getAllByRole("listitem").map((li) => li.textContent);
    expect(items[0]).toContain("Submitted in BambooHR");
    expect(items[2]).toContain("(information unavailable)");
    expect(api.getRequestApprovalHistory).toHaveBeenCalledWith(expect.anything(), "lr1");
  });
});

describe("Leave Approvals: write-back disabled and synthetic data", () => {
  it("shows the write-back disabled banner and disabled Approve/Reject", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(list([row({ can_act: false })], { writeback_enabled: false }));
    vi.mocked(api.getLeaveApproval).mockResolvedValue(row({ can_act: false, history: [] }));
    render(<LeaveApprovalsPanel />);
    expect(await screen.findByTestId("writeback-disabled-banner")).toHaveTextContent(
      "BambooHR write-back is disabled in this environment. Decisions cannot be submitted.",
    );
    await user.click(screen.getByRole("button", { name: "View leave request for Nadia Silva" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(within(dialog).getByRole("button", { name: "Reject" })).toBeDisabled();
    expect(api.decideLeaveRequest).not.toHaveBeenCalled();
  });

  it("labels synthetic requests and their provenance", async () => {
    const user = userEvent.setup();
    const synthetic = row({
      bamboo_request_id: "SYN-R002",
      employee_name: "[Synthetic] Avery Example",
      status: "approved",
      display_status: "approved",
      can_act: false,
      synthetic: true,
      provenance: { ...portal, approver_email: "synthetic.approver@example.invalid", approver_role: "client_manager",
        synthetic: true, synthetic_label: "Synthetic test - BambooHR not changed" },
    });
    vi.mocked(api.listLeaveApprovals).mockResolvedValue(list([synthetic], { writeback_enabled: false, synthetic_enabled: true }));
    vi.mocked(api.getLeaveApproval).mockResolvedValue({ ...synthetic, history: [] });
    render(<LeaveApprovalsPanel />);
    expect((await screen.findAllByTestId("synthetic-label")).length).toBeGreaterThan(0);
    expect(screen.getByTestId("writeback-disabled-banner")).toHaveTextContent("Synthetic test requests can still be decided");
    await user.click(screen.getByRole("button", { name: "View leave request for [Synthetic] Avery Example" }));
    const dialog = screen.getByRole("dialog");
    const details = await within(dialog).findByTestId("provenance-details");
    expect(details).toHaveTextContent("Client Manager");
    expect(details).toHaveTextContent("synthetic.approver@example.invalid");
    expect(details).toHaveTextContent("Synthetic test - BambooHR not changed");
  });
});
