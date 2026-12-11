import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

// A stable object identity (not a fresh literal per call) so the
// AdminView mount-fetch effect (keyed on [headers, authLoading]) doesn't
// re-fire on every unrelated re-render - avoids a transient "Loading
// admin console..." flash mid-interaction in these tests.
const fakeAuthHeaders = { Authorization: "Bearer fake-token" };

const mockSetViewAsKey = vi.fn();
const mockRouterPush = vi.fn();

vi.mock("next/navigation", () => {
  // Like Next's real hook, return the SAME object until the URL changes. A
  // fresh URLSearchParams on every call made AdminView's URL->tab effect
  // re-run after every render, and it fought the tab->URL effect in an
  // endless synchronous loop that starved timers.
  let cachedSearch: string | null = null;
  let cachedParams = new URLSearchParams();
  return {
    useRouter: () => ({ push: mockRouterPush, replace: vi.fn(), refresh: vi.fn() }),
    usePathname: () => "/admin",
    useSearchParams: () => {
      const search = typeof window === "undefined" ? "" : window.location.search;
      if (search !== cachedSearch) {
        cachedSearch = search;
        cachedParams = new URLSearchParams(search);
      }
      return cachedParams;
    },
  };
});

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
    viewAsKey: null,
    setViewAsKey: mockSetViewAsKey,
  }),
}));

// AdminView now reads `me` from MeContext (via useMe()) instead of
// calling api.getMe() itself first - the whole point of removing its
// previously-sequential getMe()-then-Promise.all fetch. Mocked via a
// hoisted mutable ref so individual tests can control me/loading/error
// the same way they used to control api.getMe's mock resolution,
// including simulating the non-admin "Access denied" and 401 paths that
// used to come from AdminView's own getMe().catch() block.
const { mockMeState } = vi.hoisted(() => ({
  mockMeState: {
    current: {
      me: null as unknown,
      loading: false,
      error: null as unknown,
    },
  },
}));

vi.mock("@/lib/MeContext", () => ({
  useMe: () => mockMeState.current,
}));

const mockUsers = [
  {
    id: "u1", email: "admin@example.com", display_name: "Admin",
    is_portal_admin: true, is_active: true, is_protected: false,
    roles: ["portal_administrator"],
  },
  {
    id: "u2", email: "cs@example.com", display_name: "CS Person",
    is_portal_admin: false, is_active: true, is_protected: false,
    roles: [],
  },
];

// The PUT /admin/users/{id}/roles and the reconcile detail read now return a
// full AdminUser / AdminUserDetail (shared serializer). Small builders so the
// role-editor tests can mock the authoritative shape.
function adminUser(over: Partial<import("@/lib/api").AdminUser> = {}): import("@/lib/api").AdminUser {
  const roles = over.roles ?? [];
  return {
    id: "u0", email: "u0@example.com", display_name: "U0",
    is_active: true, is_protected: false,
    direct_permission_keys: [], access_basis: ["baseline"],
    ...over,
    roles,
    is_portal_admin: over.is_portal_admin ?? roles.includes("portal_administrator"),
  };
}
function adminUserDetail(
  over: Partial<import("@/lib/api").AdminUserDetail> = {},
): import("@/lib/api").AdminUserDetail {
  return {
    ...adminUser(over),
    entra_object_id: "", relationships: [], derived_grants: [], suppressions: [],
    ...over,
    roles: over.roles ?? [],
    is_portal_admin: over.is_portal_admin ?? (over.roles ?? []).includes("portal_administrator"),
  };
}

vi.mock("@/lib/api", async (importOriginal) => {
  // Keep the real PERMISSIONS constant + hasPermission/hasAnyPermission/
  // hasAnyManagementPermission helpers (pure, no need to mock) - only the
  // network-calling `api` object is stubbed.
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
  ApiError: class ApiError extends Error {
    status: number;
    errorCode: string;
    constructor(status: number, message: string, errorCode: string = "unknown") {
      super(message);
      this.status = status;
      this.errorCode = errorCode;
    }
  },
  api: {
    getVersion: vi.fn(),
    listAdminUsers: vi.fn(),
    getAdminUserDetail: vi.fn(),
    patchUserActive: vi.fn(),
    setUserPortalAdmin: vi.fn(),
    grantUserRole: vi.fn(),
    revokeUserRole: vi.fn(),
    setUserRoles: vi.fn(),
    listAdminClients: vi.fn(),
    listClientLookup: vi.fn(),
    listUserLookup: vi.fn(),
    getAccessLookupInitialOptions: vi.fn(),
    listAdminEmployees: vi.fn(),
    listRelationships: vi.fn(),
    listPreassignments: vi.fn(),
    listAnnouncementsAdmin: vi.fn(),
    createAnnouncement: vi.fn(),
    updateAnnouncement: vi.fn(),
    deleteAnnouncement: vi.fn(),
    uploadAnnouncementMedia: vi.fn(),
    uploadAnnouncementAttachment: vi.fn(),
    deleteStagedAnnouncementMedia: vi.fn(),
    listAuditEvents: vi.fn(),
    listAuditTimeline: vi.fn(),
    listSyncRuns: vi.fn(),
    listSyncRunsPaged: vi.fn(),
    listAuditEventsPaged: vi.fn(),
    listAdminUsersPaged: vi.fn(),
    listRelationshipsPaged: vi.fn(),
    listPreassignmentsPaged: vi.fn(),
    listAnnouncementsAdminPaged: vi.fn(),
    listManagerEmployeeAssignmentsPaged: vi.fn(),
    triggerSync: vi.fn(),
    listDataExplorerTables: vi.fn(),
    getDataExplorerRows: vi.fn(),
    listDerivedAccessGrants: vi.fn(),
    getDerivedAccessStatus: vi.fn(),
    previewDerivedAccess: vi.fn(),
    reconcileDerivedAccess: vi.fn(),
    activateDerivedAccess: vi.fn(),
    pauseDerivedAccess: vi.fn(),
    setDerivedAccessAutoMaintenance: vi.fn(),
    emergencyRollbackDerivedAccess: vi.fn(),
    listViewAsCandidates: vi.fn(),
    startViewAs: vi.fn(),
    endViewAs: vi.fn(),
    getActiveViewAs: vi.fn(),
    getOverviewSummary: vi.fn(),
    getPermissionCatalogue: vi.fn(),
    getEffectiveAccess: vi.fn(),
    grantUserPermission: vi.fn(),
    revokeUserPermission: vi.fn(),
    getMailHealth: vi.fn(),
    getInvitationDeliveryControls: vi.fn(),
    getEntraDirectoryStatus: vi.fn(),
    listInvitationCandidates: vi.fn(),
    listInvitationsPaged: vi.fn(),
  },
  };
});

import { api, ApiError, MANAGEMENT_PERMISSIONS } from "@/lib/api";
import { AdminView } from "@/components/AdminView";

// A full Portal Administrator's permission set for the mock `me` (every
// Management permission + the four baseline *.view permissions).
const ALL_PERMISSION_KEYS = [
  ...MANAGEMENT_PERMISSIONS,
  "dashboard.view",
  "staff.view",
  "leave.view",
  "calendar.view",
];

type AuditTimelinePageT = Awaited<ReturnType<typeof api.listAuditTimeline>>;

function mockAuditPage(
  entries: AuditTimelinePageT["entries"],
  over: Partial<AuditTimelinePageT> = {},
): AuditTimelinePageT {
  return {
    entries,
    total: entries.length,
    page: 1,
    page_size: 50,
    category_counts: { users_access: 0, sync_operations: 0, dashboard_content: 0, sessions: 0 },
    ...over,
  };
}

type OverviewSummaryT = Awaited<ReturnType<typeof api.getOverviewSummary>>;

function mockOverviewSummary(over: Partial<OverviewSummaryT> = {}): OverviewSummaryT {
  return {
    status: {
      environment: "test", version: "2.2.0", git_sha: "abc1234def",
      build_id: "1", migration: "g1a2b3c4d5e6",
    },
    alerts: [],
    access: null,
    sync: null,
    derived_access: null,
    audit_recent: null,
    content: null,
    impersonation: null,
    invitations: null,
    direct_grant_user_count: null,
    ...over,
  };
}

type DerivedStatus = Awaited<ReturnType<typeof api.getDerivedAccessStatus>>;

function makeDerivedStatus(over: Partial<DerivedStatus> = {}): DerivedStatus {
  return {
    display_state: "Reconciliation required",
    phase: "NEW",
    auto_maintenance_enabled: false,
    read_enabled: false,
    sync_reconcile_enabled: false,
    login_reconcile_enabled: false,
    config_source: "database",
    emergency_disable_active: false,
    environment: "uat",
    view_as_active: false,
    activation_confirmation_phrase: "",
    last_reconcile_at: null,
    last_reconcile_actor_id: null,
    last_reconcile_summary: {},
    can_preview: true,
    can_reconcile: true,
    can_activate: false,
    can_pause: false,
    can_enable_auto_maintenance: false,
    can_emergency_rollback: false,
    ...over,
  };
}

function makeDerivedActionResult(status: DerivedStatus, over: Record<string, unknown> = {}) {
  return { ok: true, status, reconcile_result: null, message: "done", ...over };
}

async function selectCategory(user: ReturnType<typeof userEvent.setup>, name: string) {
  // headers is a fresh object identity every render (lib/useAuth.ts), so
  // the mount fetch effect can legitimately re-fire on an unrelated
  // re-render (same known quirk documented elsewhere in this codebase,
  // e.g. StaffTable.test.tsx/LeaveView.test.tsx) - wait for the tab to be
  // present again (post any transient loading flash) before clicking.
  await waitFor(() => expect(screen.getByRole("tab", { name })).toBeInTheDocument());
  await user.click(screen.getByRole("tab", { name }));
}

