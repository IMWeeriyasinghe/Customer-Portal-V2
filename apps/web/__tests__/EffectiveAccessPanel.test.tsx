import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EffectiveAccessPanel } from "@/components/admin/EffectiveAccessPanel";
import { api, type EffectiveAccess } from "@/lib/api";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      getPermissionCatalogue: vi.fn(),
      getEffectiveAccess: vi.fn(),
      grantUserPermission: vi.fn(),
      revokeUserPermission: vi.fn(),
    },
  };
});

const HEADERS = { Authorization: "Bearer x" };
const USERS = [
  { id: "u1", email: "viewer@example.com", display_name: "Vera Viewer", is_active: true },
  { id: "u2", email: "inactive@example.com", display_name: "Ivan Inactive", is_active: false },
];

const CATALOGUE = {
  permissions: [
    { key: "impersonation.use", description: "Start/stop View-As", granted_by_roles: [], directly_grantable: true },
    { key: "sync.view", description: "View sync history", granted_by_roles: ["portal_operations_manager"], directly_grantable: true },
    { key: "staff.view", description: "baseline", granted_by_roles: [], directly_grantable: false },
  ],
  roles: { portal_administrator: "Portal Administrator" },
};

const ACCESS_BASE: EffectiveAccess = {
  user_id: "u1",
  email: "viewer@example.com",
  display_name: "Vera Viewer",
  is_portal_admin: false,
  roles: ["org_wide_viewer"],
  role_permissions: [],
  direct_permissions: [],
  direct_grants: [],
  effective_permissions: ["dashboard.view", "staff.view"],
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.getPermissionCatalogue).mockResolvedValue(CATALOGUE);
  vi.mocked(api.getEffectiveAccess).mockResolvedValue(ACCESS_BASE);
});

