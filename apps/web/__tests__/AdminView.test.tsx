import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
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

const mockUsers = [
  { id: "u1", email: "admin@example.com", display_name: "Admin", is_portal_admin: true, is_active: true },
  { id: "u2", email: "cs@example.com", display_name: "CS Person", is_portal_admin: false, is_active: true },
];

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
    listAdminUsers: vi.fn(),
    getAdminUserDetail: vi.fn(),
    patchUserActive: vi.fn(),
    listAdminClients: vi.fn(),
    listAdminEmployees: vi.fn(),
    listRelationships: vi.fn(),
    listPreassignments: vi.fn(),
    listAnnouncementsAdmin: vi.fn(),
    listAuditEvents: vi.fn(),
    listSyncRuns: vi.fn(),
    triggerSync: vi.fn(),
  },
}));

import { api } from "@/lib/api";
import { AdminView } from "@/components/AdminView";

describe("AdminView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u1", email: "admin@example.com", display_name: "Admin", is_portal_admin: true,
      client_relationships: [], visible_client_count: 0, visible_employee_count: 0,
    });
    vi.mocked(api.listAdminUsers).mockResolvedValue(mockUsers);
    vi.mocked(api.listAdminClients).mockResolvedValue([]);
    vi.mocked(api.listAdminEmployees).mockResolvedValue([]);
    vi.mocked(api.listRelationships).mockResolvedValue([]);
    vi.mocked(api.listPreassignments).mockResolvedValue([]);
    vi.mocked(api.listAnnouncementsAdmin).mockResolvedValue([]);
    vi.mocked(api.listAuditEvents).mockResolvedValue([]);
    vi.mocked(api.listSyncRuns).mockResolvedValue([]);
    vi.stubGlobal("confirm", vi.fn(() => true));
  });

  it("search filters the user list by email or name", async () => {
    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument();

    const searchInput = screen.getByLabelText("Search users") as HTMLInputElement;
    fireEvent.change(searchInput, { target: { value: "cs@" } });

    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "admin@example.com" })).not.toBeInTheDocument()
    );
    expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument();
  });

  it("clicking a user email expands the detail row", async () => {
    vi.mocked(api.getAdminUserDetail).mockResolvedValue({
      id: "u2", email: "cs@example.com", display_name: "CS Person", is_portal_admin: false, is_active: true,
      entra_object_id: "cs-oid",
      relationships: [{ id: "r1", client_id: "c1", client_name: "Acme Corp", assignment_type: "DIJI_CS", manager_scope: null, status: "ACTIVE", revoked_at: null }],
      bp_assignments: [],
    });

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "cs@example.com" }));

    await waitFor(() => expect(screen.getByText(/cs-oid/)).toBeInTheDocument());
    expect(screen.getByText(/Acme Corp/)).toBeInTheDocument();
  });

  it("deactivating a user asks for confirmation before calling the API", async () => {
    vi.mocked(api.patchUserActive).mockResolvedValue({ id: "u2", email: "cs@example.com", display_name: "CS Person", is_portal_admin: false, is_active: false });

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument());

    const row = screen.getByRole("button", { name: "cs@example.com" }).closest("tr")!;
    const user = userEvent.setup();
    await user.click(within(row).getByText("Deactivate"));

    expect(window.confirm).toHaveBeenCalled();
    await waitFor(() => expect(api.patchUserActive).toHaveBeenCalledWith(expect.anything(), "u2", false));
  });

  it("declining the confirmation prompt never calls the API", async () => {
    vi.stubGlobal("confirm", vi.fn(() => false));

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument());

    const row = screen.getByRole("button", { name: "cs@example.com" }).closest("tr")!;
    const user = userEvent.setup();
    await user.click(within(row).getByText("Deactivate"));

    expect(window.confirm).toHaveBeenCalled();
    expect(api.patchUserActive).not.toHaveBeenCalled();
  });

  it("triggering a sync shows the resulting step counts", async () => {
    vi.mocked(api.triggerSync).mockResolvedValue({
      id: "sr1", correlation_id: "corr-1", status: "SUCCESS", mode: "DRY_RUN",
      started_at: new Date().toISOString(), completed_at: new Date().toISOString(),
      step_results: { employees: { created: 3, updated: 0 } }, sanitized_error: "",
    });

    render(<AdminView />);
    await waitFor(() => expect(screen.getByText("Run sync now")).toBeInTheDocument());

    const user = userEvent.setup();
    await user.click(screen.getByText("Run sync now"));

    expect(window.confirm).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByText(/DRY_RUN sync succeeded/)).toBeInTheDocument());
    expect(screen.getByText((text) => text.includes("created") && text.includes("3"))).toBeInTheDocument();
  });
});
