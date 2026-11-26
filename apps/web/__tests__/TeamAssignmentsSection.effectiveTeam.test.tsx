import type { ComponentProps } from "react";

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TeamAssignmentsSection } from "@/components/admin/TeamAssignmentsSection";
import {
  api,
  type AdminEmployee,
  type AdminUser,
  type EffectiveTeamMember,
  type ManagerEmployeeAssignmentRow,
  type Relationship,
} from "@/lib/api";

/**
 * BambooHR Team Defaults with Portal Add/Hide Overrides (v2.7.0) - the
 * Effective Team panel's action matrix must match the server-enforced
 * rule exactly: BambooHR-only and dual-source rows get Hide, hidden rows
 * get Restore, and a portal-only row gets Remove (never Hide) - mirrors
 * apps/api/app/repositories/team_member_exclusions.py::hide_team_member's
 * PortalOnlyMemberError rejection.
 */
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      listManagerEmployeeAssignmentsPaged: vi.fn(),
      addTeamMember: vi.fn(),
      revokeTeamMember: vi.fn(),
      getEffectiveTeam: vi.fn(),
      hideTeamMember: vi.fn(),
      restoreTeamMember: vi.fn(),
    },
  };
});

// v2.9.0: Effective Team rows now render EmployeeAvatar (reusing the
// Assigned Team / Microsoft Graph photo mechanism), which reads
// useAuthContext() for the fetch headers - stub it the same way
// AdminView.test.tsx does, since this file renders TeamAssignmentsSection
// outside of a real AuthContextProvider.
vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({
    headers: { Authorization: "Bearer test" },
    loading: false,
    mode: "msal",
    error: null,
    devAuthAvailable: false,
    devEmail: null,
    selectDevIdentity: vi.fn(),
    entraConfigured: true,
    viewAsKey: null,
    setViewAsKey: vi.fn(),
  }),
}));

const HEADERS = { Authorization: "Bearer x" };

const RELATIONSHIP: Relationship = {
  id: "ucas-1",
  user_id: "mgr-1",
  user_email: "manager@example.com",
  client_id: "client-1",
  client_name: "Beta Logistics",
  assignment_type: "CLIENT_MANAGER",
  manager_scope: "TEAM_SCOPED",
  status: "ACTIVE",
  revoked_at: null,
  source: "PORTAL",
};

const USERS: AdminUser[] = [
  {
    id: "mgr-1", email: "manager@example.com", display_name: "Mary Manager", is_portal_admin: false,
    is_active: true, is_protected: false, roles: [], direct_permission_keys: [], access_basis: [],
  },
];

const EMPLOYEES: AdminEmployee[] = [];

function member(over: Partial<EffectiveTeamMember>): EffectiveTeamMember {
  return {
    employee_id: "emp-1",
    employee_display_name: "Employee One",
    in_bamboo: false,
    portal_added: false,
    portal_added_assignment_id: null,
    hidden: false,
    exclusion_id: null,
    effective_visible: true,
    source_label: "BambooHR default",
    has_photo: false,
    ...over,
  };
}

function pagedRows(): { items: ManagerEmployeeAssignmentRow[]; totalCount: number; totalPages: number; page: number; nextCursor: null } {
  return { items: [], totalCount: 0, totalPages: 1, page: 1, nextCursor: null };
}

function renderSection(over: Partial<ComponentProps<typeof TeamAssignmentsSection>> = {}) {
  const props: ComponentProps<typeof TeamAssignmentsSection> = {
    hidden: false,
    headers: HEADERS,
    users: USERS,
    employees: EMPLOYEES,
    relationships: [RELATIONSHIP],
    runAction: vi.fn(async (action) => {
      await action();
    }),
    teamKeys: ["team"],
    // Full-capability defaults - this file tests the action matrix itself
    // (which button appears for which row), not permission gating, which
    // is covered separately in TeamAssignmentsSection.permissions.test.tsx.
    canManageAssignments: true,
    canManageExclusions: true,
    ...over,
  };
  return render(<TeamAssignmentsSection {...props} />);
}

async function selectRelationship(user: ReturnType<typeof userEvent.setup>) {
  const combo = screen.getByRole("combobox", { name: /team-scoped manager relationship/i });
  await user.click(combo);
  const option = await screen.findByText(/Beta Logistics/i);
  await user.click(option);
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.listManagerEmployeeAssignmentsPaged).mockResolvedValue(pagedRows());
});