describe("AdminView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // useServerTable reflects page/sort/filter/search into the URL query
    // string; jsdom keeps one window across tests, so reset it or a search
    // term typed in one test leaks into the next table's initial state.
    window.history.replaceState(null, "", "/");
    // Same leakage risk for the ribbon collapse preference (item 3) - a
    // test that collapses the ribbon (or restores a stored "collapsed")
    // would otherwise hide the whole tab grid for every test that runs
    // after it in this file.
    window.localStorage.clear();
    mockMeState.current = {
      me: {
        user_id: "u1", email: "admin@example.com", display_name: "Admin", is_portal_admin: true,
        client_relationships: [], visible_client_count: 0,
      represented_client_count: 0, visible_employee_count: 0, client_scope_kind: "all", is_business_partner: false, viewing_as: null,
        roles: ["portal_administrator"], permissions: ALL_PERMISSION_KEYS,
      },
      loading: false,
      error: null,
    };
    vi.mocked(api.listAdminUsers).mockResolvedValue(mockUsers);
    // The By-User table is server-driven (Phase 4). This faithful mini-server
    // delegates to whatever api.listAdminUsers is configured to resolve
    // (so every existing `.mockResolvedValue([...])` override still flows
    // through), then applies the q / active filters + offset pagination the
    // real endpoint does, so the existing search/pagination tests keep
    // exercising real behaviour.
    vi.mocked(api.listAdminUsersPaged).mockImplementation(async (auth, opts) => {
      let items = await api.listAdminUsers(auth);
      if (opts.q) {
        const needle = opts.q.toLowerCase();
        items = items.filter((u) => `${u.email} ${u.display_name}`.toLowerCase().includes(needle));
      }
      if (opts.active !== undefined) items = items.filter((u) => u.is_active === opts.active);
      if (opts.role) items = items.filter((u) => (u.roles ?? []).includes(opts.role as string));
      const total = items.length;
      const size = opts.pageSize ?? 25;
      const start = ((opts.page ?? 1) - 1) * size;
      return {
        items: items.slice(start, start + size),
        totalCount: total,
        totalPages: Math.max(1, Math.ceil(total / size)),
        page: opts.page ?? 1,
        nextCursor: null,
      };
    });
    vi.mocked(api.setUserRoles).mockResolvedValue(adminUser({ id: "" }));
    // Default reconcile detail read: well-formed, roles [] (tests that change
    // roles override this to the matching set so the reconcile confirms).
    vi.mocked(api.getAdminUserDetail).mockResolvedValue(adminUserDetail());
    // Server-driven tables (Phase 4) - faithful mini-servers delegating to
    // the plain list mocks so existing `.mockResolvedValue([...])` overrides
    // still drive them; each applies its own q + pagination.
    const pagedOf = <T,>(items: T[], opts: { page?: number; pageSize?: number }) => {
      const size = opts.pageSize ?? 25;
      const start = ((opts.page ?? 1) - 1) * size;
      return {
        items: items.slice(start, start + size),
        totalCount: items.length,
        totalPages: Math.max(1, Math.ceil(items.length / size)),
        page: opts.page ?? 1,
        nextCursor: null,
      };
    };
    vi.mocked(api.listRelationshipsPaged).mockImplementation(async (auth, opts) => {
      let items = await api.listRelationships(auth);
      if (opts.q) items = items.filter((r) => `${r.user_email} ${r.client_name}`.toLowerCase().includes(opts.q!.toLowerCase()));
      if (opts.status) items = items.filter((r) => r.status === opts.status);
      if (opts.assignmentType) items = items.filter((r) => r.assignment_type === opts.assignmentType);
      return pagedOf(items, opts);
    });
    vi.mocked(api.listPreassignmentsPaged).mockImplementation(async (auth, opts) => {
      let items = await api.listPreassignments(auth);
      if (opts.q) items = items.filter((p) => p.email.toLowerCase().includes(opts.q!.toLowerCase()));
      if (opts.status) items = items.filter((p) => p.status === opts.status);
      return pagedOf(items, opts);
    });
    vi.mocked(api.listAnnouncementsAdminPaged).mockImplementation(async (auth, opts) => {
      const items = await api.listAnnouncementsAdmin(auth);
      return pagedOf(items, opts);
    });
    vi.mocked(api.listManagerEmployeeAssignmentsPaged).mockResolvedValue(
      pagedOf([], {}),
    );
    vi.mocked(api.listAdminClients).mockResolvedValue([]);
    vi.mocked(api.listClientLookup).mockResolvedValue([]);
    vi.mocked(api.listUserLookup).mockResolvedValue([]);
    vi.mocked(api.getAccessLookupInitialOptions).mockResolvedValue([]);
    vi.mocked(api.listAdminEmployees).mockResolvedValue([]);
    vi.mocked(api.listRelationships).mockResolvedValue([]);
    vi.mocked(api.listPreassignments).mockResolvedValue([]);
    vi.mocked(api.listAnnouncementsAdmin).mockResolvedValue([]);
    vi.mocked(api.listAuditEvents).mockResolvedValue([]);
    vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
    vi.mocked(api.listSyncRuns).mockResolvedValue([]);
    vi.mocked(api.listSyncRunsPaged).mockResolvedValue({
      items: [], totalCount: null, totalPages: null, page: null, nextCursor: null,
    });
    vi.mocked(api.listDerivedAccessGrants).mockResolvedValue([]);
    vi.mocked(api.listInvitationCandidates).mockResolvedValue([]);
    vi.mocked(api.listInvitationsPaged).mockResolvedValue({
      items: [], totalCount: 0, totalPages: 1, page: 1, nextCursor: null,
    });
    vi.mocked(api.getMailHealth).mockResolvedValue({
      transport: "null", sends_email: false, environment: "azure-dev",
      invitation_policy: "internal_allowlist", delivery_enabled: false,
      delivery_label: "Development — Internal test delivery disabled",
    });
    vi.mocked(api.getInvitationDeliveryControls).mockResolvedValue({
      environment: "azure-dev", environment_label: "Development — Internal test delivery disabled",
      policy: "internal_allowlist", is_production: false, is_non_production: true,
      corporate_domain_required: false, internal_domain: "dijitalteam.com",
      delivery_enabled: false, delivery_label: "Development — Internal test delivery disabled",
      entries: [],
    });
    vi.mocked(api.getEntraDirectoryStatus).mockResolvedValue({
      last_success_at: null, last_attempted_at: null, last_error: "",
    });
    vi.mocked(api.listViewAsCandidates).mockResolvedValue([]);
    vi.mocked(api.getActiveViewAs).mockResolvedValue(null);
    vi.mocked(api.getOverviewSummary).mockResolvedValue({
      status: { environment: "test", version: "2.2.0", git_sha: "abc1234", build_id: "b", migration: "f9d0e1f2a3b4" },
      alerts: [],
      access: null, sync: null, derived_access: null, audit_recent: null,
      content: null, impersonation: null, invitations: null, direct_grant_user_count: null,
    });
    vi.mocked(api.listDataExplorerTables).mockResolvedValue({ tables: [] });
    vi.mocked(api.getDataExplorerRows).mockResolvedValue({
      table: "", columns: [], rows: [], total: 0, page: 1, page_size: 25,
    });
    vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(makeDerivedStatus());
    vi.mocked(api.getVersion).mockResolvedValue({
      application: "Customer Portal V2",
      version: "2.1.0",
      git_sha: "abc1234def",
      build_id: "1",
      build_time: "2026-09-03T00:00:00Z",
      environment: "test",
      migration: "c4d6e8a0b2f3",
    });
    vi.stubGlobal("confirm", vi.fn(() => true));
  });

  it("Overview renders permission-scoped counts from /admin/overview-summary, never from downloaded lists", async () => {
    vi.mocked(api.getOverviewSummary).mockResolvedValue(
      mockOverviewSummary({
        access: {
          active_users: 2,
          active_clients: 1,
          active_employees: 1,
          pending_preassignments: 0,
          relationships_by_role: {
            client_user: 0, client_manager_wide: 0, client_manager_team: 0, diji_cs: 3, business_partner: 0,
          },
        },
        direct_grant_user_count: 4,
      }),
    );

    render(<AdminView />);
    await waitFor(() => expect(screen.getByText("Active users")).toBeInTheDocument());
    expect(screen.getByText("Active clients")).toBeInTheDocument();
    expect(screen.getByText("Active employees")).toBeInTheDocument();
    expect(screen.getByText("Diji CS")).toBeInTheDocument();
    // KPIs come straight from the summary payload - the Overview no longer
    // downloads the full users/clients/employees/relationships lists.
    expect(api.listAdminUsers).not.toHaveBeenCalled();
    expect(api.listRelationships).not.toHaveBeenCalled();
  });

  it("Recent activity shows a humanized action, subject and target, never a raw uuid", async () => {
    vi.mocked(api.getOverviewSummary).mockResolvedValue(
      mockOverviewSummary({
        audit_recent: [
          {
            id: "audit:1",
            action: "user.portal_admin_revoked",
            action_label: "Portal Admin Revoked",
            actor_label: "Madushanka Weeriyasinghe",
            target_label: "Aslam Marikkar (aslam.marikkar@dijitalteam.com)",
            subject_label: null,
            created_at: "2026-09-03T02:20:00Z",
            category: "users_access",
          },
        ],
      }),
    );

    render(<AdminView />);
    await waitFor(() => expect(screen.getByText("Recent activity")).toBeInTheDocument());
    expect(screen.getByText("Portal Admin Revoked")).toBeInTheDocument();
    expect(screen.getByText(/Aslam Marikkar \(aslam\.marikkar@dijitalteam\.com\)/)).toBeInTheDocument();
    expect(screen.getByText(/by Madushanka Weeriyasinghe/)).toBeInTheDocument();
    expect(screen.queryByText(/user:b1349cb7/)).not.toBeInTheDocument();
  });

  it("shows a Portal source badge for every relationship in the table", async () => {
    vi.mocked(api.listRelationships).mockResolvedValue([
      {
        id: "r1", user_id: "u2", user_email: "cs@example.com", client_id: "c1", client_name: "Acme Corp",
        assignment_type: "DIJI_CS", manager_scope: null, status: "ACTIVE", revoked_at: null, source: "PORTAL",
      },
    ]);

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Access & Relationships");
    await user.click(screen.getByRole("tab", { name: "Relationships" }));

    await waitFor(() => expect(screen.getByText("Acme Corp")).toBeInTheDocument());
    expect(screen.getByText("Portal")).toBeInTheDocument();
  });

  it("search filters the user list by email or name", async () => {
    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument());
    const user0 = userEvent.setup();
    await selectCategory(user0, "Access & Relationships");

    await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument();

    const searchInput = screen.getByLabelText("Search users") as HTMLInputElement;
    fireEvent.change(searchInput, { target: { value: "cs@" } });

    // The By-User table is server-driven: this search is a 300ms-debounced
    // request round-trip (not a synchronous client filter), so allow more than
    // the 1000ms default when the box is under load (the full suite runs many
    // forked workers in parallel).
    await waitFor(
      () => expect(screen.queryByRole("button", { name: "admin@example.com" })).not.toBeInTheDocument(),
      { timeout: 10000 },
    );
    expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument();
  });

  it("clicking a user email expands the detail row", async () => {
    vi.mocked(api.getAdminUserDetail).mockResolvedValue({
      id: "u2", email: "cs@example.com", display_name: "CS Person", is_portal_admin: false, is_active: true,
      is_protected: false,
      entra_object_id: "cs-oid",
      relationships: [{ id: "r1", client_id: "c1", client_name: "Acme Corp", assignment_type: "DIJI_CS", manager_scope: null, status: "ACTIVE", revoked_at: null, source: "PORTAL" }],
      derived_grants: [],
      suppressions: [],
    });

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Access & Relationships");
    await waitFor(() => expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "cs@example.com" }));

    await waitFor(() => expect(screen.getByText(/cs-oid/)).toBeInTheDocument());
    expect(screen.getByText(/Acme Corp/)).toBeInTheDocument();
  });

  it("deactivating a user asks for confirmation before calling the API", async () => {
    vi.mocked(api.patchUserActive).mockResolvedValue({
      id: "u2", email: "cs@example.com", display_name: "CS Person",
      is_portal_admin: false, is_active: false, is_protected: false,
    });

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Access & Relationships");
    await waitFor(() => expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument());

    const row = screen.getByRole("button", { name: "cs@example.com" }).closest("tr")!;
    await user.click(within(row).getByText("Deactivate"));

    expect(window.confirm).toHaveBeenCalled();
    await waitFor(() => expect(api.patchUserActive).toHaveBeenCalledWith(expect.anything(), "u2", false));
  });

  it("declining the confirmation prompt never calls the API", async () => {
    vi.stubGlobal("confirm", vi.fn(() => false));

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Access & Relationships");
    await waitFor(() => expect(screen.getByRole("button", { name: "cs@example.com" })).toBeInTheDocument());

    const row = screen.getByRole("button", { name: "cs@example.com" }).closest("tr")!;
    await user.click(within(row).getByText("Deactivate"));

    expect(window.confirm).toHaveBeenCalled();
    expect(api.patchUserActive).not.toHaveBeenCalled();
  });

  it("a protected Portal Administrator shows a lock badge and no manage-roles/deactivate controls", async () => {
    vi.mocked(api.listAdminUsers).mockResolvedValue([
      {
        id: "u3", email: "owner@dijitalteam.com", display_name: "System Owner",
        is_portal_admin: true, is_active: true, is_protected: true,
        roles: ["portal_administrator"],
      },
      ...mockUsers,
    ]);

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Access & Relationships");
    await waitFor(() => expect(screen.getByRole("button", { name: "owner@dijitalteam.com" })).toBeInTheDocument());

    const row = screen.getByRole("button", { name: "owner@dijitalteam.com" }).closest("tr")!;
    expect(within(row).getByText("Protected Portal Administrator")).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: "Manage roles" })).not.toBeInTheDocument();
    expect(within(row).queryByText("Deactivate")).not.toBeInTheDocument();
  });

  it("never produces a React controlled/uncontrolled input warning across create, edit-with-missing-fields, and reset", async () => {
    // Simulates a real API response where optional string fields come
    // back undefined despite the TS type promising "always a string" -
    // proves beginEditAnnouncement's defensive `?? ""` actually matters,
    // not just that the type-safe path (which was already fine) works.
    const announcementMissingFields = {
      id: "a1",
      title: "Old announcement",
      subtitle: undefined,
      cta_label: undefined,
      cta_url: undefined,
      image_url: undefined,
      alt_text: undefined,
      attachment_url: undefined,
      attachment_name: undefined,
      attachment_mime: undefined,
      display_area: "News",
      sort_order: 0,
      is_active: true,
      start_date: null,
      end_date: null,
    };
    vi.mocked(api.listAnnouncementsAdmin).mockResolvedValue([announcementMissingFields as never]);

    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Dashboard Content" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Dashboard Content");
    await waitFor(() => expect(screen.getByText("Old announcement")).toBeInTheDocument());

    const form = screen.getByTestId("announcement-form");

    // Fresh create: type into the title field.
    await user.type(within(form).getAllByRole("textbox")[0], "x");

    // Edit an existing announcement whose optional fields are undefined.
    await user.click(within(screen.getByText("Old announcement").closest("tr")!).getByText("Edit"));
    await waitFor(() => expect(screen.getByText("Save changes")).toBeInTheDocument());

    // Reset back to a fresh create form.
    await user.click(screen.getByText("Cancel edit"));

    const warnings = consoleError.mock.calls
      .flat()
      .filter((arg) => typeof arg === "string" && arg.includes("controlled"));
    expect(warnings).toHaveLength(0);

    consoleError.mockRestore();
  });

  it("Overview is the default category, and every original section is present but only the active category's content is visible", async () => {
    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true"));

    // The permission-scoped Overview (portalStatus widget) is visible…
    await waitFor(() => expect(screen.getByText("Environment")).toBeVisible());
    // …and every other section is mounted (present) but hidden.
    const usersSection = document.getElementById("admin-users");
    expect(usersSection).not.toBeNull();
    expect(usersSection).toHaveAttribute("hidden");
  });

  it("switching categories preserves in-progress form state in a hidden category", async () => {
    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Dashboard Content" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Dashboard Content");
    await waitFor(() => expect(screen.getByTestId("announcement-form")).not.toHaveAttribute("hidden"));

    // Title is a contentEditable rich-text editor (role="textbox"), not an <input>.
    const titleInput = within(screen.getByTestId("announcement-form")).getAllByRole("textbox")[0];
    titleInput.innerHTML = "Draft title";
    fireEvent.input(titleInput);
    expect(titleInput).toHaveTextContent("Draft title");

    await selectCategory(user, "Overview");
    expect(screen.getByTestId("announcement-form").closest("section")).toHaveAttribute("hidden");

    await selectCategory(user, "Dashboard Content");
    expect(within(screen.getByTestId("announcement-form")).getAllByRole("textbox")[0]).toHaveTextContent("Draft title");
  });

  it("supports roving-tabindex arrow-key navigation between category tabs", async () => {
    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());

    const overviewTab = screen.getByRole("tab", { name: "Overview" });
    const accessTab = screen.getByRole("tab", { name: "Access & Relationships" });
    expect(overviewTab).toHaveAttribute("tabindex", "0");
    expect(accessTab).toHaveAttribute("tabindex", "-1");

    const user = userEvent.setup();
    await user.click(overviewTab);
    fireEvent.keyDown(overviewTab, { key: "ArrowRight" });
    expect(accessTab).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(accessTab, { key: "End" });
    expect(screen.getByRole("tab", { name: "Audit Log" })).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(screen.getByRole("tab", { name: "Audit Log" }), { key: "Home" });
    expect(overviewTab).toHaveAttribute("aria-selected", "true");
  });

  it("the Impersonation picker shows a Business Partner role badge for a derived-only target, provisioned or not yet signed in (Task 5)", async () => {
    vi.mocked(api.listViewAsCandidates).mockResolvedValue([
      {
        email_normalized: "cs@example.com", display_name: "CS Person", target_user_id: "u2",
        has_logged_in: true, roles: ["BUSINESS_PARTNER"], eligible: true, ineligible_reason: null,
        represented_employee_count: 1, represented_client_count: 0,
      },
      {
        email_normalized: "future.bp@example.com", display_name: null, target_user_id: null,
        has_logged_in: false, roles: ["BUSINESS_PARTNER"], eligible: true, ineligible_reason: null,
        represented_employee_count: 1, represented_client_count: 0,
      },
    ]);

    const user = userEvent.setup();
    render(<AdminView />);
    await selectCategory(user, "Impersonation");

    await user.click(screen.getByRole("combobox", { name: "View-As: target person" }));
    const listbox = await screen.findByRole("listbox", { name: "View-As: target person" });
    // Both candidates carry a Business Partner role badge, never the
    // stale "No active client relationship" label.
    expect(within(listbox).getAllByText(/Business Partner/)).toHaveLength(2);
    expect(within(listbox).queryByText("No active client relationship")).not.toBeInTheDocument();
    // Only the never-logged-in candidate gets the distinct marker.
    expect(within(listbox).getByText(/Not signed in yet/)).toBeInTheDocument();
  });

  it("starting view-as on a never-logged-in candidate calls startViewAs with targetEmail, never targetUserId (Task 5)", async () => {
    vi.mocked(api.listViewAsCandidates).mockResolvedValue([
      {
        email_normalized: "future.bp@example.com", display_name: "Future BP", target_user_id: null,
        has_logged_in: false, roles: ["BUSINESS_PARTNER"], eligible: true, ineligible_reason: null,
        represented_employee_count: 1, represented_client_count: 0,
      },
    ]);
    vi.mocked(api.startViewAs).mockResolvedValue({
      id: "vs1", actor_user_id: "u1", target_user_id: null, target_kind: "PROSPECTIVE",
      target_email: "future.bp@example.com", target_display_name: "Future BP", is_prospective: true,
      reason: "checking access", started_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(), ended_at: null,
      session_key: "raw-key-xyz",
    });

    const user = userEvent.setup();
    render(<AdminView />);
    await selectCategory(user, "Impersonation");

    await user.click(screen.getByRole("combobox", { name: "View-As: target person" }));
    await user.click(await screen.findByRole("option", { name: /Future BP/ }));
    await user.type(screen.getByPlaceholderText(/support ticket/), "checking access");
    expect(screen.getByRole("button", { name: "Start preview" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start preview" }));

    await waitFor(() =>
      expect(api.startViewAs).toHaveBeenCalledWith(
        fakeAuthHeaders,
        { email: "future.bp@example.com" },
        "checking access",
        false
      )
    );
    expect(mockSetViewAsKey).toHaveBeenCalledWith("raw-key-xyz");
    // Task 2: after a successful prospective start, redirect to the
    // Dashboard - and the session key is stored BEFORE navigating.
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith("/"));
    expect(mockSetViewAsKey.mock.invocationCallOrder[0]).toBeLessThan(
      mockRouterPush.mock.invocationCallOrder[0]
    );
  });

  it("starting view-as on an already-provisioned user redirects to the Dashboard (Task 2)", async () => {
    vi.mocked(api.listViewAsCandidates).mockResolvedValue([
      {
        email_normalized: "cs@example.com", display_name: "CS Person", target_user_id: "u2",
        has_logged_in: true, roles: ["CLIENT_MANAGER"], eligible: true, ineligible_reason: null,
        represented_employee_count: 3, represented_client_count: 1,
      },
    ]);
    vi.mocked(api.startViewAs).mockResolvedValue({
      id: "vs2", actor_user_id: "u1", target_user_id: "u2", target_kind: "PROVISIONED",
      target_email: "cs@example.com", target_display_name: "CS Person", is_prospective: false,
      reason: "support #7", started_at: new Date().toISOString(),
      expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(), ended_at: null,
      session_key: "raw-key-prov",
    });

    const user = userEvent.setup();
    render(<AdminView />);
    await selectCategory(user, "Impersonation");

    await user.click(screen.getByRole("combobox", { name: "View-As: target person" }));
    await user.click(await screen.findByRole("option", { name: /CS Person/ }));
    await user.type(screen.getByPlaceholderText(/support ticket/), "support #7");
    await user.click(screen.getByRole("button", { name: "Start view-as" }));

    await waitFor(() =>
      expect(api.startViewAs).toHaveBeenCalledWith(fakeAuthHeaders, { userId: "u2" }, "support #7", false)
    );
    expect(mockSetViewAsKey).toHaveBeenCalledWith("raw-key-prov");
    await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith("/"));
  });

  it("a failed view-as start shows the error and does NOT navigate or store a key (Task 2)", async () => {
    vi.mocked(api.listViewAsCandidates).mockResolvedValue([
      {
        email_normalized: "cs@example.com", display_name: "CS Person", target_user_id: "u2",
        has_logged_in: true, roles: ["CLIENT_MANAGER"], eligible: true, ineligible_reason: null,
        represented_employee_count: 3, represented_client_count: 1,
      },
    ]);
    vi.mocked(api.startViewAs).mockRejectedValue(new ApiError(400, "Target user has no effective portal scope"));

    const user = userEvent.setup();
    render(<AdminView />);
    await selectCategory(user, "Impersonation");

    await user.click(screen.getByRole("combobox", { name: "View-As: target person" }));
    await user.click(await screen.findByRole("option", { name: /CS Person/ }));
    await user.type(screen.getByPlaceholderText(/support ticket/), "support #7");
    await user.click(screen.getByRole("button", { name: "Start view-as" }));

    await waitFor(() =>
      expect(screen.getByText(/Target user has no effective portal scope/)).toBeInTheDocument()
    );
    expect(mockRouterPush).not.toHaveBeenCalled();
    expect(mockSetViewAsKey).not.toHaveBeenCalled();
  });

  describe("Collapsible/pinnable Management ribbon (mgmt-ux-viewas item 3)", () => {
    beforeEach(() => {
      window.localStorage.clear();
    });

    it("renders expanded by default (desktop-width jsdom stub) with a Collapse control", async () => {
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
      expect(screen.getByRole("button", { name: "Collapse the Management ribbon" })).toHaveAttribute(
        "aria-expanded",
        "true"
      );
    });

    it("collapsing shows a compact bar with the current tab and an Expand control, keeping the selection", async () => {
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Data Synchronization");
      await user.click(screen.getByRole("button", { name: "Collapse the Management ribbon" }));

      expect(screen.queryByRole("tablist", { name: "Admin categories" })).not.toBeInTheDocument();
      const expandBtn = screen.getByRole("button", { name: "Expand the Management ribbon" });
      expect(expandBtn).toHaveAttribute("aria-expanded", "false");
      // The compact bar names the still-selected tab.
      expect(screen.getByText("Data Synchronization")).toBeInTheDocument();
    });

    it("re-expanding restores the full tab grid without changing the selected tab", async () => {
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Data Synchronization");
      await user.click(screen.getByRole("button", { name: "Collapse the Management ribbon" }));
      await user.click(screen.getByRole("button", { name: "Expand the Management ribbon" }));

      const tablist = screen.getByRole("tablist", { name: "Admin categories" });
      expect(tablist).toBeInTheDocument();
      expect(screen.getByRole("tab", { name: "Data Synchronization" })).toHaveAttribute("aria-selected", "true");
      expect(document.getElementById("admin-sync")).not.toHaveAttribute("hidden");
    });

    it("persists the collapsed preference across remounts (localStorage)", async () => {
      const user = userEvent.setup();
      const { unmount } = render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
      await user.click(screen.getByRole("button", { name: "Collapse the Management ribbon" }));
      expect(window.localStorage.getItem("dt-admin-ribbon-expanded")).toBe("false");
      unmount();

      render(<AdminView />);
      await waitFor(() =>
        expect(screen.getByRole("button", { name: "Expand the Management ribbon" })).toBeInTheDocument()
      );
      expect(screen.queryByRole("tablist", { name: "Admin categories" })).not.toBeInTheDocument();
    });
  });

  describe("View-As active-session conflict (mgmt-ux-viewas item 1)", () => {
    function activeSessionConflictFixture() {
      vi.mocked(api.listViewAsCandidates).mockResolvedValue([
        {
          email_normalized: "cs@example.com", display_name: "CS Person", target_user_id: "u2",
          has_logged_in: true, roles: ["CLIENT_MANAGER"], eligible: true, ineligible_reason: null,
          represented_employee_count: 3, represented_client_count: 1,
        },
      ]);
      vi.mocked(api.startViewAs).mockRejectedValueOnce(
        new ApiError(409, "You already have an active View-As session.", "view_as_session_active")
      );
      vi.mocked(api.getActiveViewAs).mockResolvedValue({
        id: "vs-existing", actor_user_id: "u1", target_user_id: "u9", target_kind: "PROVISIONED",
        target_email: "already@example.com", target_display_name: "Already Viewing",
        is_prospective: false, reason: "earlier ticket",
        started_at: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
        expires_at: new Date(Date.now() + 25 * 60 * 1000).toISOString(), ended_at: null,
      });
    }

    async function triggerConflict(user: ReturnType<typeof userEvent.setup>) {
      render(<AdminView />);
      await selectCategory(user, "Impersonation");
      await user.click(screen.getByRole("combobox", { name: "View-As: target person" }));
      await user.click(await screen.findByRole("option", { name: /CS Person/ }));
      await user.type(screen.getByPlaceholderText(/support ticket/), "support #7");
      await user.click(screen.getByRole("button", { name: "Start view-as" }));
      await waitFor(() =>
        expect(screen.getByRole("alertdialog")).toBeInTheDocument()
      );
    }

    it("shows the current admin's own active-session detail, never implying another admin is blocking them", async () => {
      activeSessionConflictFixture();
      const user = userEvent.setup();
      await triggerConflict(user);

      const dialog = screen.getByRole("alertdialog");
      expect(within(dialog).getByText("Already Viewing")).toBeInTheDocument();
      expect(within(dialog).getByText("already@example.com")).toBeInTheDocument();
      expect(within(dialog).getByText(/This is your own session/)).toBeInTheDocument();
      expect(within(dialog).queryByText(/another admin/i)).not.toBeInTheDocument();
    });

    it("Continue current session closes the dialog and starts nothing new", async () => {
      activeSessionConflictFixture();
      const user = userEvent.setup();
      await triggerConflict(user);

      await user.click(screen.getByRole("button", { name: "Continue current session" }));
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
      expect(api.endViewAs).not.toHaveBeenCalled();
      // Only the one rejected attempt - no override retry was made.
      expect(api.startViewAs).toHaveBeenCalledTimes(1);
    });

    it("Exit current session ends it and closes the dialog without starting the new one", async () => {
      activeSessionConflictFixture();
      vi.mocked(api.endViewAs).mockResolvedValue(undefined);
      const user = userEvent.setup();
      await triggerConflict(user);

      await user.click(screen.getByRole("button", { name: "Exit current session" }));
      await waitFor(() => expect(api.endViewAs).toHaveBeenCalledWith(fakeAuthHeaders, "vs-existing"));
      await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
      expect(api.startViewAs).toHaveBeenCalledTimes(1); // still just the original rejected attempt
    });

    it("End current session and start new one retries with override_active_session via the same startViewAs call", async () => {
      activeSessionConflictFixture();
      vi.mocked(api.startViewAs).mockResolvedValueOnce({
        id: "vs-new", actor_user_id: "u1", target_user_id: "u2", target_kind: "PROVISIONED",
        target_email: "cs@example.com", target_display_name: "CS Person", is_prospective: false,
        reason: "support #7", started_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(), ended_at: null,
        session_key: "raw-key-override",
      });
      const user = userEvent.setup();
      await triggerConflict(user);

      await user.click(screen.getByRole("button", { name: "End current session and start new one" }));

      await waitFor(() =>
        expect(api.startViewAs).toHaveBeenLastCalledWith(fakeAuthHeaders, { userId: "u2" }, "support #7", true)
      );
      await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
      expect(mockSetViewAsKey).toHaveBeenCalledWith("raw-key-override");
      await waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith("/"));
    });

    it("shows an inline error and keeps the dialog open if the override retry itself fails", async () => {
      activeSessionConflictFixture();
      vi.mocked(api.startViewAs).mockRejectedValueOnce(new ApiError(500, "Server error, please retry."));
      const user = userEvent.setup();
      await triggerConflict(user);

      await user.click(screen.getByRole("button", { name: "End current session and start new one" }));

      await waitFor(() => expect(screen.getByRole("alertdialog")).toBeInTheDocument());
      expect(within(screen.getByRole("alertdialog")).getByText("Server error, please retry.")).toBeInTheDocument();
    });
  });

  it("shows the ineligible reason and disables submit for an ineligible candidate (Task 5)", async () => {
    vi.mocked(api.listViewAsCandidates).mockResolvedValue([
      {
        email_normalized: "future.admin@example.com", display_name: null, target_user_id: null,
        has_logged_in: false, roles: [], eligible: false,
        ineligible_reason: "portal_admin_preview_unsupported",
        represented_employee_count: 0, represented_client_count: 0,
      },
    ]);

    const user = userEvent.setup();
    render(<AdminView />);
    await selectCategory(user, "Impersonation");

    await user.click(screen.getByRole("combobox", { name: "View-As: target person" }));
    await user.click(await screen.findByRole("option", { name: /future\.admin@example\.com/ }));
    await user.type(screen.getByPlaceholderText(/support ticket/), "trying anyway");

    expect(
      screen.getByText(/Not eligible: Portal Admin preview is not supported before first login/)
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Start/ })).toBeDisabled();
  });

  it("triggering a sync shows the resulting step counts", async () => {
    vi.mocked(api.triggerSync).mockResolvedValue({
      id: "sr1", correlation_id: "corr-1", status: "SUCCESS", mode: "DRY_RUN",
      started_at: new Date().toISOString(), completed_at: new Date().toISOString(),
      step_results: { employees: { created: 3, updated: 0 } }, sanitized_error: "",
    });

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Data Synchronization" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Data Synchronization");
    await waitFor(() => expect(screen.getByText("Run sync now")).toBeInTheDocument());

    await user.click(screen.getByText("Run sync now"));

    expect(window.confirm).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByText(/DRY_RUN sync succeeded/)).toBeInTheDocument());
    const countsCell = screen.getByText((text) => text.includes("created") && text.includes("3"));
    expect(countsCell).toBeInTheDocument();
    // A long step-result value must wrap inside its own grid cell, never
    // overflow and overlap the neighbouring column: the value breaks
    // anywhere and its grid item is allowed to shrink below content width.
    expect(countsCell.className).toMatch(/break-all/);
    expect(countsCell.closest("div")?.className).toMatch(/min-w-0/);
  });

  it("Data Explorer lists tables, loads rows, and never offers a mutation control", async () => {
    vi.mocked(api.listDataExplorerTables).mockResolvedValue({
      tables: [
        { key: "employees", label: "Employees" },
        { key: "clients", label: "Clients" },
      ],
    });
    vi.mocked(api.getDataExplorerRows).mockResolvedValue({
      table: "employees",
      columns: [
        { key: "id", label: "Internal ID", diagnostic: true },
        { key: "bamboo_employee_id", label: "BambooHR ID", diagnostic: false },
        { key: "display_name", label: "Display Name", diagnostic: false },
      ],
      rows: [{ id: "e1", bamboo_employee_id: "9001", display_name: "Nadia Silva" }],
      total: 1,
      page: 1,
      page_size: 25,
    });

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Data Explorer" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Data Explorer");

    await waitFor(() => expect(screen.getByText("Nadia Silva")).toBeInTheDocument());
    expect(screen.getByText("BambooHR ID")).toBeInTheDocument();
    expect(screen.getByText("1 row total")).toBeInTheDocument();
    // Read-only: no Add/Create/Edit/Delete/Save control anywhere in this section.
    const section = screen.getByText("Nadia Silva").closest("section")!;
    expect(within(section).queryByRole("button", { name: /add|create|edit|delete|save/i })).not.toBeInTheDocument();
  });

  it("Data Synchronization tab shows scheduled and manual runs with friendly, distinguishing labels", async () => {
    vi.mocked(api.listSyncRunsPaged).mockResolvedValue({
      items: [
        {
          id: "11111111-2222-3333-4444-555555555555", correlation_id: "corr-sched",
          status: "SUCCESS", mode: "LIVE", source: "scheduled",
          started_at: "2026-08-24T06:00:00Z", completed_at: "2026-08-24T06:01:13Z",
          step_results: {}, sanitized_error: "",
        },
        {
          id: "66666666-7777-8888-9999-000000000000", correlation_id: "corr-manual",
          status: "RUNNING", mode: "DRY_RUN", source: "manual",
          started_at: "2026-08-24T07:00:00Z", completed_at: null,
          step_results: {}, sanitized_error: "",
        },
      ],
      totalCount: null, totalPages: null, page: null, nextCursor: null,
    });

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Data Synchronization" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Data Synchronization");

    // Scoped to the sync history TABLE (the panel also has a status <select>
    // whose <option> labels are "Success"/"Failed"/"Running", and the
    // Dashboard Content status filter is mounted hidden too).
    const syncTable = () =>
      within(within(document.getElementById("admin-sync") as HTMLElement).getByRole("table"));
    await waitFor(() => expect(syncTable().getByText("Scheduled")).toBeInTheDocument());
    expect(syncTable().getByText("Manual")).toBeInTheDocument();
    // Friendly labels, never the raw enum strings, for mode/status.
    expect(syncTable().getByText("Live")).toBeInTheDocument();
    expect(syncTable().getByText("Dry Run")).toBeInTheDocument();
    expect(syncTable().getByText("Success")).toBeInTheDocument();
    expect(syncTable().getByText("Running")).toBeInTheDocument();
    expect(syncTable().queryByText("DRY_RUN")).not.toBeInTheDocument();
    expect(syncTable().queryByText("SUCCESS")).not.toBeInTheDocument();
    // Duration computed for the completed run; still-running run shows a dash.
    expect(syncTable().getByText("1m 13s")).toBeInTheDocument();
    expect(syncTable().getAllByText("—").length).toBeGreaterThan(0);
  });

  it("Audit Log tab shows scheduled sync activity under a System actor, distinct from a manual admin action", async () => {
    vi.mocked(api.listAuditTimeline).mockResolvedValue(
      mockAuditPage(
        [
          {
            id: "t1",
            timestamp: "2026-08-24T06:01:13Z",
            actor_type: "system",
            actor_label: "System — BambooHR Scheduler",
            action_label: "BambooHR scheduled synchronization completed",
            action: null,
            category: "sync_operations",
            source: "scheduled",
            mode: "LIVE",
            status: "SUCCESS",
            run_id: "11111111-2222-3333-4444-555555555555",
            correlation_id: "corr-sched",
            target_type: "sync_run",
            target_id: "11111111-2222-3333-4444-555555555555",
            target_label: "BambooHR sync run (11111111)",
            duration_seconds: 73,
            details: {},
          },
          {
            id: "t2",
            timestamp: "2026-08-24T05:00:00Z",
            actor_type: "user",
            actor_label: "Nadia Silva",
            action_label: "Deactivated user cs@example.com",
            action: "user.deactivate",
            category: "users_access",
            source: null,
            mode: null,
            status: null,
            run_id: null,
            correlation_id: null,
            target_type: "user",
            target_id: "u2",
            target_label: "CS Person (cs@example.com)",
            duration_seconds: null,
            details: {},
          },
        ],
        { category_counts: { users_access: 1, sync_operations: 1, dashboard_content: 0, sessions: 0 } },
      ),
    );

    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Audit Log" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Audit Log");

    await waitFor(() => expect(screen.getByText("System — BambooHR Scheduler")).toBeInTheDocument());
    expect(screen.getByText("BambooHR scheduled synchronization completed")).toBeInTheDocument();
    expect(screen.getByText("Nadia Silva")).toBeInTheDocument();
    expect(screen.getByText("Deactivated user cs@example.com")).toBeInTheDocument();
    // The system actor gets a visible "System" badge; the human admin's row doesn't.
    expect(screen.getByText("System")).toBeInTheDocument();
    const auditPanel = within(document.getElementById("admin-audit") as HTMLElement);
    // Target column shows the resolved label, never the raw "type:id" shape.
    expect(auditPanel.getByText("BambooHR sync run (11111111)")).toBeInTheDocument();
    expect(auditPanel.getByText("CS Person (cs@example.com)")).toBeInTheDocument();
    expect(auditPanel.queryByText(/^user:/)).not.toBeInTheDocument();
    expect(auditPanel.queryByText(/^sync_run:/)).not.toBeInTheDocument();

    // Switch to the Sync & Operations tab to see the friendly source/mode/status
    // columns - they no longer appear (as always-em-dash) on All Activity.
    await user.click(auditPanel.getByRole("tab", { name: /Sync & Operations/ }));
    await waitFor(() =>
      expect(auditPanel.getByText("BambooHR sync run (11111111)").closest("tr")).not.toBeNull(),
    );
    const syncRow = auditPanel.getByText("BambooHR sync run (11111111)").closest("tr")!;
    expect(within(syncRow).getByText("Scheduled")).toBeInTheDocument();
    expect(within(syncRow).getByText("Live")).toBeInTheDocument();
    expect(within(syncRow).getByText("Success")).toBeInTheDocument();
    expect(screen.queryByText("null")).not.toBeInTheDocument();
    // Timestamp stays on one line - am/pm never wraps to its own line
    // (the exact day/hour are timezone-dependent in this test runner, so
    // match only the fixed "HH:MM:SS am/pm" shape and assert the nowrap
    // class carries the am/pm suffix with it).
    const timestampCells = auditPanel.getAllByText(/\d{1,2}:\d{2}:\d{2} (am|pm)/);
    expect(timestampCells.length).toBeGreaterThan(0);
    for (const cell of timestampCells) expect(cell).toHaveClass("whitespace-nowrap");
  });

  it("Audit Log tab shows an empty state when the timeline has no entries", async () => {
    render(<AdminView />);
    await waitFor(() => expect(screen.getByRole("tab", { name: "Audit Log" })).toBeInTheDocument());
    const user = userEvent.setup();
    await selectCategory(user, "Audit Log");

    await waitFor(() => expect(screen.getByText("No audit activity yet.")).toBeInTheDocument());
  });

  it("a failed audit-timeline fetch surfaces a localized error, not a broken page", async () => {
    // One widget's endpoint failing must not blank the whole Admin page
    // (Promise.allSettled, not Promise.all) - every other section that did
    // load stays usable, and only the Audit Log tab shows the failure.
    vi.mocked(api.listAuditTimeline).mockRejectedValue(new ApiError(500, "Server error"));

    render(<AdminView />);

    await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");

    const user = userEvent.setup();
    await selectCategory(user, "Audit Log");
    const auditPanel = within(document.getElementById("admin-audit") as HTMLElement);
    await waitFor(() => expect(auditPanel.getByText("Server error")).toBeInTheDocument());
    expect(auditPanel.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("a total load failure surfaces an inline, retryable Overview error - the console never blanks", async () => {
    const allApiFns = [
      api.listAdminUsers, api.listAdminClients, api.listAdminEmployees, api.listRelationships,
      api.listPreassignments, api.listAnnouncementsAdmin, api.listAuditEvents, api.listSyncRuns,
      api.listAuditTimeline, api.listViewAsCandidates, api.getDerivedAccessStatus, api.getVersion,
      api.getOverviewSummary,
    ];
    for (const fn of allApiFns) {
      vi.mocked(fn).mockRejectedValue(new ApiError(500, "Server error"));
    }

    render(<AdminView />);

    // The Overview summary failed - its own inline error + Retry are shown,
    // and the tablist stays on screen (genuine per-tab lazy loading means a
    // failed load is never a full-page blank).
    await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
    const overview = within(document.getElementById("admin-overview") as HTMLElement);
    await waitFor(() => expect(overview.getByText("Server error")).toBeInTheDocument());
    expect(overview.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("shows the clean 'Access denied' screen for a non-admin, never a raw 403/error from the admin-only calls", async () => {
    mockMeState.current = {
      me: {
        user_id: "u2", email: "cs@example.com", display_name: "CS Person", is_portal_admin: false,
        client_relationships: [], visible_client_count: 0,
      represented_client_count: 0, visible_employee_count: 0, client_scope_kind: "assigned", is_business_partner: false, viewing_as: null,
      },
      loading: false,
      error: null,
    };

    render(<AdminView />);

    await waitFor(() => expect(screen.getByText("Access denied")).toBeInTheDocument());
    expect(screen.getByText(/requires a Portal Administrator or a delegated Management role/)).toBeInTheDocument();
    // None of the 9 admin-only endpoints should ever be called for a
    // non-admin - the whole point of gating on me.is_portal_admin before
    // firing them, same guarantee the old sequential getMe()-first fetch
    // provided.
    expect(api.listAdminUsers).not.toHaveBeenCalled();
    expect(api.listSyncRuns).not.toHaveBeenCalled();
    expect(api.listAuditTimeline).not.toHaveBeenCalled();
  });

  it("shows the sign-in error screen (not a generic error) when MeContext's own /me fetch fails with 401", async () => {
    mockMeState.current = {
      me: null,
      loading: false,
      error: new ApiError(401, "Session expired"),
    };

    render(<AdminView />);

    // AuthErrorState renders a fixed friendly message per errorCode, not
    // the raw error.message - assert on that rendered text, which is
    // exactly what AdminView's authError branch (fed from MeContext's
    // error here) is expected to produce.
    await waitFor(() => expect(screen.getByText("Your session has expired")).toBeInTheDocument());
    expect(api.listAdminUsers).not.toHaveBeenCalled();
  });

  it("never calls api.getMe - /me is fetched exactly once, by MeContext, not duplicated by AdminView", async () => {
    render(<AdminView />);

    // AdminView's mocked `api` object intentionally has no getMe at all
    // (see the vi.mock("@/lib/api", ...) above) - if AdminView still
    // called api.getMe() itself internally, this render would throw
    // "api.getMe is not a function" instead of successfully reaching the
    // Overview tab. Reaching it at all is the regression proof for the
    // redundant-call fix.
    await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
    expect((api as Record<string, unknown>).getMe).toBeUndefined();
  });

  describe("Derived Access Control Centre", () => {
    async function openDerivedAccess(user: ReturnType<typeof userEvent.setup>) {
      await selectCategory(user, "Access & Relationships");
      await user.click(screen.getByRole("tab", { name: "Derived Access" }));
      await waitFor(() =>
        expect(screen.getByRole("heading", { name: "Derived Access Control Centre" })).toBeInTheDocument()
      );
    }

    it("shows the plain-English status and disables Activate until reconciled", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(makeDerivedStatus());
      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      expect(screen.getByTestId("derived-access-state")).toHaveTextContent("Reconciliation required");
      expect(screen.getByRole("button", { name: "Activate derived access" })).toBeDisabled();
      expect(screen.getByRole("button", { name: "Reconcile all users" })).toBeEnabled();
    });

    it("runs the guided workflow: reconcile then activate", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(makeDerivedStatus());
      const reconciled = makeDerivedStatus({ phase: "RECONCILED", can_activate: true });
      vi.mocked(api.reconcileDerivedAccess).mockResolvedValue(
        makeDerivedActionResult(reconciled, { reconcile_result: { created: 2, revoked: 0 }, message: "Reconciliation applied." })
      );
      const activated = makeDerivedStatus({
        phase: "ACTIVE", display_state: "Active", read_enabled: true, can_pause: true, can_enable_auto_maintenance: true,
      });
      vi.mocked(api.activateDerivedAccess).mockResolvedValue(makeDerivedActionResult(activated, { message: "Derived access is now active." }));

      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      await user.click(screen.getByRole("button", { name: "Reconcile all users" }));
      await waitFor(() => expect(api.reconcileDerivedAccess).toHaveBeenCalled());
      await waitFor(() =>
        expect(screen.getByRole("button", { name: "Activate derived access" })).toBeEnabled()
      );

      await user.click(screen.getByRole("button", { name: "Activate derived access" }));
      await waitFor(() => expect(api.activateDerivedAccess).toHaveBeenCalledWith(fakeAuthHeaders));
      await waitFor(() => expect(screen.getByTestId("derived-access-state")).toHaveTextContent("Active"));
    });

    it("prompts for the confirmation phrase before activating in Production", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(
        makeDerivedStatus({
          phase: "RECONCILED",
          can_activate: true,
          environment: "prod",
          activation_confirmation_phrase: "ACTIVATE DERIVED ACCESS IN PRODUCTION",
        })
      );
      const activated = makeDerivedStatus({ phase: "ACTIVE", display_state: "Active", environment: "prod", read_enabled: true });
      vi.mocked(api.activateDerivedAccess).mockResolvedValue(makeDerivedActionResult(activated));
      const promptSpy = vi.fn(() => "ACTIVATE DERIVED ACCESS IN PRODUCTION");
      vi.stubGlobal("prompt", promptSpy);

      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      await user.click(screen.getByRole("button", { name: "Activate derived access" }));
      expect(promptSpy).toHaveBeenCalled();
      await waitFor(() =>
        expect(api.activateDerivedAccess).toHaveBeenCalledWith(
          fakeAuthHeaders,
          "ACTIVATE DERIVED ACCESS IN PRODUCTION"
        )
      );
    });

    it("does not call activate when the Production confirmation prompt is cancelled", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(
        makeDerivedStatus({ phase: "RECONCILED", can_activate: true, environment: "prod" })
      );
      vi.stubGlobal("prompt", vi.fn(() => null)); // user hit Cancel

      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      await user.click(screen.getByRole("button", { name: "Activate derived access" }));
      expect(api.activateDerivedAccess).not.toHaveBeenCalled();
    });

    it("surfaces a 403 from an out-of-order action as an error message", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(makeDerivedStatus({ phase: "RECONCILED", can_activate: true }));
      vi.mocked(api.activateDerivedAccess).mockRejectedValue(
        new ApiError(403, "Run 'Reconcile all users' at least once before activating derived access.")
      );
      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      await user.click(screen.getByRole("button", { name: "Activate derived access" }));
      await waitFor(() =>
        expect(screen.getByText(/Reconcile all users.*before activating/)).toBeInTheDocument()
      );
    });

    it("shows the emergency-disable banner and blocks Activate when the env override is set", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(
        makeDerivedStatus({
          emergency_disable_active: true, phase: "RECONCILED", can_activate: false, can_reconcile: true,
        })
      );
      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      expect(screen.getByText(/Emergency disable is set/)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Activate derived access" })).toBeDisabled();
      // Reconcile stays usable under an emergency disable.
      expect(screen.getByRole("button", { name: "Reconcile all users" })).toBeEnabled();
    });

    it("pauses derived access", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(
        makeDerivedStatus({ phase: "ACTIVE", display_state: "Active", read_enabled: true, can_pause: true })
      );
      const paused = makeDerivedStatus({ phase: "PAUSED", display_state: "Paused", can_activate: true });
      vi.mocked(api.pauseDerivedAccess).mockResolvedValue(makeDerivedActionResult(paused, { message: "Derived access is paused." }));

      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      await user.click(screen.getByRole("button", { name: "Pause derived access" }));
      await waitFor(() => expect(api.pauseDerivedAccess).toHaveBeenCalled());
      await waitFor(() => expect(screen.getByTestId("derived-access-state")).toHaveTextContent("Paused"));
    });

    it("toggles automatic maintenance off with a single button", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(
        makeDerivedStatus({
          phase: "ACTIVE", display_state: "Active", read_enabled: true,
          auto_maintenance_enabled: true, sync_reconcile_enabled: true, login_reconcile_enabled: true,
          can_pause: true, can_emergency_rollback: true,
        })
      );
      const off = makeDerivedStatus({ phase: "ACTIVE", display_state: "Active", read_enabled: true, can_pause: true });
      vi.mocked(api.setDerivedAccessAutoMaintenance).mockResolvedValue(makeDerivedActionResult(off, { message: "Automatic maintenance disabled." }));

      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      const btn = screen.getByRole("button", { name: "Turn off automatic maintenance" });
      expect(btn).toBeEnabled();
      await user.click(btn);
      await waitFor(() => expect(api.setDerivedAccessAutoMaintenance).toHaveBeenCalledWith(fakeAuthHeaders, false));
    });

    it("runs emergency rollback", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(
        makeDerivedStatus({ phase: "ACTIVE", display_state: "Active", read_enabled: true, can_pause: true, can_emergency_rollback: true })
      );
      const rolled = makeDerivedStatus({ phase: "PAUSED", display_state: "Paused", can_activate: true });
      vi.mocked(api.emergencyRollbackDerivedAccess).mockResolvedValue(makeDerivedActionResult(rolled));

      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      await user.click(screen.getByRole("button", { name: "Emergency rollback" }));
      await waitFor(() => expect(api.emergencyRollbackDerivedAccess).toHaveBeenCalled());
      await waitFor(() => expect(screen.getByTestId("derived-access-state")).toHaveTextContent("Paused"));
    });

    it("renders the preview result block and clears it after a state change", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(makeDerivedStatus());
      vi.mocked(api.previewDerivedAccess).mockResolvedValue(
        makeDerivedActionResult(makeDerivedStatus(), { reconcile_result: { created: 3, revoked: 1 } })
      );
      const reconciled = makeDerivedStatus({ phase: "RECONCILED", can_activate: true });
      vi.mocked(api.reconcileDerivedAccess).mockResolvedValue(makeDerivedActionResult(reconciled, { reconcile_result: { created: 3, revoked: 1 } }));

      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      await user.click(screen.getByRole("button", { name: "Preview changes" }));
      await waitFor(() => expect(screen.getByText(/Last preview \(nothing was changed\)/)).toBeInTheDocument());

      await user.click(screen.getByRole("button", { name: "Reconcile all users" }));
      await waitFor(() =>
        expect(screen.queryByText(/Last preview \(nothing was changed\)/)).not.toBeInTheDocument()
      );
    });

    it("re-fetches status after a rejected action so the buttons re-gate", async () => {
      vi.mocked(api.getDerivedAccessStatus)
        .mockResolvedValueOnce(makeDerivedStatus({ phase: "RECONCILED", can_activate: true }))
        .mockResolvedValue(makeDerivedStatus({ phase: "ACTIVE", display_state: "Active", read_enabled: true, can_pause: true }));
      vi.mocked(api.activateDerivedAccess).mockRejectedValue(new ApiError(403, "already active elsewhere"));

      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      await user.click(screen.getByRole("button", { name: "Activate derived access" }));
      await waitFor(() => expect(screen.getByText("already active elsewhere")).toBeInTheDocument());
      // second getDerivedAccessStatus resolved with the fresher ACTIVE state
      await waitFor(() => expect(screen.getByTestId("derived-access-state")).toHaveTextContent("Active"));
    });

    it("shows a load error and no action buttons when the status fetch fails", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockRejectedValue(new ApiError(500, "boom"));
      render(<AdminView />);
      const user = userEvent.setup();
      await selectCategory(user, "Access & Relationships");
      await user.click(screen.getByRole("tab", { name: "Derived Access" }));
      await waitFor(() => expect(screen.getByText("boom")).toBeInTheDocument());
      expect(screen.queryByRole("button", { name: "Reconcile all users" })).not.toBeInTheDocument();
    });

    it("disables every action while a View-As session is active", async () => {
      vi.mocked(api.getDerivedAccessStatus).mockResolvedValue(
        makeDerivedStatus({
          phase: "ACTIVE", display_state: "Active", read_enabled: true, view_as_active: true,
          can_preview: false, can_reconcile: false, can_activate: false, can_pause: false,
          can_enable_auto_maintenance: false, can_emergency_rollback: false,
        })
      );
      render(<AdminView />);
      const user = userEvent.setup();
      await openDerivedAccess(user);

      expect(screen.getByText(/disabled while View-As is active/)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Preview changes" })).toBeDisabled();
      expect(screen.getByRole("button", { name: "Reconcile all users" })).toBeDisabled();
      expect(screen.getByRole("button", { name: "Pause derived access" })).toBeDisabled();
    });
  });

  describe("per-user function-role editing", () => {
    // A user holding exactly one non-admin role - lets a single Save
    // exercise both a grant and a revoke.
    const viewerUser = {
      id: "u7", email: "viewer@example.com", display_name: "Vee Viewer",
      is_portal_admin: false, is_active: true, is_protected: false,
      roles: ["org_wide_viewer"],
    };

    async function openAccessTab() {
      render(<AdminView />);
      await waitFor(() =>
        expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument(),
      );
      const user = userEvent.setup();
      await selectCategory(user, "Access & Relationships");
      return user;
    }

    function rowFor(email: string) {
      return screen.getByRole("button", { name: email }).closest("tr")!;
    }

    it("shows each user's assigned roles as readable badges, and 'Portal User' when they have none", async () => {
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      expect(within(rowFor("admin@example.com")).getByText("Portal Administrator")).toBeInTheDocument();
      // cs@example.com holds no function role.
      expect(within(rowFor("cs@example.com")).getByText("Portal User")).toBeInTheDocument();
      void user;
    });

    it("opening the role editor preselects the user's current roles", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewerUser]);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "viewer@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));

      expect(screen.getByRole("checkbox", { name: /Organisation-wide Viewer/ })).toBeChecked();
      expect(screen.getByRole("checkbox", { name: /Portal Content Editor/ })).not.toBeChecked();
      expect(screen.getByRole("checkbox", { name: /Portal Operations Manager/ })).not.toBeChecked();
      expect(screen.getByRole("checkbox", { name: /^Portal Administrator/ })).not.toBeChecked();
    });

    it("one Save sets the roles to exactly the drafted set in a single call", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewerUser]);
      vi.mocked(api.setUserRoles).mockResolvedValue(adminUser({ ...viewerUser, roles: ["portal_content_editor"] }));
      vi.mocked(api.getAdminUserDetail).mockResolvedValue(
        adminUserDetail({ ...viewerUser, roles: ["portal_content_editor"] }),
      );
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "viewer@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));

      await user.click(screen.getByRole("checkbox", { name: /Organisation-wide Viewer/ })); // uncheck
      await user.click(screen.getByRole("checkbox", { name: /Portal Content Editor/ })); // check
      await user.click(screen.getByRole("button", { name: "Save roles" }));

      // One bulk call carrying exactly the drafted role set - no per-role
      // grant/revoke round-trips.
      await waitFor(() =>
        expect(api.setUserRoles).toHaveBeenCalledWith(expect.anything(), "u7", ["portal_content_editor"]),
      );
      expect(api.setUserRoles).toHaveBeenCalledTimes(1);
      expect(api.grantUserRole).not.toHaveBeenCalled();
      expect(api.revokeUserRole).not.toHaveBeenCalled();
    });

    it("Save is disabled until something changes, and Cancel restores the original selection", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewerUser]);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "viewer@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));

      expect(screen.getByRole("button", { name: "Save roles" })).toBeDisabled();
      await user.click(screen.getByRole("checkbox", { name: /Portal Content Editor/ }));
      expect(screen.getByRole("button", { name: "Save roles" })).toBeEnabled();
      expect(screen.getByText("Unsaved changes")).toBeInTheDocument();

      await user.click(screen.getByRole("button", { name: "Cancel" }));
      expect(api.grantUserRole).not.toHaveBeenCalled();
      expect(api.revokeUserRole).not.toHaveBeenCalled();
      // editor closed
      expect(screen.queryByRole("checkbox", { name: /Portal Content Editor/ })).not.toBeInTheDocument();
      // reopen -> back to just the original role
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));
      expect(screen.getByRole("checkbox", { name: /Organisation-wide Viewer/ })).toBeChecked();
      expect(screen.getByRole("checkbox", { name: /Portal Content Editor/ })).not.toBeChecked();
    });

    it("a successful save splices the row (no list refetch) and closes the editor", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewerUser]);
      vi.mocked(api.setUserRoles).mockResolvedValue(
        adminUser({ ...viewerUser, roles: ["org_wide_viewer", "portal_content_editor"] }),
      );
      vi.mocked(api.getAdminUserDetail).mockResolvedValue(
        adminUserDetail({ ...viewerUser, roles: ["org_wide_viewer", "portal_content_editor"] }),
      );
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "viewer@example.com" })).toBeInTheDocument());
      const callsBefore = vi.mocked(api.listAdminUsers).mock.calls.length;
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));
      await user.click(screen.getByRole("checkbox", { name: /Portal Content Editor/ }));
      await user.click(screen.getByRole("button", { name: "Save roles" }));

      // editor closes on success...
      await waitFor(() =>
        expect(screen.queryByRole("checkbox", { name: /Portal Content Editor/ })).not.toBeInTheDocument(),
      );
      // ...and the row now shows the new badge, spliced from the response -
      // the whole /admin/users list was NOT refetched.
      expect(within(rowFor("viewer@example.com")).getByText("Portal Content Editor")).toBeInTheDocument();
      expect(vi.mocked(api.listAdminUsers).mock.calls.length).toBe(callsBefore);
    });

    it("an API failure never shows success - it surfaces the error and keeps the editor open", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewerUser]);
      vi.mocked(api.setUserRoles).mockRejectedValue(new ApiError(400, "Only an active user can be granted a role."));
      vi.mocked(api.getAdminUserDetail).mockResolvedValue({
        ...viewerUser, entra_object_id: "oid7", relationships: [], derived_grants: [], suppressions: [],
      } as never);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "viewer@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));
      await user.click(screen.getByRole("checkbox", { name: /Portal Content Editor/ }));
      await user.click(screen.getByRole("button", { name: "Save roles" }));

      await waitFor(() =>
        expect(screen.getByText(/Not applied:.*Only an active user/)).toBeInTheDocument(),
      );
      // editor still open
      expect(screen.getByRole("checkbox", { name: /Portal Content Editor/ })).toBeInTheDocument();
    });

    it("an atomic failure sticks nothing and re-syncs the editor to the server state", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewerUser]);
      vi.mocked(api.setUserRoles).mockRejectedValue(new ApiError(500, "boom"));
      // the server still holds exactly the original role
      vi.mocked(api.getAdminUserDetail).mockResolvedValue({
        ...viewerUser, entra_object_id: "oid7", relationships: [], derived_grants: [], suppressions: [],
      } as never);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "viewer@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));
      await user.click(screen.getByRole("checkbox", { name: /Organisation-wide Viewer/ }));
      await user.click(screen.getByRole("checkbox", { name: /Portal Operations Manager/ }));
      await user.click(screen.getByRole("button", { name: "Save roles" }));

      await waitFor(() => expect(screen.getByText(/Not applied:.*boom/)).toBeInTheDocument());
      // nothing stuck - the editor shows the real (unchanged) server state
      expect(screen.getByRole("checkbox", { name: /Organisation-wide Viewer/ })).toBeChecked();
      expect(screen.getByRole("checkbox", { name: /Portal Operations Manager/ })).not.toBeChecked();
    });

    it("unchecking Portal Administrator clears BOTH admin signals (role revoke + legacy boolean)", async () => {
      const admin2 = {
        id: "u8", email: "admin2@example.com", display_name: "Second Admin",
        is_portal_admin: true, is_active: true, is_protected: false,
        roles: ["portal_administrator"],
      };
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, admin2]);
      vi.mocked(api.setUserRoles).mockResolvedValue(adminUser({ ...admin2, roles: [] }));
      vi.mocked(api.setUserPortalAdmin).mockResolvedValue(
        adminUser({ id: "u8", email: "admin2@example.com", display_name: "Second Admin", roles: [] }),
      );
      vi.mocked(api.getAdminUserDetail).mockResolvedValue(adminUserDetail({ ...admin2, roles: [] }));
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin2@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("admin2@example.com")).getByRole("button", { name: "Manage roles" }));
      await user.click(screen.getByRole("checkbox", { name: /^Portal Administrator/ }));
      await user.click(screen.getByRole("button", { name: "Save roles" }));

      // the bulk call drops portal_administrator from the set...
      await waitFor(() => expect(api.setUserRoles).toHaveBeenCalledWith(expect.anything(), "u8", []));
      // ...and the legacy boolean is cleared to match.
      expect(api.setUserPortalAdmin).toHaveBeenCalledWith(expect.anything(), "u8", false);
    });

    it("checking Portal Administrator sets BOTH admin signals (role grant + legacy boolean)", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewerUser]);
      vi.mocked(api.setUserRoles).mockResolvedValue(
        adminUser({ ...viewerUser, roles: ["org_wide_viewer", "portal_administrator"] }),
      );
      vi.mocked(api.setUserPortalAdmin).mockResolvedValue(
        adminUser({
          id: "u7", email: "viewer@example.com", display_name: "Vee Viewer",
          roles: ["org_wide_viewer", "portal_administrator"],
        }),
      );
      vi.mocked(api.getAdminUserDetail).mockResolvedValue(
        adminUserDetail({ ...viewerUser, roles: ["org_wide_viewer", "portal_administrator"] }),
      );
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "viewer@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));
      await user.click(screen.getByRole("checkbox", { name: /^Portal Administrator/ }));
      await user.click(screen.getByRole("button", { name: "Save roles" }));

      await waitFor(() =>
        expect(api.setUserRoles).toHaveBeenCalledWith(
          expect.anything(),
          "u7",
          expect.arrayContaining(["org_wide_viewer", "portal_administrator"]),
        ),
      );
      expect(api.setUserPortalAdmin).toHaveBeenCalledWith(expect.anything(), "u7", true);
    });

    it("the Portal Administrator checkbox is locked on your own row (no self-demotion)", async () => {
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("admin@example.com")).getByRole("button", { name: "Manage roles" }));
      const box = screen.getByRole("checkbox", { name: /^Portal Administrator/ });
      expect(box).toBeChecked();
      expect(box).toBeDisabled();
      expect(screen.getByText(/cannot remove your own Portal Administrator/i)).toBeInTheDocument();
    });

    it("the sole remaining active admin cannot be un-adminned from the editor", async () => {
      // `me` is a different user so the self-demotion lock does not apply -
      // isolates the last-admin lock. u1 is then the only active admin.
      mockMeState.current = {
        me: {
          user_id: "uX", email: "other-admin@example.com", display_name: "Other", is_portal_admin: true,
          client_relationships: [], visible_client_count: 0, represented_client_count: 0,
          visible_employee_count: 0, client_scope_kind: "all", is_business_partner: false, viewing_as: null,
          roles: ["portal_administrator"], permissions: ALL_PERMISSION_KEYS,
        },
        loading: false,
        error: null,
      };
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("admin@example.com")).getByRole("button", { name: "Manage roles" }));
      const box = screen.getByRole("checkbox", { name: /^Portal Administrator/ });
      expect(box).toBeChecked();
      expect(box).toBeDisabled();
      expect(screen.getByText(/At least one active Portal Administrator must remain/i)).toBeInTheDocument();
    });

    it("for an inactive user, new roles cannot be checked but a held role can still be revoked", async () => {
      const inactive = {
        id: "u6", email: "dormant@example.com", display_name: "Dormant",
        is_portal_admin: false, is_active: false, is_protected: false,
        roles: ["portal_content_editor"],
      };
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, inactive]);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "dormant@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("dormant@example.com")).getByRole("button", { name: "Manage roles" }));

      expect(screen.getByRole("checkbox", { name: /Organisation-wide Viewer/ })).toBeDisabled(); // add blocked
      expect(screen.getByRole("checkbox", { name: /Portal Content Editor/ })).toBeEnabled(); // revoke allowed
      expect(screen.getAllByText(/Inactive users cannot be granted a role/i).length).toBeGreaterThan(0);
    });

    it("a protected Portal Administrator has no 'Edit roles' control", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([
        {
          id: "u3", email: "owner@dijitalteam.com", display_name: "System Owner",
          is_portal_admin: true, is_active: true, is_protected: true, roles: ["portal_administrator"],
        },
        ...mockUsers,
      ]);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "owner@dijitalteam.com" })).toBeInTheDocument());
      expect(within(rowFor("owner@dijitalteam.com")).queryByRole("button", { name: "Manage roles" })).not.toBeInTheDocument();
      void user;
    });

    it("a delegated Management user who is not a Portal Administrator sees no role-editing controls", async () => {
      mockMeState.current = {
        me: {
          user_id: "u9", email: "delegate@example.com", display_name: "Delegate", is_portal_admin: false,
          client_relationships: [], visible_client_count: 0, represented_client_count: 0,
          visible_employee_count: 0, client_scope_kind: "client", is_business_partner: false, viewing_as: null,
          roles: ["portal_content_editor"], permissions: ["access.manage", "dashboard.view"],
        },
        loading: false,
        error: null,
      };
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      expect(screen.queryByRole("button", { name: "Manage roles" })).not.toBeInTheDocument();
      void user;
    });

    it("v2.5.0: an access_relationships.manage-only persona sees only the Relationships sub-tab", async () => {
      mockMeState.current = {
        me: {
          user_id: "carla", email: "carla@example.com", display_name: "Carla", is_portal_admin: false,
          client_relationships: [], visible_client_count: 0, represented_client_count: 0,
          visible_employee_count: 0, client_scope_kind: "client", is_business_partner: false, viewing_as: null,
          roles: [], permissions: ["access_relationships.view", "access_relationships.manage"],
        },
        loading: false,
        error: null,
      };
      render(<AdminView />);
      const user = userEvent.setup();
      await waitFor(() =>
        expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument(),
      );
      await selectCategory(user, "Access & Relationships");
      await waitFor(() => expect(screen.getByRole("tab", { name: "Relationships" })).toBeInTheDocument());
      // v2.10.0: Access Lookup deliberately also accepts
      // access_relationships.view/.manage as alternatives (unchanged since
      // v2.9.0 - this persona could already reach it), and Access Lookup
      // now sorts FIRST in both the permitted-subtab list and the default-
      // landing-tab order (the approved plan's tab reorder, Part 6 §1) -
      // so this persona now lands on Access Lookup by default, with
      // Relationships still present and one click away, not auto-selected.
      expect(screen.getByRole("tab", { name: "Access Lookup" })).toBeInTheDocument();
      expect(screen.getByRole("tab", { name: "Access Lookup" })).toHaveAttribute("aria-selected", "true");
      expect(screen.getByRole("tab", { name: "Relationships" })).toHaveAttribute("aria-selected", "false");
      expect(screen.queryByRole("tab", { name: "Users" })).not.toBeInTheDocument();
      expect(screen.queryByRole("tab", { name: "Effective Access" })).not.toBeInTheDocument();
      expect(screen.queryByRole("tab", { name: "Derived Access" })).not.toBeInTheDocument();
    });

    it("v2.5.0: a preassignments.manage-only persona sees only the Preassignments subsection under Team Assignments, not the manager/employee Assignments subsection", async () => {
      mockMeState.current = {
        me: {
          user_id: "carla", email: "carla@example.com", display_name: "Carla", is_portal_admin: false,
          client_relationships: [], visible_client_count: 0, represented_client_count: 0,
          visible_employee_count: 0, client_scope_kind: "client", is_business_partner: false, viewing_as: null,
          roles: [], permissions: ["preassignments.view", "preassignments.manage"],
        },
        loading: false,
        error: null,
      };
      render(<AdminView />);
      const user = userEvent.setup();
      await waitFor(() => expect(screen.getByRole("tab", { name: /Team Assignments/ })).toBeInTheDocument());
      await selectCategory(user, "Team Assignments");
      await waitFor(() => expect(screen.getByRole("tab", { name: "Preassignments" })).toBeInTheDocument());
      expect(screen.getByRole("tab", { name: "Preassignments" })).toHaveAttribute("aria-selected", "true");
      expect(screen.queryByRole("tab", { name: "Assignments" })).not.toBeInTheDocument();
      // preassignments.manage holds the Create form.
      expect(await screen.findByRole("button", { name: "Create" })).toBeInTheDocument();
    });

    it("a team_assignments.manage-only persona sees the relationships loader fire and the manager dropdown populate on opening Team Assignments directly (v2.7.1 fix)", async () => {
      vi.mocked(api.listRelationships).mockResolvedValue([
        {
          id: "rel-team-1", user_id: "mgr-1", user_email: "manager@example.com",
          client_id: "client-1", client_name: "Beta Logistics", assignment_type: "CLIENT_MANAGER",
          manager_scope: "TEAM_SCOPED", status: "ACTIVE", revoked_at: null, source: "PORTAL",
        },
      ]);
      mockMeState.current = {
        me: {
          user_id: "tara", email: "tara@example.com", display_name: "Tara", is_portal_admin: false,
          client_relationships: [], visible_client_count: 0, represented_client_count: 0,
          visible_employee_count: 0, client_scope_kind: "client", is_business_partner: false, viewing_as: null,
          roles: [], permissions: ["team_assignments.manage"],
        },
        loading: false,
        error: null,
      };
      render(<AdminView />);
      const user = userEvent.setup();
      await waitFor(() => expect(screen.getByRole("tab", { name: /Team Assignments/ })).toBeInTheDocument());
      await selectCategory(user, "Team Assignments");
      await waitFor(() => expect(screen.getByRole("tab", { name: "Assignments" })).toBeInTheDocument());

      // The relationships loader must have actually fired for this
      // persona (no access.manage / access_relationships.* held) - before
      // the fix it was gated to access.manage alone and never ran.
      await waitFor(() => expect(api.listRelationships).toHaveBeenCalled());
      // And the Team-scoped manager relationship dropdown must show the
      // one eligible relationship, not stay empty.
      const combo = await screen.findByRole("combobox", { name: /team-scoped manager relationship/i });
      await user.click(combo);
      expect(await screen.findByText(/Beta Logistics/)).toBeInTheDocument();
    });

    it("the users table keeps a horizontal-scroll wrapper so the extra column stays usable on narrow screens", async () => {
      await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      const table = screen.getByRole("button", { name: "admin@example.com" }).closest("table")!;
      expect(table.parentElement).toHaveClass("overflow-x-auto");
    });

    it("there is no separate Portal Admin toggle - Manage roles is the only control", async () => {
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      expect(screen.queryByText("Make Portal Admin")).not.toBeInTheDocument();
      expect(screen.queryByText("Remove Admin Access")).not.toBeInTheDocument();
      void user;
    });

    it("the effective-access summary reflects the current checkbox selection before Save", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewerUser]);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "viewer@example.com" })).toBeInTheDocument());
      await user.click(within(rowFor("viewer@example.com")).getByRole("button", { name: "Manage roles" }));

      expect(screen.getByText(/Grants:.*read of every external client/)).toBeInTheDocument();

      await user.click(screen.getByRole("checkbox", { name: /^Portal Administrator/ }));
      expect(screen.getByText(/Grants: full portal administration/)).toBeInTheDocument();

      await user.click(screen.getByRole("checkbox", { name: /^Portal Administrator/ }));
      await user.click(screen.getByRole("checkbox", { name: /Organisation-wide Viewer/ }));
      expect(screen.getByText("Baseline Portal User access only (Dashboard, Assigned Team, Leave, Calendar).")).toBeInTheDocument();
    });
  });

  describe("By User / By Role sub-views", () => {
    async function openAccessTab() {
      render(<AdminView />);
      await waitFor(() =>
        expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument(),
      );
      const user = userEvent.setup();
      await selectCategory(user, "Access & Relationships");
      return user;
    }

    it("defaults to By User, with By Role available as a second tab", async () => {
      await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      expect(screen.getByRole("tab", { name: "By User" })).toHaveAttribute("aria-selected", "true");
      expect(screen.getByRole("tab", { name: "By Role" })).toHaveAttribute("aria-selected", "false");
    });

    it("By Role shows each role's assigned-user count derived from the already-fetched users, with no extra API call", async () => {
      const withRoles = [
        ...mockUsers,
        {
          id: "u10", email: "viewer2@example.com", display_name: "Viewer Two",
          is_portal_admin: false, is_active: true, is_protected: false,
          roles: ["org_wide_viewer"],
        },
      ];
      vi.mocked(api.listAdminUsers).mockResolvedValue(withRoles);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      const callsBefore = vi.mocked(api.listAdminUsers).mock.calls.length;

      await user.click(screen.getByRole("tab", { name: "By Role" }));
      const viewerCard = screen.getByRole("heading", { name: "Organisation-wide Viewer" }).closest("div")!;
      const adminCard = screen.getByRole("heading", { name: "Portal Administrator" }).closest("div")!;
      const editorCard = screen.getByRole("heading", { name: "Portal Content Editor" }).closest("div")!;
      expect(within(viewerCard).getByText("1 user")).toBeInTheDocument();
      expect(within(adminCard).getByText("1 user")).toBeInTheDocument();
      expect(within(editorCard).getByText("0 users")).toBeInTheDocument();

      // no additional listAdminUsers call was made switching views
      expect(vi.mocked(api.listAdminUsers).mock.calls.length).toBe(callsBefore);
    });

    it("selecting View assignments lists that role's users and 'Manage access' opens their editor in By User", async () => {
      const viewer2 = {
        id: "u10", email: "viewer2@example.com", display_name: "Viewer Two",
        is_portal_admin: false, is_active: true, is_protected: false,
        roles: ["org_wide_viewer"],
      };
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewer2]);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      await user.click(screen.getByRole("tab", { name: "By Role" }));

      const card = screen.getByRole("heading", { name: "Organisation-wide Viewer" }).closest("div")!;
      await user.click(within(card).getByRole("button", { name: "View assignments" }));
      const panel = (await screen.findByRole("heading", { name: /assigned users/ })).closest("div")!;
      await waitFor(() => expect(within(panel).getByText("viewer2@example.com")).toBeInTheDocument());

      await user.click(within(panel).getByRole("button", { name: "Manage access" }));

      // switched back to By User and opened viewer2's role editor
      expect(screen.getByRole("tab", { name: "By User" })).toHaveAttribute("aria-selected", "true");
      await waitFor(() =>
        expect(screen.getByText("Function roles — viewer2@example.com")).toBeInTheDocument(),
      );
    });

    it("By Role's search and active-only filter narrow the assigned-users list", async () => {
      const viewer2 = {
        id: "u10", email: "viewer2@example.com", display_name: "Viewer Two",
        is_portal_admin: false, is_active: false, is_protected: false,
        roles: ["org_wide_viewer"],
      };
      const viewer3 = {
        id: "u11", email: "viewer3@example.com", display_name: "Viewer Three",
        is_portal_admin: false, is_active: true, is_protected: false,
        roles: ["org_wide_viewer"],
      };
      vi.mocked(api.listAdminUsers).mockResolvedValue([...mockUsers, viewer2, viewer3]);
      const user = await openAccessTab();
      await waitFor(() => expect(screen.getByRole("button", { name: "admin@example.com" })).toBeInTheDocument());
      await user.click(screen.getByRole("tab", { name: "By Role" }));
      const card = screen.getByRole("heading", { name: "Organisation-wide Viewer" }).closest("div")!;
      await user.click(within(card).getByRole("button", { name: "View assignments" }));
      const panel = (await screen.findByRole("heading", { name: /assigned users/ })).closest("div")!;
      await waitFor(() => expect(within(panel).getByText("viewer2@example.com")).toBeInTheDocument());
      expect(within(panel).getByText("viewer3@example.com")).toBeInTheDocument();

      await user.click(within(panel).getByLabelText("Active only"));
      expect(within(panel).queryByText("viewer2@example.com")).not.toBeInTheDocument();
      expect(within(panel).getByText("viewer3@example.com")).toBeInTheDocument();

      await user.click(within(panel).getByLabelText("Active only"));
      await user.type(within(panel).getByLabelText("Search within this role's assignments"), "viewer2");
      expect(within(panel).getByText("viewer2@example.com")).toBeInTheDocument();
      expect(within(panel).queryByText("viewer3@example.com")).not.toBeInTheDocument();
    });
  });

  describe("audit log shows the exact function role", () => {
    async function openAuditTab() {
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: /Audit Log/ })).toBeInTheDocument());
      const user = userEvent.setup();
      await selectCategory(user, "Audit Log");
      return user;
    }

    it("renders a human-readable role name for role.granted / role.revoked timeline entries on the Users & Access tab", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(
        mockAuditPage([
          {
            id: "audit:1", timestamp: "2026-09-04T10:00:00Z", actor_type: "user", actor_label: "Madushanka",
            action_label: "Role Granted", action: "role.granted", category: "users_access",
            source: null, mode: null, status: null, run_id: null,
            correlation_id: "u7", target_type: "user", target_id: "u7",
            target_label: "appassistant (appassistant@dijitalteam.com)", duration_seconds: null,
            details: { role: "portal_content_editor", old_roles: [], new_roles: ["portal_content_editor"] },
          },
          {
            id: "audit:2", timestamp: "2026-09-04T09:00:00Z", actor_type: "user", actor_label: "Madushanka",
            action_label: "Role Revoked", action: "role.revoked", category: "users_access",
            source: null, mode: null, status: null, run_id: null,
            correlation_id: "u7", target_type: "user", target_id: "u7",
            target_label: "appassistant", duration_seconds: null,
            details: { role: "org_wide_viewer", old_roles: ["org_wide_viewer"], new_roles: [] },
          },
        ]),
      );
      const user = await openAuditTab();
      await user.click(screen.getByRole("tab", { name: /Users & Access/ }));
      await waitFor(() => expect(screen.getByText("Role Granted")).toBeInTheDocument());
      const grantedRow = screen.getByText("Role Granted").closest("tr")!;
      expect(within(grantedRow).getByText("Portal Content Editor")).toBeInTheDocument();
      const revokedRow = screen.getByText("Role Revoked").closest("tr")!;
      expect(within(revokedRow).getByText("Organisation-wide Viewer")).toBeInTheDocument();
    });

    it("shows a sensible access-type group label (never blank) for a non-role Users & Access entry", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(
        mockAuditPage([
          {
            id: "audit:3", timestamp: "2026-09-04T08:00:00Z", actor_type: "user", actor_label: "Madushanka",
            action_label: "User Deactivate", action: "user.deactivate", category: "users_access",
            source: null, mode: null, status: null, run_id: null,
            correlation_id: "u2", target_type: "user", target_id: "u2",
            target_label: "CS Person (cs@example.com)", duration_seconds: null, details: {},
          },
        ]),
      );
      const user = await openAuditTab();
      await user.click(screen.getByRole("tab", { name: /Users & Access/ }));
      await waitFor(() => expect(screen.getByText("User Deactivate")).toBeInTheDocument());
      const row = screen.getByText("User Deactivate").closest("tr")!;
      expect(within(row).getByText("Identity & Account")).toBeInTheDocument();
    });

    it("Sync & Operations columns (Source/Mode/Status/Duration) never appear on the Users & Access tab", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
      const user = await openAuditTab();
      await user.click(screen.getByRole("tab", { name: /Users & Access/ }));
      const auditPanel = within(document.getElementById("admin-audit") as HTMLElement);
      await waitFor(() => expect(auditPanel.getByText("Role / Access type")).toBeInTheDocument());
      expect(auditPanel.queryByText("Duration")).not.toBeInTheDocument();
      expect(auditPanel.queryByText("Mode")).not.toBeInTheDocument();
      void user;
    });

    it("appends the role name to a role event in the Overview 'Recent activity' widget", async () => {
      vi.mocked(api.getOverviewSummary).mockResolvedValue(
        mockOverviewSummary({
          audit_recent: [
            {
              id: "audit:e1", action: "role.granted", action_label: "Role Granted",
              actor_label: "Madushanka",
              target_label: "appassistant (appassistant@dijitalteam.com)",
              subject_label: "Portal Operations Manager",
              created_at: "2026-09-04T10:00:00Z", category: "users_access",
            },
          ],
        }),
      );
      render(<AdminView />);
      await waitFor(() => expect(screen.getByText(/Role Granted: Portal Operations Manager/)).toBeInTheDocument());
    });
  });

  describe("Audit History category tabs, filters and pagination", () => {
    async function openAuditTab() {
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: /Audit Log/ })).toBeInTheDocument());
      const user = userEvent.setup();
      await selectCategory(user, "Audit Log");
      return { user, panel: within(document.getElementById("admin-audit") as HTMLElement) };
    }

    it("defaults to the All Activity tab and shows category counts on the other tabs", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(
        mockAuditPage([], { category_counts: { users_access: 3, sync_operations: 5, dashboard_content: 1, sessions: 0 } }),
      );
      const { panel } = await openAuditTab();
      await waitFor(() => expect(panel.getByRole("tab", { name: "All Activity" })).toHaveAttribute("aria-selected", "true"));
      expect(panel.getByRole("tab", { name: "Users & Access (3)" })).toBeInTheDocument();
      expect(panel.getByRole("tab", { name: "Sync & Operations (5)" })).toBeInTheDocument();
      expect(panel.getByRole("tab", { name: "Dashboard Content (1)" })).toBeInTheDocument();
    });

    it("switching category tabs requests that category from the server", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
      const { user, panel } = await openAuditTab();
      await waitFor(() => expect(api.listAuditTimeline).toHaveBeenCalled());

      await user.click(panel.getByRole("tab", { name: /Dashboard Content/ }));
      await waitFor(() =>
        expect(api.listAuditTimeline).toHaveBeenCalledWith(
          expect.anything(),
          expect.objectContaining({ category: "dashboard_content", page: 1 }),
        ),
      );
    });

    it("the All Activity tab shows a Category column, never Duration/Mode (sync-only columns)", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
      const { panel } = await openAuditTab();
      await waitFor(() => expect(panel.getByRole("columnheader", { name: "Category" })).toBeInTheDocument());
      expect(panel.queryByRole("columnheader", { name: "Duration" })).not.toBeInTheDocument();
      expect(panel.queryByRole("columnheader", { name: "Mode" })).not.toBeInTheDocument();
    });

    it("search and actor filters are sent to the server and reset the page", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue(mockUsers);
      vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
      const { user, panel } = await openAuditTab();
      await waitFor(() => expect(api.listAuditTimeline).toHaveBeenCalled());

      await user.type(panel.getByLabelText("Search audit history"), "role.granted");
      await waitFor(() =>
        expect(api.listAuditTimeline).toHaveBeenLastCalledWith(
          expect.anything(),
          expect.objectContaining({ q: "role.granted", page: 1 }),
        ),
      );
    });

    it("Reset filters clears search/actor/date and re-fetches with no filters", async () => {
      vi.mocked(api.listAdminUsers).mockResolvedValue(mockUsers);
      vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
      const { user, panel } = await openAuditTab();
      await waitFor(() => expect(api.listAuditTimeline).toHaveBeenCalled());

      await user.type(panel.getByLabelText("Search audit history"), "role");
      await waitFor(() => expect(panel.getByRole("button", { name: "Reset filters" })).toBeInTheDocument());
      await user.click(panel.getByRole("button", { name: "Reset filters" }));
      expect(panel.getByLabelText("Search audit history")).toHaveValue("");
      expect(panel.queryByRole("button", { name: "Reset filters" })).not.toBeInTheDocument();
    });

    it("shows the result count and paginates via the shared Pagination component", async () => {
      const entries = Array.from({ length: 3 }, (_, i) => ({
        id: `audit:${i}`, timestamp: "2026-09-04T10:00:00Z", actor_type: "user" as const,
        actor_label: "Admin", action_label: "Role Granted", action: "role.granted",
        category: "users_access" as const, source: null, mode: null, status: null, run_id: null,
        correlation_id: `c${i}`, target_type: "user", target_id: `u${i}`, target_label: `Target ${i}`,
        duration_seconds: null, details: {},
      }));
      vi.mocked(api.listAuditTimeline).mockResolvedValue(
        mockAuditPage(entries, { total: 120, page: 1, page_size: 50 }),
      );
      const { panel } = await openAuditTab();
      await waitFor(() => expect(panel.getByText("120 results")).toBeInTheDocument());
      expect(panel.getByRole("navigation", { name: "Pagination" })).toBeInTheDocument();
    });

    it("an event-type sub-filter on Users & Access sends the matching action keys to the server", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
      const { user, panel } = await openAuditTab();
      await user.click(panel.getByRole("tab", { name: /Users & Access/ }));
      await waitFor(() => expect(panel.getByLabelText("Filter by event type")).toBeInTheDocument());

      const combo = panel.getByLabelText("Filter by event type");
      await user.click(combo);
      await user.click(await screen.findByRole("option", { name: "Impersonation" }));

      await waitFor(() =>
        expect(api.listAuditTimeline).toHaveBeenLastCalledWith(
          expect.anything(),
          expect.objectContaining({ action: ["view_as.start", "view_as.end", "view_as.expired"] }),
        ),
      );
    });

    it("a failed fetch shows a localized error with Retry that re-fetches", async () => {
      vi.mocked(api.listAuditTimeline).mockRejectedValueOnce(new ApiError(500, "Server error"));
      const { user, panel } = await openAuditTab();
      await waitFor(() => expect(panel.getByText("Server error")).toBeInTheDocument());

      vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
      await user.click(panel.getByRole("button", { name: "Retry" }));
      await waitFor(() => expect(panel.queryByText("Server error")).not.toBeInTheDocument());
    });
  });

  describe("delegated Management roles (RBAC §8)", () => {
    function setMe(permissions: string[], roles: string[] = []) {
      mockMeState.current = {
        me: {
          user_id: "u9", email: "delegate@example.com", display_name: "Delegate", is_portal_admin: false,
          client_relationships: [], visible_client_count: 0, represented_client_count: 0,
          visible_employee_count: 0, client_scope_kind: "client", is_business_partner: false, viewing_as: null,
          roles, permissions,
        },
        loading: false,
        error: null,
      };
    }

    it("a Content Editor sees the Dashboard Content tab + a permission-filtered Overview, and does not call out-of-remit loaders", async () => {
      setMe(["dashboard_content.view", "dashboard_content.manage"], ["portal_content_editor"]);
      render(<AdminView />);

      await waitFor(() => expect(screen.getByRole("tab", { name: /Dashboard Content/ })).toBeInTheDocument());
      // Overview is now shown to any Management-permission holder (its widgets
      // are filtered to the caller's permissions).
      expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument();
      expect(screen.queryByRole("tab", { name: /Access & Relationships/ })).not.toBeInTheDocument();
      expect(screen.queryByRole("tab", { name: /Data Synchronization/ })).not.toBeInTheDocument();

      expect(api.getOverviewSummary).toHaveBeenCalled();
      expect(api.listAdminUsers).not.toHaveBeenCalled();
      expect(api.listSyncRuns).not.toHaveBeenCalled();
      expect(api.listAuditTimeline).not.toHaveBeenCalled();
    });

    it("an Operations Manager sees Sync + Audit tabs and calls their loaders only", async () => {
      setMe(
        ["sync.view", "sync.run", "operational_audit.view", "derived_access.view"],
        ["portal_operations_manager"],
      );
      render(<AdminView />);

      await waitFor(() => expect(screen.getByRole("tab", { name: /Data Synchronization/ })).toBeInTheDocument());
      expect(screen.getByRole("tab", { name: /Audit Log/ })).toBeInTheDocument();
      // Overview is now available to any Management-permission holder.
      expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument();
      expect(screen.queryByRole("tab", { name: /Data Explorer/ })).not.toBeInTheDocument();

      const user = userEvent.setup();
      // The Sync tab's history is server-side keyset-paginated (its own
      // self-contained panel) and loads when that tab is opened.
      await user.click(screen.getByRole("tab", { name: /Data Synchronization/ }));
      await waitFor(() => expect(api.listSyncRunsPaged).toHaveBeenCalled());
      // Audit History is self-contained/lazy - it only fetches once its own
      // tab is actually opened.
      expect(api.listAuditTimeline).not.toHaveBeenCalled();
      await user.click(screen.getByRole("tab", { name: /Audit Log/ }));
      await waitFor(() => expect(api.listAuditTimeline).toHaveBeenCalled());
      // Operational-only: never fetches the raw security-audit "recent activity" feed.
      expect(api.listAuditEvents).not.toHaveBeenCalled();
      expect(api.listAdminUsers).not.toHaveBeenCalled();
    });

    it("a full Portal Administrator still gets the Overview tab", async () => {
      // beforeEach already sets a full-admin me; just render.
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
    });
  });

  /*
   * Brand/design-token pass: the shared "management control" sizing
   * system, the tab hover-border fix, the regrouped Dashboard Content
   * form, and Users pagination + initials avatars.
   */
  describe("shared control sizing, tab hover integrity, form grouping, Users pagination", () => {
    // selectCategory() takes a plain string; these tabs carry badges/counts
    // so they need a pattern.
    async function openTab(user: ReturnType<typeof userEvent.setup>, name: RegExp | string) {
      await waitFor(() => expect(screen.getByRole("tab", { name })).toBeInTheDocument());
      await user.click(screen.getByRole("tab", { name }));
    }

    function makeUsers(n: number) {
      return Array.from({ length: n }, (_, i) => ({
        id: `p${i + 1}`,
        email: `person${String(i + 1).padStart(2, "0")}@example.com`,
        display_name: `Person ${i + 1}`,
        is_portal_admin: false,
        is_active: true,
        is_protected: false,
        roles: [] as string[],
      }));
    }

    it("the admin tab hover treatment never moves the tab, so its border cannot be clipped", async () => {
      const { container } = render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());

      const css = Array.from(container.querySelectorAll("style"))
        .map((n) => n.textContent ?? "")
        .join("\n");

      // jsdom applies no hover styling and computes no layout, so the
      // *visual* defect cannot be reproduced here. What is assertable, and
      // what actually caused it, is the rule itself: the tab hover used to
      // be `transform: translateY(-1px)`, which pushed the 1px border off
      // the pixel grid and into the tablist's overflow clip. Assert the
      // hover rule still exists and is now colour-only.
      // Grab the whole `[role="tab"]:hover { ... }` block, not just its
      // selector line - the declarations sit on the following lines.
      const hoverBlock = css.match(/\[role="tab"\]:hover[^{]*\{[^}]*\}/);
      expect(hoverBlock).not.toBeNull();
      expect(hoverBlock![0]).not.toMatch(/transform/);
      expect(hoverBlock![0]).toMatch(/background-color|border-color/);

      // And nothing anywhere reintroduces a geometric hover shift on a tab.
      expect(css).not.toMatch(/\[role="tab"\][^\n]*:hover[^\n]*translateY/);
    });

    it("Audit history filter controls all share one control class, including the Actor combobox", async () => {
      const user = userEvent.setup();
      const { container } = render(<AdminView />);
      await openTab(user, /Audit Log/);
      await waitFor(() => expect(api.listAuditTimeline).toHaveBeenCalled());

      // Search / Since / Until / Order sit on .dt-control ...
      expect(screen.getByLabelText("Search audit history").className).toContain("dt-control");
      expect(screen.getByLabelText("Audit history date range start").className).toContain("dt-control");
      expect(screen.getByLabelText("Audit history date range end").className).toContain("dt-control");
      expect(screen.getByLabelText("Sort order").className).toContain("dt-control");

      // ... and the Actor combobox now sits on the shared height class
      // instead of its own hard-coded h-10.5, which is what made it the
      // one visibly taller control in the row.
      const actor = screen.getByRole("combobox", { name: "Filter by actor" });
      expect(actor.className).toContain("dt-control-h");
      expect(actor.className).not.toContain("h-10.5");

      // Every caption uses the one label class, so baselines match (the
      // Actor caption previously hand-rolled its own `mb-1`).
      const labels = Array.from(container.querySelectorAll(".dt-control-label"));
      expect(labels.length).toBeGreaterThan(0);
      expect(labels.map((l) => l.textContent)).toContain("Actor");
    });

    it("changing a sub-tab and then the main tab settles instead of looping", async () => {
      // Regression: the tab -> URL and URL -> tab effects undid each other
      // forever once a sub-tab wrote its own parameter. Throws rather than
      // hanging the test run if that ever returns.
      const user = userEvent.setup();
      const original = window.history.replaceState.bind(window.history);
      let writes = 0;
      const spy = vi.spyOn(window.history, "replaceState").mockImplementation((...args) => {
        writes += 1;
        if (writes > 40) throw new Error("URL update loop");
        original(...args);
      });
      try {
        render(<AdminView />);
        await openTab(user, "Access & Relationships");
        await user.click(screen.getByRole("tab", { name: "Relationships" }));
        await openTab(user, /Team Assignments/);
        expect(await screen.findByRole("button", { name: "Add to team" })).toBeInTheDocument();
        expect(new URLSearchParams(window.location.search).get("tab")).toBe("team");
        expect(writes).toBeLessThan(15);
      } finally {
        spy.mockRestore();
      }
    });

    it("Relationships, Team Assignment and Preassignment controls use the shared control system", async () => {
      const user = userEvent.setup();
      vi.mocked(api.listAdminClients).mockResolvedValue([
        { id: "c1", name: "Acme Corp", is_active: true, is_internal_bench: false, classification: "external" },
      ]);
      render(<AdminView />);

      await openTab(user, "Access & Relationships");
      await user.click(screen.getByRole("tab", { name: "Relationships" }));
      // Grant is a real, control-height button - never a bare hyperlink.
      const grant = await screen.findByRole("button", { name: "Grant" });
      expect(grant.tagName).toBe("BUTTON");
      expect(grant.className).toContain("dt-btn");
      expect(screen.getByRole("combobox", { name: "Grant relationship: user" }).className).toContain(
        "dt-control-h",
      );

      await openTab(user, /Team Assignments/);
      expect((await screen.findByRole("button", { name: "Add to team" })).className).toContain("dt-btn");
      await user.click(screen.getByRole("tab", { name: "Preassignments" }));
      expect(screen.getByRole("button", { name: "Create" }).className).toContain("dt-btn");
      // The preassignment email field is a shared control, not a bare
      // `px-2 py-1` input a third shorter than the combobox beside it.
      expect(document.querySelector('input[type="email"]')?.className).toContain("dt-control");
    });

    it("opening Team Assignments directly (without visiting Access & Relationships first) populates the Preassignment Client field", async () => {
      // Regression test for the reported Production bug: the Client
      // dropdown must not depend on Access & Relationships having been
      // opened earlier in the session. This test never calls openTab for
      // Access & Relationships at all.
      const user = userEvent.setup();
      vi.mocked(api.listClientLookup).mockResolvedValue([
        { id: "c1", name: "Microsavvy", is_active: true },
      ]);
      render(<AdminView />);

      await openTab(user, /Team Assignments/);
      await user.click(screen.getByRole("tab", { name: "Preassignments" }));

      await waitFor(() => expect(api.listClientLookup).toHaveBeenCalled());
      // access.manage's own /admin/clients must never be called just to
      // populate this field - that would defeat the restricted-lookup fix.
      expect(api.listAdminClients).not.toHaveBeenCalled();

      const roleSelect = screen.getByRole("combobox", { name: "Intended role" });
      await user.selectOptions(roleSelect, "CLIENT_USER");

      const emailInput = document.querySelector('input[type="email"]') as HTMLInputElement;
      await user.type(emailInput, "andrew@example.com");

      // Mandatory for CLIENT_USER: Create stays disabled until a client is
      // actually selected, even though email is filled in and clients have
      // finished loading.
      const createButton = screen.getByRole("button", { name: "Create" });
      expect(createButton).toBeDisabled();

      const clientCombobox = await screen.findByRole("combobox", { name: "Preassignment: client" });
      await user.click(clientCombobox);
      await user.click(await screen.findByRole("option", { name: "Microsavvy" }));

      expect(createButton).not.toBeDisabled();
    });

    it("the Dashboard Content form groups its fields instead of one flat wrapping row", async () => {
      const user = userEvent.setup();
      render(<AdminView />);
      await openTab(user, "Dashboard Content");

      const form = await screen.findByTestId("announcement-form");
      expect(form.className).not.toContain("flex-wrap");
      expect(form.className).toContain("space-y-4");

      // (a) headline pair, (b) CTA pair, (c) image + alt, (d) scheduling,
      // (e) attachment + primary action - all still present after regrouping.
      expect(within(form).getByRole("textbox", { name: "Announcement title" })).toBeInTheDocument();
      expect(within(form).getByRole("textbox", { name: "Announcement subtitle" })).toBeInTheDocument();
      for (const label of [
        "CTA label",
        "CTA URL",
        "Image",
        "Image alt text",
        "Area",
        "Sort order",
        "Start date",
        "End date",
        "Attachment (PDF)",
      ]) {
        expect(within(form).getByText(label)).toBeInTheDocument();
      }

      // Create is the clear primary action, and a real submit button.
      const create = within(form).getByRole("button", { name: "Create" });
      expect(create).toHaveAttribute("type", "submit");
      expect(create.className).toContain("admin-primary-btn");
    });

    it("the Users table pages at 25 rows, reports a count, and resets to page 1 when the search changes", async () => {
      const user = userEvent.setup();
      vi.mocked(api.listAdminUsers).mockResolvedValue(makeUsers(60));
      render(<AdminView />);
      await openTab(user, "Access & Relationships");

      await waitFor(() => expect(screen.getByText(/60 users/)).toBeInTheDocument());
      expect(screen.getByText(/page 1 of 3/)).toBeInTheDocument();

      // Page 1 holds exactly the first 25.
      expect(screen.getByText("person01@example.com")).toBeInTheDocument();
      expect(screen.getByText("person25@example.com")).toBeInTheDocument();
      expect(screen.queryByText("person26@example.com")).not.toBeInTheDocument();

      // Page 2 slices correctly.
      await user.click(screen.getByRole("button", { name: "2" }));
      await waitFor(() => expect(screen.getByText("person26@example.com")).toBeInTheDocument());
      expect(screen.queryByText("person01@example.com")).not.toBeInTheDocument();
      expect(screen.getByText(/page 2 of 3/)).toBeInTheDocument();

      // Filtering while on page 2 must return to page 1, not strand the
      // admin on an out-of-range page that renders as "no results".
      await user.type(screen.getByLabelText("Search users"), "person3");
      // person30..person39 match; person03 does not (its email reads
      // "person03@"), which is exactly why this must land on page 1 - those
      // 10 rows only exist there.
      await waitFor(() => expect(screen.getByText(/10 users/)).toBeInTheDocument());
      expect(screen.getByText("person30@example.com")).toBeInTheDocument();
      // Exact phrase: the Entra sync status label also contains "matching".
      expect(screen.getByText(/matching “person3”/)).toBeInTheDocument();
      // 10 matches -> a single page, so the pager disappears entirely.
      expect(screen.queryByRole("navigation", { name: "Pagination" })).not.toBeInTheDocument();
    });

    it("each user row shows an initials avatar, and a broken photo falls back to those initials", async () => {
      const user = userEvent.setup();
      vi.mocked(api.listAdminUsers).mockResolvedValue([
        { ...mockUsers[0], display_name: "Ada Lovelace", email: "ada@example.com" },
        {
          id: "u9", email: "grace@example.com", display_name: "Grace Hopper",
          is_portal_admin: false, is_active: true, is_protected: false, roles: [],
          avatarUrl: "https://example.invalid/missing.png",
        },
      ]);
      render(<AdminView />);
      await openTab(user, "Access & Relationships");

      await waitFor(() => expect(screen.getByText("ada@example.com")).toBeInTheDocument());
      // No avatarUrl -> deterministic initials, no <img> at all.
      expect(screen.getByText("AL")).toBeInTheDocument();

      // With an avatarUrl the photo is attempted first ...
      const img = document.querySelector(
        'img[src="https://example.invalid/missing.png"]',
      ) as HTMLImageElement;
      expect(img).toBeTruthy();
      expect(screen.queryByText("GH")).not.toBeInTheDocument();

      // ... and onError swaps in the initials rather than leaving a
      // broken-image glyph in the row.
      fireEvent.error(img);
      await waitFor(() => expect(screen.getByText("GH")).toBeInTheDocument());
      expect(document.querySelector('img[src="https://example.invalid/missing.png"]')).toBeNull();
    });
  });

  describe("responsive admin navigation (no horizontal scroll)", () => {
    // A user with only 1-2 permitted Management areas (below "full admin",
    // which also gets Overview) - the sparsest realistic case for the
    // fixed-column-count nav grid.
    function setDelegate(permissions: string[], roles: string[] = []) {
      mockMeState.current = {
        me: {
          user_id: "u10", email: "delegate2@example.com", display_name: "Delegate 2", is_portal_admin: false,
          client_relationships: [], visible_client_count: 0, represented_client_count: 0,
          visible_employee_count: 0, client_scope_kind: "client", is_business_partner: false, viewing_as: null,
          roles, permissions,
        },
        loading: false,
        error: null,
      };
    }

    /** No node inside `root` may use an overflow-x-auto / white-space:nowrap
     *  horizontal-scroll pattern - the exact defect this nav was redesigned
     *  to remove (a single-row strip that scrolled at ordinary laptop
     *  widths once the sidebar + content padding ate into the usable
     *  width). Checked via both the Tailwind utility class name and the
     *  inline/computed style, so a regression can't sneak back in through
     *  either mechanism. */
    function assertNoHorizontalScroll(root: Element) {
      const all = [root, ...Array.from(root.querySelectorAll("*"))];
      for (const el of all) {
        // SVG elements expose `className` as an SVGAnimatedString, not a
        // plain string - normalize via the className attribute instead.
        const cls = el.getAttribute("class") ?? "";
        expect(cls).not.toMatch(/overflow-x-auto/);
        expect(cls).not.toMatch(/\bwhitespace-nowrap\b/);
        const style = (el as HTMLElement).style;
        expect(style.overflowX).not.toBe("auto");
        expect(style.overflowX).not.toBe("scroll");
        expect(style.whiteSpace).not.toBe("nowrap");
      }
    }

    it("the main category nav has no overflow-x-auto / whitespace-nowrap scroll pattern", async () => {
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
      assertNoHorizontalScroll(screen.getByRole("tablist", { name: "Admin categories" }));
    });

    it("the Audit History sub-nav has no overflow-x-auto / whitespace-nowrap scroll pattern", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(mockAuditPage([]));
      render(<AdminView />);
      const user = userEvent.setup();
      await selectCategory(user, "Audit Log");
      await waitFor(() => expect(screen.getByRole("tab", { name: "All Activity" })).toBeInTheDocument());
      assertNoHorizontalScroll(screen.getByRole("tablist", { name: "Audit history category" }));
    });

    it("renders every full-admin category as a real button tab with the correct roles/attributes", async () => {
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
      const tablist = screen.getByRole("tablist", { name: "Admin categories" });
      const tabs = within(tablist).getAllByRole("tab");
      // Overview, Access & Relationships, Team Assignments, Portal
      // Invitations, Impersonation, Dashboard Content, Client Documents
      // (v2.16.0), Merchandise Catalogue (v2.20.0), Merchandise Requests
      // (v2.17.0), Data Synchronization, Data Explorer, Audit Log - all 12
      // categories for a full Portal Administrator.
      expect(tabs).toHaveLength(12);
      // Exact visual/DOM/keyboard/screen-reader order (mgmt-ux-viewas item
      // 6) - this literal sequence is the contract, not just the count.
      expect(tabs.map((t) => t.getAttribute("aria-label"))).toEqual([
        "Overview",
        "Access & Relationships",
        "Team Assignments",
        "Portal Invitations",
        "Impersonation",
        "Dashboard Content",
        "Client Documents",
        "Merchandise Catalogue",
        "Merchandise Requests",
        "Data Synchronization",
        "Data Explorer",
        "Audit Log",
      ]);
      for (const tab of tabs) {
        expect(tab.tagName).toBe("BUTTON");
        expect(tab).toHaveAttribute("aria-selected");
        expect(tab).toHaveAttribute("aria-controls");
        expect(tab).toHaveAttribute("aria-label");
      }
    });

    it("a full label is always the accessible name, even for the categories with a shortened mobile label", async () => {
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
      // These three carry a shortened visible label at narrow widths
      // ("Access", "Content", "Data Sync") - the accessible name (driven
      // by an explicit aria-label, independent of viewport) must always
      // be the full category name.
      expect(screen.getByRole("tab", { name: "Access & Relationships" })).toBeInTheDocument();
      expect(screen.getByRole("tab", { name: "Dashboard Content" })).toBeInTheDocument();
      expect(screen.getByRole("tab", { name: "Data Synchronization" })).toBeInTheDocument();
    });

    it("a user with one permitted area gets Overview + that area as real tabs (no dropdown, no stretched/broken layout)", async () => {
      setDelegate(["dashboard_content.view"], ["portal_content_editor"]);
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Dashboard Content" })).toBeInTheDocument());
      const tablist = screen.getByRole("tablist", { name: "Admin categories" });
      // Overview (always, for any Management-permission holder) + Dashboard Content.
      expect(within(tablist).getAllByRole("tab")).toHaveLength(2);
      expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument();
      expect(screen.queryByRole("combobox", { name: /admin categories/i })).not.toBeInTheDocument();
      assertNoHorizontalScroll(tablist);
    });

    it("a user with two permitted areas gets Overview + both areas, landing on Overview", async () => {
      setDelegate(
        ["sync.view", "sync.run", "operational_audit.view"],
        ["portal_operations_manager"],
      );
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: /Data Synchronization/ })).toBeInTheDocument());
      const tablist = screen.getByRole("tablist", { name: "Admin categories" });
      const tabs = within(tablist).getAllByRole("tab");
      expect(tabs).toHaveLength(3); // Overview + Data Synchronization + Audit Log
      expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
      expect(screen.getByRole("tab", { name: /Data Synchronization/ })).toHaveAttribute("aria-selected", "false");
      assertNoHorizontalScroll(tablist);
    });

    it("arrow-key roving tabindex navigation still works across the redesigned nav grid", async () => {
      render(<AdminView />);
      await waitFor(() => expect(screen.getByRole("tab", { name: "Overview" })).toBeInTheDocument());
      const overviewTab = screen.getByRole("tab", { name: "Overview" });
      overviewTab.focus();
      expect(overviewTab).toHaveFocus();

      fireEvent.keyDown(overviewTab, { key: "ArrowRight" });
      const accessTab = screen.getByRole("tab", { name: "Access & Relationships" });
      expect(accessTab).toHaveFocus();
      expect(accessTab).toHaveAttribute("aria-selected", "true");
      expect(overviewTab).toHaveAttribute("tabindex", "-1");

      fireEvent.keyDown(accessTab, { key: "ArrowLeft" });
      expect(screen.getByRole("tab", { name: "Overview" })).toHaveFocus();

      fireEvent.keyDown(screen.getByRole("tab", { name: "Overview" }), { key: "End" });
      expect(screen.getByRole("tab", { name: "Audit Log" })).toHaveFocus();
      expect(screen.getByRole("tab", { name: "Audit Log" })).toHaveAttribute("aria-selected", "true");
    });

    it("clicking a category tab shows its panel and hides the others (panels stay mounted, not unmounted)", async () => {
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Data Synchronization");
      expect(document.getElementById("admin-sync")).not.toHaveAttribute("hidden");
      expect(document.getElementById("admin-overview")).toHaveAttribute("hidden");
      // Still present in the DOM (mounted), just hidden - editing state in
      // an inactive category's form must survive switching tabs.
      expect(document.getElementById("admin-overview")).toBeInTheDocument();
    });

    it("Audit History category switching and counts still work in the redesigned sub-nav", async () => {
      vi.mocked(api.listAuditTimeline).mockResolvedValue(
        mockAuditPage([], { category_counts: { users_access: 2, sync_operations: 4, dashboard_content: 0, sessions: 0 } }),
      );
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Audit Log");
      await waitFor(() => expect(screen.getByRole("tab", { name: "Users & Access (2)" })).toBeInTheDocument());
      expect(screen.getByRole("tab", { name: "Sync & Operations (4)" })).toBeInTheDocument();
      expect(screen.getByRole("tab", { name: "Dashboard Content (0)" })).toBeInTheDocument();

      await user.click(screen.getByRole("tab", { name: "Users & Access (2)" }));
      expect(screen.getByRole("tab", { name: "Users & Access (2)" })).toHaveAttribute("aria-selected", "true");
      await waitFor(() =>
        expect(api.listAuditTimeline).toHaveBeenLastCalledWith(
          expect.anything(),
          expect.objectContaining({ category: "users_access", page: 1 }),
        ),
      );
    });
  });

  describe("Portal Invitations tab order / visibility (environment-aware)", () => {
    // Root cause of the 3 stale failures here: a later feature
    // (portal_invitations.test_delivery -> the "Delivery Test" sub-tab,
    // see AdminView.tsx's canTestDelivery/invitationTabs) appends a 4th
    // sub-tab whenever the caller holds that permission. The outer
    // describe's beforeEach grants every Management permission
    // (ALL_PERMISSION_KEYS) to its mocked admin, so these environment-
    // order tests started seeing "Delivery Test" too, which they never
    // asserted. That tab is a real, intentional, separately-permissioned
    // feature - not a bug - so the fix is not to hide it, but to test the
    // CORE environment-driven order (Eligible Recipients / Delivery
    // Controls / Invitations & History) against a persona that does NOT
    // hold test_delivery, matching what most real non-test_delivery-
    // permissioned admins actually see, and to verify the Delivery Test
    // tab's own appended-last behaviour in its own dedicated tests below -
    // never corrupting the primary order assertion.
    function setMeWithoutTestDelivery() {
      mockMeState.current = {
        me: {
          user_id: "u1", email: "admin@example.com", display_name: "Admin", is_portal_admin: true,
          client_relationships: [], visible_client_count: 0, represented_client_count: 0,
          visible_employee_count: 0, client_scope_kind: "all", is_business_partner: false, viewing_as: null,
          roles: ["portal_administrator"],
          permissions: ALL_PERMISSION_KEYS.filter((k) => k !== "portal_invitations.test_delivery"),
        },
        loading: false,
        error: null,
      };
    }

    function invHealth(env: string, policy: string) {
      return {
        transport: env === "prod" ? "graph" : "null",
        sends_email: env === "prod",
        environment: env,
        invitation_policy: policy,
        delivery_enabled: env === "prod",
        delivery_label: env === "prod" ? "Production — Live client delivery enabled" : `${env} disabled`,
      };
    }

    function invNav() {
      return screen.getByRole("navigation", { name: "Portal Invitation sections" });
    }

    it("Dev: Eligible Recipients, Delivery Controls, Invitations & History, in that order", async () => {
      setMeWithoutTestDelivery();
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("azure-dev", "internal_allowlist"));
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Portal Invitations");
      await waitFor(() =>
        expect(within(invNav()).getAllByRole("tab").map((b) => b.getAttribute("aria-label"))).toEqual([
          "Eligible Recipients",
          "Delivery Controls",
          "Invitations & History",
        ]),
      );
    });

    it("UAT: same non-production tab order as Dev", async () => {
      setMeWithoutTestDelivery();
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("uat", "internal_allowlist"));
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Portal Invitations");
      await waitFor(() =>
        expect(within(invNav()).getAllByRole("tab").map((b) => b.getAttribute("aria-label"))).toEqual([
          "Eligible Recipients",
          "Delivery Controls",
          "Invitations & History",
        ]),
      );
    });

    it("Production: only Eligible Recipients and Invitations & History - Delivery Controls is hidden", async () => {
      setMeWithoutTestDelivery();
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("prod", "production"));
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Portal Invitations");
      await waitFor(() =>
        expect(within(invNav()).getAllByRole("tab").map((b) => b.getAttribute("aria-label"))).toEqual([
          "Eligible Recipients",
          "Invitations & History",
        ]),
      );
      expect(screen.queryByRole("tab", { name: "Delivery Controls" })).not.toBeInTheDocument();
      // the layout grid genuinely reflects two columns, not three with a gap
      expect(invNav()).toHaveAttribute("style", expect.stringContaining("repeat(2"));
    });

    it("Dev: a caller holding portal_invitations.test_delivery additionally sees Delivery Test, appended last", async () => {
      // Deliberately uses the OUTER beforeEach's default me (which already
      // holds every Management permission, including test_delivery) - this
      // is the dedicated test for that 4th tab, kept separate from the
      // three core-order tests above so neither corrupts the other.
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("azure-dev", "internal_allowlist"));
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Portal Invitations");
      await waitFor(() =>
        expect(within(invNav()).getAllByRole("tab").map((b) => b.getAttribute("aria-label"))).toEqual([
          "Eligible Recipients",
          "Delivery Controls",
          "Invitations & History",
          "Delivery Test",
        ]),
      );
    });

    it("Production: a caller holding portal_invitations.test_delivery sees Delivery Test appended after the two production-visible tabs", async () => {
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("prod", "production"));
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Portal Invitations");
      await waitFor(() =>
        expect(within(invNav()).getAllByRole("tab").map((b) => b.getAttribute("aria-label"))).toEqual([
          "Eligible Recipients",
          "Invitations & History",
          "Delivery Test",
        ]),
      );
      // Delivery Controls is still never shown in Production, test_delivery
      // permission or not - that gate is purely environment-driven.
      expect(screen.queryByRole("tab", { name: "Delivery Controls" })).not.toBeInTheDocument();
    });

    it("without portal_invitations.test_delivery, Delivery Test never appears in any environment", async () => {
      setMeWithoutTestDelivery();
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("prod", "production"));
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Portal Invitations");
      await waitFor(() => expect(invNav()).toBeInTheDocument());
      expect(screen.queryByRole("tab", { name: "Delivery Test" })).not.toBeInTheDocument();
    });

    it("Production direct navigation to ?invtab=controls safely redirects to Eligible Recipients", async () => {
      window.history.replaceState(null, "", "/?tab=invitations&invtab=controls");
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("prod", "production"));
      render(<AdminView />);
      // the trusted backend answer (prod) arrives asynchronously and snaps
      // the sub-tab back before Delivery Controls could ever render
      await waitFor(() =>
        expect(document.getElementById("admin-invitation-candidates")).not.toHaveAttribute("hidden"),
      );
      expect(screen.queryByText("Invitation Delivery Controls")).not.toBeInTheDocument();
      await waitFor(() => expect(window.location.search).toContain("invtab=eligible"));
    });

    it("Dev/UAT: an eligible recipient not yet approved for delivery shows guidance and an Open Delivery Controls action", async () => {
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("azure-dev", "internal_allowlist"));
      vi.mocked(api.getInvitationDeliveryControls).mockResolvedValue({
        environment: "azure-dev", environment_label: "Development disabled", policy: "internal_allowlist",
        is_production: false, is_non_production: true, corporate_domain_required: false,
        internal_domain: "dijitalteam.com", delivery_enabled: false, delivery_label: "Development disabled",
        entries: [], // nobody approved yet
      });
      vi.mocked(api.listInvitationCandidates).mockResolvedValue([
        {
          email: "new.hire@dijitalteam.com", display_name: "New Hire", has_logged_in: false,
          roles: ["CLIENT_MANAGER"], target_user_id: null, entra_object_id: null, entra_tenant_id: null,
          entra_match: "none", entra_external_state: null, invitation_state: "", welcome_state: "not_submitted",
          first_login_state: "pending", client_labels: [],
        },
      ]);
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Portal Invitations");
      await waitFor(() => expect(screen.getByText("new.hire@dijitalteam.com")).toBeInTheDocument());
      expect(screen.getByText(/Not yet approved for delivery/)).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: "Open Delivery Controls" }));
      await waitFor(() => expect(screen.getByText("Invitation Delivery Controls")).toBeInTheDocument());
    });

    it("keyboard: Enter on a focused sub-tab activates it", async () => {
      vi.mocked(api.getMailHealth).mockResolvedValue(invHealth("azure-dev", "internal_allowlist"));
      const user = userEvent.setup();
      render(<AdminView />);
      await selectCategory(user, "Portal Invitations");
      const controlsTab = await screen.findByRole("tab", { name: "Delivery Controls" });
      controlsTab.focus();
      await user.keyboard("{Enter}");
      expect(controlsTab).toHaveAttribute("aria-selected", "true");
      await waitFor(() => expect(screen.getByText("Invitation Delivery Controls")).toBeInTheDocument());
    });
  });
});
