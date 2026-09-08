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
    const promptSpy = vi.spyOn(window, "prompt").mockReturnValue("on-call cover");

    render(<EffectiveAccessPanel headers={HEADERS} users={USERS} canManage />);

    fireEvent.click(screen.getByRole("button", { name: /Effective access/i }));
    await waitFor(() => expect(api.getPermissionCatalogue).toHaveBeenCalled());

    // only active users are offered
    expect(screen.queryByText("Ivan Inactive")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("Vera Viewer"));
    await waitFor(() => expect(screen.getByText(/Roles: org_wide_viewer/)).toBeInTheDocument());

    // baseline (non-grantable) key is not shown as a card
    expect(screen.queryByText("staff.view")).not.toBeInTheDocument();

    const toggle = screen.getByLabelText("Grant impersonation.use");
    fireEvent.click(toggle);
    await waitFor(() =>
      expect(api.grantUserPermission).toHaveBeenCalledWith(HEADERS, "u1", "impersonation.use", "on-call cover"),
    );
    await waitFor(() => expect(screen.getByLabelText("Remove impersonation.use")).toBeChecked());
    expect(screen.getByText(/Reason: on-call cover/)).toBeInTheDocument();
    promptSpy.mockRestore();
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
});
