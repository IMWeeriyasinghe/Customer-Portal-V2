import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const mockSignOut = vi.fn();
let mockPathname = "/";
let mockMode: "msal" | "dev" | "unauthenticated" = "dev";
let mockIsAdmin = true;
// null => derive from mockIsAdmin (default); otherwise use this exact list.
let mockPermissionsOverride: string[] | null = null;

vi.mock("next/navigation", () => ({
  usePathname: () => mockPathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

vi.mock("@/lib/whatsNew/useWhatsNew", () => ({
  useWhatsNew: () => ({ unreadCount: 0, readOnly: false, acknowledge: vi.fn() }),
}));

vi.mock("@/lib/tours/TourRuntimeContext", () => ({
  TourRuntimeProvider: (props: { children: unknown }) => props.children,
  useTourRuntime: () => ({ eligibleTours: [], hasBadge: false, activeTour: null, replay: vi.fn() }),
}));

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({
    headers: { Authorization: "Bearer fake" },
    loading: false,
    mode: mockMode,
    error: null,
    devAuthAvailable: true,
    devEmail: "admin@example.com",
    selectDevIdentity: vi.fn(),
    entraConfigured: true,
    signOut: mockSignOut,
  }),
}));

vi.mock("@/lib/MeContext", () => ({
  useMe: () => ({
    me: {
      user_id: "u1",
      email: "admin@example.com",
      display_name: "Admin Person",
      is_portal_admin: mockIsAdmin,
      client_relationships: [],
      visible_client_count: 1,
      represented_client_count: 1,
      visible_employee_count: 1,
      roles: mockIsAdmin ? ["portal_administrator"] : [],
      permissions:
        mockPermissionsOverride ??
        (mockIsAdmin ? ["access.manage", "sync.view", "security_audit.view"] : []),
    },
    loading: false,
  }),
}));

import { AppShell } from "@/components/shell/AppShell";

