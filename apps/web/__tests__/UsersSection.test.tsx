import type { ComponentProps } from "react";

import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { UsersSection } from "@/components/admin/UsersSection";
import { api, type AdminUser } from "@/lib/api";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      listAdminUsersPaged: vi.fn(),
      getAdminUserDetail: vi.fn(),
      patchUserActive: vi.fn(),
      setUserRoles: vi.fn(),
      setUserPortalAdmin: vi.fn(),
      getAdminUserRoles: vi.fn(),
      getPermissionCatalogue: vi.fn(),
      getEffectiveAccess: vi.fn(),
    },
  };
});

function au(over: Partial<AdminUser> = {}): AdminUser {
  const roles = over.roles ?? [];
  return {
    id: "u2", email: "cara@example.com", display_name: "Cara Client",
    is_active: true, is_protected: false, direct_permission_keys: [],
    access_basis: ["baseline"],
    ...over,
    roles,
    is_portal_admin: over.is_portal_admin ?? roles.includes("portal_administrator"),
  };
}
function detail(over: Partial<AdminUser> = {}) {
  return { ...au(over), entra_object_id: "", relationships: [], derived_grants: [], suppressions: [] } as never;
}

const HEADERS = { Authorization: "Bearer x" };
const ME = { user_id: "admin", roles: ["portal_administrator"] } as never;

const USERS: AdminUser[] = [
  {
    id: "u1", email: "ada@example.com", display_name: "Ada Admin", is_portal_admin: true,
    is_active: true, is_protected: false, roles: ["portal_administrator"],
    direct_permission_keys: [], access_basis: ["baseline", "portal_admin_flag", "role:portal_administrator"],
  },
  {
    id: "u2", email: "cara@example.com", display_name: "Cara Client", is_portal_admin: false,
    is_active: true, is_protected: false, roles: [],
    direct_permission_keys: [], access_basis: ["baseline", "client_manager", "portal_relationship"],
  },
];

function pagedFrom(items: AdminUser[]) {
  return { items, totalCount: items.length, totalPages: 1, page: 1, nextCursor: null };
}

beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState(null, "", "/");
  vi.mocked(api.listAdminUsersPaged).mockImplementation(async (_a, opts) => {
    let items = USERS;
    if (opts.q) items = items.filter((u) => `${u.email} ${u.display_name}`.toLowerCase().includes(opts.q!.toLowerCase()));
    if (opts.role) items = items.filter((u) => (u.roles ?? []).includes(opts.role!));
    if (opts.accessBasis?.length) items = items.filter((u) => (u.access_basis ?? []).some((b) => opts.accessBasis!.includes(b)));
    return pagedFrom(items);
  });
  vi.mocked(api.getPermissionCatalogue).mockResolvedValue({ permissions: [], roles: {} } as never);
});

function renderSection(over: Partial<ComponentProps<typeof UsersSection>> = {}) {
  const props = {
    hidden: false,
    headers: HEADERS,
    me: ME,
    users: USERS,
    setUsers: vi.fn(),
    bumpOverview: vi.fn(),
    refetchMe: vi.fn(),
    onError: vi.fn(),
    ...over,
  } as ComponentProps<typeof UsersSection>;
  return { ...render(<UsersSection {...props} />), props };
}

/** Open Cara's role editor, toggle "Organisation-wide Viewer", click Save. */
async function saveOrgWideViewerForCara(user: ReturnType<typeof userEvent.setup>) {
  await waitFor(() => expect(screen.getByText("cara@example.com")).toBeInTheDocument());
  const row = screen.getByText("cara@example.com").closest("tr")!;
  await user.click(within(row).getByRole("button", { name: "Manage roles" }));
  await user.click(screen.getByRole("checkbox", { name: /Organisation-wide Viewer/ }));
  await user.click(screen.getByRole("button", { name: "Save roles" }));
}