describe("EffectiveAccessPanel", () => {
  it("renders nothing when the caller cannot manage", () => {
    const { container } = render(
      <EffectiveAccessPanel headers={HEADERS} users={USERS} canManage={false} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("loads the catalogue and a selected user's effective access, then grants a permission", async () => {
    vi.mocked(api.grantUserPermission).mockResolvedValue({
      ...ACCESS_BASE,
      direct_permissions: ["impersonation.use"],
      direct_grants: [
        {
          permission_key: "impersonation.use",
          granted_by_label: "Admin",
          granted_at: "2026-09-08T00:00:00Z",
          reason: "on-call cover",
          revoked_at: null,
          revoked_by_label: null,
        },
      ],
      effective_permissions: ["dashboard.view", "staff.view", "impersonation.use"],
    });
    render(<EffectiveAccessPanel headers={HEADERS} users={USERS} canManage />);

    fireEvent.click(screen.getByRole("button", { name: /Effective access/i }));
    await waitFor(() => expect(api.getPermissionCatalogue).toHaveBeenCalled());

    // only active users are offered
    expect(screen.queryByText("Ivan Inactive")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("Vera Viewer"));
    await waitFor(() => expect(screen.getByText(/Roles: org_wide_viewer/)).toBeInTheDocument());

    // Uniform catalogue fix: a non-grantable key still renders as a card
    // rather than disappearing - the catalogue shape must never vary per
    // user. (ACCESS_BASE's effective_permissions already includes
    // staff.view, so its control reads "Remove" here - what matters is
    // that it is disabled, since there's no direct grant backing it.)
    expect(screen.getByText("staff.view")).toBeInTheDocument();
    expect(screen.getByLabelText("Remove staff.view")).toBeDisabled();

    // toggling opens an inline reason field (no window.prompt) + a preview
    fireEvent.click(screen.getByLabelText("Grant impersonation.use"));
    expect(screen.getByText(/will be able to/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Reason for granting impersonation.use"), {
      target: { value: "on-call cover" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Grant" }));
    await waitFor(() =>
      expect(api.grantUserPermission).toHaveBeenCalledWith(HEADERS, "u1", "impersonation.use", "on-call cover"),
    );
    await waitFor(() => expect(screen.getByLabelText("Remove impersonation.use")).toBeChecked());
    expect(screen.getByText(/Reason: on-call cover/)).toBeInTheDocument();
  });

  it("locks a role-inherited capability", async () => {
    vi.mocked(api.getEffectiveAccess).mockResolvedValue({
      ...ACCESS_BASE,
      roles: ["portal_operations_manager"],
      role_permissions: ["sync.view"],
      effective_permissions: ["dashboard.view", "staff.view", "sync.view"],
    });
    render(<EffectiveAccessPanel headers={HEADERS} users={USERS} canManage />);
    fireEvent.click(screen.getByRole("button", { name: /Effective access/i }));
    await waitFor(() => expect(api.getPermissionCatalogue).toHaveBeenCalled());
    fireEvent.click(screen.getByText("Vera Viewer"));
    await waitFor(() => expect(screen.getByText(/via portal_operations_manager/)).toBeInTheDocument());
    expect(screen.getByLabelText("Remove sync.view")).toBeDisabled();
  });

  it("groups capabilities by Management area and shows what each area unlocks", async () => {
    render(<EffectiveAccessPanel headers={HEADERS} users={USERS} canManage />);
    fireEvent.click(screen.getByRole("button", { name: /Effective access/i }));
    await waitFor(() => expect(api.getPermissionCatalogue).toHaveBeenCalled());
    fireEvent.click(screen.getByText("Vera Viewer"));
    await waitFor(() => expect(screen.getByText("Impersonation")).toBeInTheDocument());
    expect(screen.getByText("Data Synchronization")).toBeInTheDocument();
    expect(screen.getByText(/Unlocks: view the portal as another user/)).toBeInTheDocument();
    // plain-English name + the raw key both shown
    expect(screen.getByText("Start/stop View-As")).toBeInTheDocument();
  });

  it("renders who granted a direct permission, when, and why", async () => {
    vi.mocked(api.getEffectiveAccess).mockResolvedValue({
      ...ACCESS_BASE,
      direct_permissions: ["impersonation.use"],
      direct_grants: [
        {
          permission_key: "impersonation.use",
          granted_by_label: "Priya Admin",
          granted_at: "2026-08-01T00:00:00Z",
          reason: "incident #42",
          revoked_at: null,
          revoked_by_label: null,
        },
      ],
      effective_permissions: ["dashboard.view", "staff.view", "impersonation.use"],
    });
    render(<EffectiveAccessPanel headers={HEADERS} users={USERS} canManage />);
    fireEvent.click(screen.getByRole("button", { name: /Effective access/i }));
    await waitFor(() => expect(api.getPermissionCatalogue).toHaveBeenCalled());
    fireEvent.click(screen.getByText("Vera Viewer"));
    await waitFor(() => expect(screen.getByText(/Granted by Priya Admin on/)).toBeInTheDocument());
    expect(screen.getByText(/Reason: incident #42/)).toBeInTheDocument();
    expect(screen.getAllByText("Direct grant").length).toBeGreaterThan(0);
  });

  it("revoking a direct grant asks for inline confirmation (no window.confirm)", async () => {
    const confirmSpy = vi.spyOn(window, "confirm");
    vi.mocked(api.getEffectiveAccess).mockResolvedValue({
      ...ACCESS_BASE,
      direct_permissions: ["impersonation.use"],
      direct_grants: [
        {
          permission_key: "impersonation.use",
          granted_by_label: "Admin",
          granted_at: "2026-08-01T00:00:00Z",
          reason: "cover",
          revoked_at: null,
          revoked_by_label: null,
        },
      ],
      effective_permissions: ["dashboard.view", "staff.view", "impersonation.use"],
    });
    vi.mocked(api.revokeUserPermission).mockResolvedValue({ ...ACCESS_BASE });
    render(<EffectiveAccessPanel headers={HEADERS} users={USERS} canManage />);
    fireEvent.click(screen.getByRole("button", { name: /Effective access/i }));
    await waitFor(() => expect(api.getPermissionCatalogue).toHaveBeenCalled());
    fireEvent.click(screen.getByText("Vera Viewer"));
    await waitFor(() => expect(screen.getByLabelText("Remove impersonation.use")).toBeInTheDocument());

    fireEvent.click(screen.getByLabelText("Remove impersonation.use"));
    fireEvent.click(screen.getByRole("button", { name: "Remove grant" }));
    await waitFor(() => expect(api.revokeUserPermission).toHaveBeenCalledWith(HEADERS, "u1", "impersonation.use"));
    expect(confirmSpy).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  describe("uniform legacy permission catalogue", () => {
    const CATALOGUE_WITH_LEGACY = {
      permissions: [
        ...CATALOGUE.permissions,
        {
          key: "team_assignments.manage",
          description: "Manage team-scoped manager/employee assignments.",
          granted_by_roles: [],
          directly_grantable: false,
        },
      ],
      roles: { portal_administrator: "Portal Administrator" },
    };

    it("shows the legacy card, disabled, for a user who never held it", async () => {
      vi.mocked(api.getPermissionCatalogue).mockResolvedValue(CATALOGUE_WITH_LEGACY);
      render(<EffectiveAccessPanel headers={HEADERS} users={USERS} canManage />);
      fireEvent.click(screen.getByRole("button", { name: /Effective access/i }));
      await waitFor(() => expect(api.getPermissionCatalogue).toHaveBeenCalled());
      fireEvent.click(screen.getByText("Vera Viewer"));
      await waitFor(() => expect(screen.getByText("team_assignments.manage")).toBeInTheDocument());

      expect(screen.getByText("Legacy · not newly grantable")).toBeInTheDocument();
      expect(screen.getByText("Not historically held")).toBeInTheDocument();
      expect(screen.getByLabelText("Grant team_assignments.manage")).toBeDisabled();
      // Replacement permissions are surfaced so the admin knows what to grant instead.
      expect(screen.getByText("team_assignments.manage_assignments")).toBeInTheDocument();
    });

    it("shows the legacy card as held + revocable for a user who historically holds it", async () => {
      vi.mocked(api.getPermissionCatalogue).mockResolvedValue(CATALOGUE_WITH_LEGACY);
      vi.mocked(api.getEffectiveAccess).mockResolvedValue({
        ...ACCESS_BASE,
        direct_permissions: ["team_assignments.manage"],
        direct_grants: [
          {
            permission_key: "team_assignments.manage",
            granted_by_label: null,
            granted_at: "2026-09-01T00:00:00Z",
            reason: "Automatic migration: translated from legacy team_assignments.manage grant (v2.10.0)",
            revoked_at: null,
            revoked_by_label: null,
          },
        ],
        effective_permissions: ["dashboard.view", "staff.view", "team_assignments.manage"],
      });
      render(<EffectiveAccessPanel headers={HEADERS} users={USERS} canManage />);
      fireEvent.click(screen.getByRole("button", { name: /Effective access/i }));
      await waitFor(() => expect(api.getPermissionCatalogue).toHaveBeenCalled());
      fireEvent.click(screen.getByText("Vera Viewer"));
      await waitFor(() => expect(screen.getByText("Legacy · not newly grantable")).toBeInTheDocument());

      expect(screen.queryByText("Not historically held")).not.toBeInTheDocument();
      expect(screen.getByLabelText("Remove team_assignments.manage")).toBeChecked();
      expect(screen.getByLabelText("Remove team_assignments.manage")).not.toBeDisabled();

      // Still revocable through the normal flow.
      fireEvent.click(screen.getByLabelText("Remove team_assignments.manage"));
      expect(screen.getByRole("button", { name: "Remove grant" })).toBeInTheDocument();
    });
  });
});