describe("TeamAssignmentsSection - Effective team action matrix", () => {
  it("BambooHR-only row shows Hide, not Remove", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Bamboo Only", in_bamboo: true, portal_added: false, source_label: "BambooHR default" }),
    ]);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Bamboo Only")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /hide bamboo only/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /remove bamboo only/i })).not.toBeInTheDocument();
  });

  it("dual-source (BambooHR + Portal added) row shows Hide, not Remove", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({
        employee_id: "e-dual",
        employee_display_name: "Dual Source",
        in_bamboo: true,
        portal_added: true,
        portal_added_assignment_id: "mea-dual",
        source_label: "BambooHR + Portal added",
      }),
    ]);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Dual Source")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /hide dual source/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /remove dual source/i })).not.toBeInTheDocument();
  });

  it("portal-only row shows Remove, never Hide", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({
        employee_id: "e-portal",
        employee_display_name: "Portal Only",
        in_bamboo: false,
        portal_added: true,
        portal_added_assignment_id: "mea-portal",
        source_label: "Portal added",
      }),
    ]);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Portal Only")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /remove portal only/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /hide portal only/i })).not.toBeInTheDocument();
  });

  it("hidden row shows Restore, not Hide or Remove", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({
        employee_id: "e-hidden",
        employee_display_name: "Hidden Person",
        in_bamboo: true,
        hidden: true,
        exclusion_id: "exc-1",
        effective_visible: false,
        source_label: "Hidden by portal",
      }),
    ]);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Hidden Person")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /restore hidden person/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^hide hidden person$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /remove hidden person/i })).not.toBeInTheDocument();
  });

  it("clicking Hide on a BambooHR-only row confirms, then calls hideTeamMember", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Bamboo Only", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    vi.mocked(api.hideTeamMember).mockResolvedValue({
      id: "exc-new", user_client_assignment_id: "ucas-1", employee_id: "e-bamboo",
      employee_display_name: "Bamboo Only", status: "ACTIVE", reason: null, created_at: "2026-01-01", restored_at: null,
    });
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Bamboo Only")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /hide bamboo only/i }));

    expect(confirmSpy).toHaveBeenCalled();
    // Confirmation copy differentiates "hide" from "remove" and reiterates BambooHR is untouched.
    expect(confirmSpy.mock.calls[0][0]).toMatch(/bamboohr/i);
    expect(confirmSpy.mock.calls[0][0]).toMatch(/never changes bamboohr/i);
    await waitFor(() => expect(api.hideTeamMember).toHaveBeenCalledWith(HEADERS, "ucas-1", "e-bamboo"));
    confirmSpy.mockRestore();
  });

  it("clicking Remove on a portal-only row confirms with removal copy, then calls revokeTeamMember (existing workflow)", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({
        employee_id: "e-portal",
        employee_display_name: "Portal Only",
        portal_added: true,
        portal_added_assignment_id: "mea-portal",
        source_label: "Portal added",
      }),
    ]);
    vi.mocked(api.revokeTeamMember).mockResolvedValue({ id: "mea-portal" });
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Portal Only")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /remove portal only/i }));

    expect(confirmSpy.mock.calls[0][0]).toMatch(/portal-added/i);
    expect(confirmSpy.mock.calls[0][0]).not.toMatch(/hide/i);
    await waitFor(() => expect(api.revokeTeamMember).toHaveBeenCalledWith(HEADERS, "mea-portal"));
    expect(api.hideTeamMember).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  it("clicking Restore on a hidden row calls restoreTeamMember without a confirmation prompt", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-hidden", employee_display_name: "Hidden Person", in_bamboo: true, hidden: true, exclusion_id: "exc-1", source_label: "Hidden by portal" }),
    ]);
    vi.mocked(api.restoreTeamMember).mockResolvedValue({
      id: "exc-1", user_client_assignment_id: "ucas-1", employee_id: "e-hidden",
      employee_display_name: "Hidden Person", status: "RESTORED", reason: null, created_at: "2026-01-01", restored_at: "2026-01-02",
    });
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Hidden Person")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /restore hidden person/i }));

    expect(confirmSpy).not.toHaveBeenCalled();
    await waitFor(() => expect(api.restoreTeamMember).toHaveBeenCalledWith(HEADERS, "ucas-1", "e-hidden"));
    confirmSpy.mockRestore();
  });

  it("shows a loading indicator while the effective team is being fetched", async () => {
    let resolve!: (rows: EffectiveTeamMember[]) => void;
    vi.mocked(api.getEffectiveTeam).mockImplementation(
      () => new Promise((res) => { resolve = res; }),
    );
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    expect(await screen.findByText(/loading effective team/i)).toBeInTheDocument();
    resolve([]);
    await waitFor(() => expect(screen.queryByText(/loading effective team/i)).not.toBeInTheDocument());
  });

  it("shows an error state with a Retry control on fetch failure, and Retry re-fetches", async () => {
    vi.mocked(api.getEffectiveTeam).mockRejectedValueOnce(new Error("network down"));
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    expect(await screen.findByText(/could not load the effective team/i)).toBeInTheDocument();
    const retry = screen.getByRole("button", { name: /retry/i });

    vi.mocked(api.getEffectiveTeam).mockResolvedValueOnce([
      member({ employee_id: "e-bamboo", employee_display_name: "Bamboo Only", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    await user.click(retry);

    await waitFor(() => expect(screen.getByText("Bamboo Only")).toBeInTheDocument());
  });

  it("shows an empty state when there are no bamboo or portal-added members", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([]);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    expect(await screen.findByText(/no bamboohr-derived or portal-added members/i)).toBeInTheDocument();
  });

  it("keeps the explanatory copy that portal changes never update BambooHR", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([]);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    expect(await screen.findByText(/do\s*not update bamboohr/i)).toBeInTheDocument();
  });

  it("declining the Hide confirmation dialog does not call hideTeamMember", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Bamboo Only", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
    const user = userEvent.setup();
    renderSection();
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Bamboo Only")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /hide bamboo only/i }));

    expect(api.hideTeamMember).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });
});