describe("UsersSection (server-driven table)", () => {
  it("renders the Access basis column with plain-English chips", async () => {
    renderSection();
    await waitFor(() => expect(screen.getByText("ada@example.com")).toBeInTheDocument());
    expect(screen.getByRole("columnheader", { name: "Access basis" })).toBeInTheDocument();
    const adaRow = screen.getByText("ada@example.com").closest("tr")!;
    // "portal_admin_flag" -> readable label; "baseline" suppressed when other chips exist
    expect(within(adaRow).getByText("Portal Admin (legacy flag)")).toBeInTheDocument();
    expect(within(adaRow).queryByText("Portal User")).not.toBeInTheDocument();
  });

  it("sends the column-sort params to the server when a header is clicked", async () => {
    const user = userEvent.setup();
    renderSection();
    await waitFor(() => expect(screen.getByText("ada@example.com")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /Name/ }));
    await waitFor(() =>
      expect(api.listAdminUsersPaged).toHaveBeenCalledWith(
        HEADERS,
        expect.objectContaining({ sort: "display_name", dir: "asc" }),
      ),
    );
  });

  it("passes the access-basis filter to the server", async () => {
    renderSection();
    await waitFor(() => expect(screen.getByText("ada@example.com")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Access basis"), { target: { value: "client_manager" } });
    await waitFor(() =>
      expect(api.listAdminUsersPaged).toHaveBeenLastCalledWith(
        HEADERS,
        expect.objectContaining({ accessBasis: ["client_manager"] }),
      ),
    );
    await waitFor(() => expect(screen.queryByText("ada@example.com")).not.toBeInTheDocument());
    expect(screen.getByText("cara@example.com")).toBeInTheDocument();
  });

  it("debounced search filters server-side and resets to page 1", async () => {
    renderSection();
    await waitFor(() => expect(screen.getByText("ada@example.com")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Search users"), { target: { value: "cara" } });
    await waitFor(() =>
      expect(api.listAdminUsersPaged).toHaveBeenLastCalledWith(
        HEADERS,
        expect.objectContaining({ q: "cara", page: 1 }),
      ),
    );
    await waitFor(() => expect(screen.queryByText("ada@example.com")).not.toBeInTheDocument());
  });

  it("does not fetch while hidden", async () => {
    renderSection({ hidden: true });
    // give the debounce + effects a tick
    await new Promise((r) => setTimeout(r, 50));
    expect(api.listAdminUsersPaged).not.toHaveBeenCalled();
  });
});

describe("UsersSection - role save + reconciliation (Issue 1)", () => {
  it("applies the authoritative response and reconciles in ONE detail read when it already matches", async () => {
    const user = userEvent.setup();
    const setUsers = vi.fn();
    vi.mocked(api.setUserRoles).mockResolvedValue(
      au({ roles: ["org_wide_viewer"], access_basis: ["baseline", "direct_grant"] }),
    );
    vi.mocked(api.getAdminUserDetail).mockResolvedValue(
      detail({ roles: ["org_wide_viewer"], access_basis: ["baseline", "direct_grant"] }),
    );

    renderSection({ setUsers });
    await saveOrgWideViewerForCara(user);

    // row shows the new role (Assigned roles) + the new access-basis chip,
    // both applied in place from the authoritative response
    await waitFor(() => {
      const row = screen.getByText("cara@example.com").closest("tr")!;
      expect(within(row).getByText("Organisation-wide Viewer")).toBeInTheDocument();
      expect(within(row).getByText("Direct grant")).toBeInTheDocument();
      expect(within(row).queryByText("Client Manager")).not.toBeInTheDocument(); // old chip gone
    });
    // exactly one targeted reconcile read; the list was never refetched by it
    await waitFor(() => expect(api.getAdminUserDetail).toHaveBeenCalledTimes(1));
    expect(api.getAdminUserDetail).toHaveBeenCalledWith(HEADERS, "u2", expect.objectContaining({ signal: expect.anything() }));
  });

  it("a retained non-assignable role does not make reconciliation loop forever", async () => {
    const user = userEvent.setup();
    vi.mocked(api.setUserRoles).mockResolvedValue(au({ roles: ["org_wide_viewer"] }));
    // server also reports a baseline/system role that is not in ASSIGNABLE_ROLE_KEYS
    vi.mocked(api.getAdminUserDetail).mockResolvedValue(detail({ roles: ["org_wide_viewer", "portal_user"] }));

    renderSection();
    await saveOrgWideViewerForCara(user);

    await waitFor(() => expect(screen.queryByText("Refreshing access…")).not.toBeInTheDocument(), {
      timeout: 3000,
    });
    expect(api.getAdminUserDetail).toHaveBeenCalledTimes(1); // matched on the projection, no retries
  });

  it("shows the pale 'Refreshing access…' status until a delayed read confirms", async () => {
    const user = userEvent.setup();
    vi.mocked(api.setUserRoles).mockResolvedValue(au({ roles: ["org_wide_viewer"] }));
    vi.mocked(api.getAdminUserDetail)
      .mockResolvedValueOnce(detail({ roles: [] })) // still stale
      .mockResolvedValue(detail({ roles: ["org_wide_viewer"] })); // then consistent

    renderSection();
    await saveOrgWideViewerForCara(user);

    const pale = await screen.findByText("Refreshing access…");
    expect(pale.closest("[role='status']")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("Refreshing access…")).not.toBeInTheDocument(), {
      timeout: 3000,
    });
    expect(vi.mocked(api.getAdminUserDetail).mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(vi.mocked(api.getAdminUserDetail).mock.calls.length).toBeLessThanOrEqual(5); // 1 + <=4
  });

  it("surfaces a 'Retry refresh' notice when reconciliation never confirms, and Retry re-runs it", async () => {
    const user = userEvent.setup();
    vi.mocked(api.setUserRoles).mockResolvedValue(au({ roles: ["org_wide_viewer"] }));
    vi.mocked(api.getAdminUserDetail).mockResolvedValue(detail({ roles: [] })); // always stale

    renderSection();
    await saveOrgWideViewerForCara(user);

    const retry = await screen.findByRole("button", { name: "Retry refresh" }, { timeout: 6000 });
    expect(screen.getByText(/Couldn.t confirm the update/)).toBeInTheDocument();
    const before = vi.mocked(api.getAdminUserDetail).mock.calls.length;
    await user.click(retry);
    await waitFor(() =>
      expect(vi.mocked(api.getAdminUserDetail).mock.calls.length).toBeGreaterThan(before),
    );
    // the row still shows the best-known (authoritative) role throughout
    const row = screen.getByText("cara@example.com").closest("tr")!;
    expect(within(row).getByText("Organisation-wide Viewer")).toBeInTheDocument();
  }, 15000);

  it("closing the editor does not cancel reconciliation - the pale status stays on the row", async () => {
    const user = userEvent.setup();
    vi.mocked(api.setUserRoles).mockResolvedValue(au({ roles: ["org_wide_viewer"] }));
    vi.mocked(api.getAdminUserDetail).mockResolvedValue(detail({ roles: [] })); // keep it running

    renderSection();
    await saveOrgWideViewerForCara(user);

    // editor closed on success (its checkbox is gone)...
    await waitFor(() =>
      expect(screen.queryByRole("checkbox", { name: /Organisation-wide Viewer/ })).not.toBeInTheDocument(),
    );
    // ...but the row-level reconcile status is still there
    expect(screen.getByText("Refreshing access…")).toBeInTheDocument();
  });

  it("editing another user does NOT refresh /me", async () => {
    const user = userEvent.setup();
    vi.mocked(api.setUserRoles).mockResolvedValue(au({ roles: ["org_wide_viewer"] }));
    vi.mocked(api.getAdminUserDetail).mockResolvedValue(detail({ roles: ["org_wide_viewer"] }));

    const { props } = renderSection({ me: { user_id: "someone-else", roles: ["portal_administrator"] } as never });
    await saveOrgWideViewerForCara(user);
    await waitFor(() => expect(api.setUserRoles).toHaveBeenCalled());
    await waitFor(() => expect(api.getAdminUserDetail).toHaveBeenCalled());
    expect(props.refetchMe).not.toHaveBeenCalled();
  });

  it("editing the current administrator's own row refreshes /me", async () => {
    const user = userEvent.setup();
    vi.mocked(api.setUserRoles).mockResolvedValue(au({ roles: ["org_wide_viewer"] }));
    vi.mocked(api.getAdminUserDetail).mockResolvedValue(detail({ roles: ["org_wide_viewer"] }));

    // the signed-in admin IS Cara (u2) for this test
    const { props } = renderSection({ me: { user_id: "u2", roles: ["portal_administrator"] } as never });
    await saveOrgWideViewerForCara(user);
    await waitFor(() => expect(props.refetchMe).toHaveBeenCalled());
  });

  it("a save never re-issues a list fetch with mutated query params (no broad refetch)", async () => {
    const user = userEvent.setup();
    vi.mocked(api.setUserRoles).mockResolvedValue(au({ roles: ["org_wide_viewer"] }));
    vi.mocked(api.getAdminUserDetail).mockResolvedValue(detail({ roles: ["org_wide_viewer"] }));

    renderSection();
    await saveOrgWideViewerForCara(user);
    await waitFor(() => expect(api.setUserRoles).toHaveBeenCalled());
    await waitFor(() => expect(api.getAdminUserDetail).toHaveBeenCalled());

    // Every list fetch this component made used the default query - the save +
    // reconcile never touched q / sort / page.
    for (const call of vi.mocked(api.listAdminUsersPaged).mock.calls) {
      expect(call[1]).toMatchObject({ page: 1 });
      expect(call[1].q).toBeFalsy();
      expect(call[1].sort ?? "email").toBe("email");
    }
  });
});
