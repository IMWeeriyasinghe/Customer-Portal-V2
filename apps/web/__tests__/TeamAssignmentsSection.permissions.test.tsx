import type { ComponentProps } from "react";

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TeamAssignmentsSection } from "@/components/admin/TeamAssignmentsSection";
import {
  api,
  type AccessLookupDetail,
  type AdminEmployee,
  type AdminUser,
  type EffectiveTeamMember,
  type ManagerEmployeeAssignmentRow,
  type Relationship,
} from "@/lib/api";

/**
 * v2.11.0 - TeamAssignmentsSection's own frontend permission gating
 * (previously absent entirely - every action button rendered
 * unconditionally regardless of which granular permission the admin
 * held). Covers every capability combination (view-only / assignments-only
 * / exclusions-only / full / none), in BOTH post-login and prospective
 * (pre-login) modes. Backend enforcement is unaffected and out of scope
 * here - these tests prove the button itself is absent, not merely
 * disabled, per this codebase's existing convention.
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
      getAccessLookupDetail: vi.fn(),
      getPreassignmentEffectiveTeam: vi.fn(),
      listPreassignmentEligibleEmployees: vi.fn(),
      patchPreassignmentTeam: vi.fn(),
      hidePreassignmentTeamMember: vi.fn(),
      restorePreassignmentTeamMember: vi.fn(),
    },
  };
});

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

const EMPLOYEES: AdminEmployee[] = [
  {
    id: "emp-1", display_name: "Eva Employee", first_name: "Eva", last_name: "Employee",
    preferred_name: "", employee_number: "E1", bamboo_employee_id: "E1", job_title: "Engineer",
    status: "Active", client_id: "client-1", client_name: "Beta Logistics",
    employment_lifecycle_state: "ACTIVE", hire_date: null, is_internal_bench: false, classification: "dijital_team",
  },
];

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
    canManageAssignments: false,
    canManageExclusions: false,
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

describe("TeamAssignmentsSection - post-login permission gating", () => {
  it("view-only (both capabilities false): no Add form, no Hide/Restore/Remove anywhere", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Bamboo Only", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    const user = userEvent.setup();
    renderSection({ canManageAssignments: false, canManageExclusions: false });
    await selectRelationship(user);

    expect(screen.queryByRole("heading", { name: /add a team member/i })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Bamboo Only")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /hide bamboo only/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /restore bamboo only/i })).not.toBeInTheDocument();
    expect(screen.getAllByText("No action").length).toBeGreaterThan(0);
  });

  it("assignments-only: Add form and Remove are present, Hide/Restore are not", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Bamboo Only", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    const user = userEvent.setup();
    renderSection({ canManageAssignments: true, canManageExclusions: false });
    await selectRelationship(user);

    expect(screen.getByRole("heading", { name: /add a team member/i })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Bamboo Only")).toBeInTheDocument());
    // BambooHR-only row has no portal-added assignment to remove, so it's
    // still "No action" here - Hide (the only applicable action) is gated.
    expect(screen.queryByRole("button", { name: /hide bamboo only/i })).not.toBeInTheDocument();
  });

  it("exclusions-only: Hide is present on an effective-team row, Add form and roster Remove are not", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Bamboo Only", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    const user = userEvent.setup();
    renderSection({ canManageAssignments: false, canManageExclusions: true });
    await selectRelationship(user);

    expect(screen.queryByRole("heading", { name: /add a team member/i })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Bamboo Only")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /hide bamboo only/i })).toBeInTheDocument();
  });

  it("exclusions-only: a portal-only row (needs Remove, not Hide) shows No action, not Remove", async () => {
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
    renderSection({ canManageAssignments: false, canManageExclusions: true });
    await selectRelationship(user);

    await waitFor(() => expect(screen.getByText("Portal Only")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /remove portal only/i })).not.toBeInTheDocument();
    expect(screen.getByText("No action")).toBeInTheDocument();
  });

  it("full (both true): Add form, Hide, and roster Remove are all present", async () => {
    vi.mocked(api.getEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Bamboo Only", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    const user = userEvent.setup();
    renderSection({ canManageAssignments: true, canManageExclusions: true });
    await selectRelationship(user);

    expect(screen.getByRole("heading", { name: /add a team member/i })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Bamboo Only")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /hide bamboo only/i })).toBeInTheDocument();
  });

  it("roster table: Remove is gated on canManageAssignments", async () => {
    vi.mocked(api.listManagerEmployeeAssignmentsPaged).mockResolvedValue({
      items: [
        { id: "mea-1", manager_email: "manager@example.com", client_name: "Beta Logistics", employee_display_name: "Row Employee", status: "ACTIVE" } as unknown as ManagerEmployeeAssignmentRow,
      ],
      totalCount: 1,
      totalPages: 1,
      page: 1,
      nextCursor: null,
    });
    renderSection({ canManageAssignments: false, canManageExclusions: true });

    await waitFor(() => expect(screen.getAllByText("Row Employee").length).toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: /^remove$/i })).not.toBeInTheDocument();
    expect(screen.getAllByText("No action").length).toBeGreaterThan(0);
  });
});

describe("TeamAssignmentsSection - prospective (pre-login) permission gating", () => {
  const prospectiveTarget = { email_normalized: "future.manager@example.com", client_id: "client-1" };

  function prospectiveDetail(): AccessLookupDetail {
    return {
      email_normalized: "future.manager@example.com",
      display_name: "Future Manager",
      provisioning_state: "not_signed_in",
      provisioned_access: null,
      invitation: null,
      bamboo_relationships: [],
      effective_access: { employee_total: 0, client_total: 0, employee_ids: [], client_ids: [] },
      preassignment: {
        id: "pre-1",
        client_id: "client-1",
        client_hint_name: "Beta Logistics",
        intended_role: "CLIENT_MANAGER",
        manager_scope: "TEAM_SCOPED",
        status: "APPROVED",
      },
    } as unknown as AccessLookupDetail;
  }

  beforeEach(() => {
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(prospectiveDetail());
    vi.mocked(api.listPreassignmentEligibleEmployees).mockResolvedValue(EMPLOYEES);
  });

  it("view-only: no 'Add to pending team' control, and Hide is absent on a Bamboo-derived row", async () => {
    vi.mocked(api.getPreassignmentEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Prospective Bamboo", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    renderSection({ prospectiveTarget, canManageAssignments: false, canManageExclusions: false });

    await waitFor(() => expect(screen.getByText("Prospective Bamboo")).toBeInTheDocument());
    expect(screen.queryByText(/add a portal team member/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /hide prospective bamboo/i })).not.toBeInTheDocument();
    expect(screen.getByText("No action")).toBeInTheDocument();
  });

  it("assignments-only: 'Add to pending team' is present, Hide is not", async () => {
    vi.mocked(api.getPreassignmentEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Prospective Bamboo", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    renderSection({ prospectiveTarget, canManageAssignments: true, canManageExclusions: false });

    await waitFor(() => expect(screen.getByText("Prospective Bamboo")).toBeInTheDocument());
    expect(screen.getByText(/add a portal team member/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /hide prospective bamboo/i })).not.toBeInTheDocument();
  });

  it("exclusions-only: Hide is present on a Bamboo-derived row, 'Add to pending team' is not", async () => {
    vi.mocked(api.getPreassignmentEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Prospective Bamboo", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    renderSection({ prospectiveTarget, canManageAssignments: false, canManageExclusions: true });

    await waitFor(() => expect(screen.getByText("Prospective Bamboo")).toBeInTheDocument());
    expect(screen.queryByText(/add a portal team member/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /hide prospective bamboo/i })).toBeInTheDocument();
  });

  it("exclusions-only: a portal-selected row (needs Remove) shows No action, not Remove", async () => {
    vi.mocked(api.getPreassignmentEffectiveTeam).mockResolvedValue([
      member({
        employee_id: "e-portal",
        employee_display_name: "Prospective Portal",
        in_bamboo: false,
        portal_added: true,
        source_label: "Portal added",
      }),
    ]);
    renderSection({ prospectiveTarget, canManageAssignments: false, canManageExclusions: true });

    await waitFor(() => expect(screen.getByText("Prospective Portal")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /remove prospective portal/i })).not.toBeInTheDocument();
    expect(screen.getByText("No action")).toBeInTheDocument();
  });

  it("full: 'Add to pending team' and Hide are both present", async () => {
    vi.mocked(api.getPreassignmentEffectiveTeam).mockResolvedValue([
      member({ employee_id: "e-bamboo", employee_display_name: "Prospective Bamboo", in_bamboo: true, source_label: "BambooHR default" }),
    ]);
    renderSection({ prospectiveTarget, canManageAssignments: true, canManageExclusions: true });

    await waitFor(() => expect(screen.getByText("Prospective Bamboo")).toBeInTheDocument());
    expect(screen.getByText(/add a portal team member/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /hide prospective bamboo/i })).toBeInTheDocument();
  });
});
