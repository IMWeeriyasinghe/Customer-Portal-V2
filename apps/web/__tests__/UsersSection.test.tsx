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
      getAdminUserRoles: vi.fn(),
      getPermissionCatalogue: vi.fn(),
      getEffectiveAccess: vi.fn(),
    },
  };
});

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

function renderSection() {
  return render(
    <UsersSection
      hidden={false}
      headers={HEADERS}
      me={ME}
      users={USERS}
      setUsers={vi.fn()}
      bumpOverview={vi.fn()}
      refetchMe={vi.fn()}
      onError={vi.fn()}
    />,
  );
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
    render(
      <UsersSection
        hidden
        headers={HEADERS}
        me={ME}
        users={USERS}
        setUsers={vi.fn()}
        bumpOverview={vi.fn()}
        refetchMe={vi.fn()}
        onError={vi.fn()}
      />,
    );
    // give the debounce + effects a tick
    await new Promise((r) => setTimeout(r, 50));
    expect(api.listAdminUsersPaged).not.toHaveBeenCalled();
  });
});