describe("AppShell", () => {
  beforeEach(() => {
    mockSignOut.mockReset();
    mockPathname = "/";
    mockMode = "dev";
    mockIsAdmin = true;
    mockPermissionsOverride = null;
    window.localStorage.clear();
  });

  it("shows all nav items, including Management, for a Portal Admin", () => {
    render(<AppShell>content</AppShell>);
    const sidebar = screen.getByRole("complementary", { name: "Sidebar" });
    const nav = within(sidebar).getByRole("navigation", { name: "Primary" });
    expect(within(nav).getByRole("link", { name: /Dashboard/ })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /Assigned Team/ })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /Leave/ })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /Calendar/ })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /Management/ })).toBeInTheDocument();
  });

  it("omits Management for a user with no Management permission", () => {
    mockIsAdmin = false;
    render(<AppShell>content</AppShell>);
    const sidebar = screen.getByRole("complementary", { name: "Sidebar" });
    const nav = within(sidebar).getByRole("navigation", { name: "Primary" });
    expect(within(nav).getByRole("link", { name: /Dashboard/ })).toBeInTheDocument();
    expect(within(nav).queryByRole("link", { name: /Management/ })).not.toBeInTheDocument();
  });

  it("shows Management for a delegated (non-admin) user holding a single Management permission", () => {
    mockIsAdmin = false;
    mockPermissionsOverride = ["dashboard_content.view", "dashboard_content.manage"];
    render(<AppShell>content</AppShell>);
    const sidebar = screen.getByRole("complementary", { name: "Sidebar" });
    const nav = within(sidebar).getByRole("navigation", { name: "Primary" });
    expect(within(nav).getByRole("link", { name: /Management/ })).toBeInTheDocument();
  });

  it("omits Management for a user holding only the four baseline *.view permissions", () => {
    mockIsAdmin = false;
    mockPermissionsOverride = ["dashboard.view", "staff.view", "leave.view", "calendar.view"];
    render(<AppShell>content</AppShell>);
    const sidebar = screen.getByRole("complementary", { name: "Sidebar" });
    const nav = within(sidebar).getByRole("navigation", { name: "Primary" });
    expect(within(nav).queryByRole("link", { name: /Management/ })).not.toBeInTheDocument();
  });

  it("marks the current page active with aria-current", () => {
    mockPathname = "/staff";
    render(<AppShell>content</AppShell>);
    const sidebar = screen.getByRole("complementary", { name: "Sidebar" });
    const activeLink = within(sidebar).getByRole("link", { name: /Assigned Team/ });
    expect(activeLink).toHaveAttribute("aria-current", "page");
    const dashboardLink = within(sidebar).getByRole("link", { name: /Dashboard/ });
    expect(dashboardLink).not.toHaveAttribute("aria-current");
  });

  it("does not render sidebar or drawer nav for an unauthenticated visitor", () => {
    mockMode = "unauthenticated";
    render(<AppShell>content</AppShell>);
    expect(screen.queryByRole("complementary", { name: "Sidebar" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Open navigation" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "User menu" })).not.toBeInTheDocument();
  });

  it("collapses the sidebar and persists the preference across remounts", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<AppShell>content</AppShell>);

    const collapseButton = screen.getByRole("button", { name: "Collapse sidebar" });
    expect(collapseButton).toHaveAttribute("aria-expanded", "true");
    await user.click(collapseButton);
    await waitFor(() => expect(window.localStorage.getItem("dt-sidebar-collapsed")).toBe("true"));

    unmount();
    render(<AppShell>content</AppShell>);
    await waitFor(() => expect(screen.getByRole("button", { name: "Expand sidebar" })).toHaveAttribute("aria-expanded", "false"));
  });

  it("opens the mobile drawer via the hamburger and closes it with Escape, returning focus", async () => {
    const user = userEvent.setup();
    render(<AppShell>content</AppShell>);

    const menuButton = screen.getByRole("button", { name: "Open navigation" });
    await user.click(menuButton);

    const dialog = await screen.findByRole("dialog", { name: "Navigation" });
    expect(dialog).toBeInTheDocument();

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument());
    expect(menuButton).toHaveFocus();
  });

  it("closes the mobile drawer on backdrop click", async () => {
    const user = userEvent.setup();
    const { container } = render(<AppShell>content</AppShell>);

    await user.click(screen.getByRole("button", { name: "Open navigation" }));
    await screen.findByRole("dialog", { name: "Navigation" });

    const backdrop = container.querySelector('[aria-hidden="true"].absolute.inset-0');
    expect(backdrop).not.toBeNull();
    await user.click(backdrop as Element);

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument());
  });

  it("closes the mobile drawer after a route is selected", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<AppShell>content</AppShell>);

    await user.click(screen.getByRole("button", { name: "Open navigation" }));
    const dialog = await screen.findByRole("dialog", { name: "Navigation" });
    await user.click(within(dialog).getByRole("link", { name: /Leave/ }));

    // Simulate the route actually changing (usePathname updates on navigation).
    mockPathname = "/leave";
    rerender(<AppShell>content</AppShell>);

    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Navigation" })).not.toBeInTheDocument());
  });

  it("never mounts both the sidebar nav and the drawer nav at once", async () => {
    render(<AppShell>content</AppShell>);
    // Drawer closed by default - only the sidebar's Primary nav should exist.
    expect(screen.getAllByRole("navigation", { name: "Primary" })).toHaveLength(1);
    expect(screen.getAllByRole("link", { name: /Leave/ })).toHaveLength(1);
  });

  it("opens the user menu and triggers sign-out", async () => {
    const user = userEvent.setup();
    render(<AppShell>content</AppShell>);

    await user.click(screen.getByRole("button", { name: "User menu" }));
    const menu = await screen.findByRole("menu", { name: "User" });
    expect(within(menu).getByText("Admin Person")).toBeInTheDocument();

    await user.click(within(menu).getByRole("menuitem", { name: "Sign out" }));
    expect(mockSignOut).toHaveBeenCalledTimes(1);
  });

  it("the brand/logo links to Dashboard from every page (Dev derived-access UX corrections, Task 4)", () => {
    mockPathname = "/leave";
    render(<AppShell>content</AppShell>);
    const brandLink = screen.getByRole("link", {
      name: "Dijital Team Customer Portal - go to Dashboard",
    });
    expect(brandLink).toHaveAttribute("href", "/");
    // No nested interactive element inside the brand link.
    expect(within(brandLink).queryByRole("button")).not.toBeInTheDocument();
    expect(within(brandLink).queryByRole("link")).not.toBeInTheDocument();
  });
});
