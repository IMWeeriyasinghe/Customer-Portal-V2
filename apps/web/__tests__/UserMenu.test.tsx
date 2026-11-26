import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import type { Me } from "@/lib/api";

let mockMe: Me | null = null;
let mockWhatsNewUnread = 0;
let mockToursBadge = false;

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({
    signOut: vi.fn(),
    mode: "dev", // never "msal" here - keeps useMsalProfilePhoto disabled/side-effect-free
  }),
}));

vi.mock("@/lib/MeContext", () => ({
  useMe: () => ({ me: mockMe, loading: false }),
}));

vi.mock("@/lib/whatsNew/useWhatsNew", () => ({
  useWhatsNew: () => ({ unreadCount: mockWhatsNewUnread, readOnly: false, acknowledge: vi.fn() }),
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

vi.mock("@/lib/tours/TourRuntimeContext", () => ({
  useTourRuntime: () => ({ eligibleTours: [], hasBadge: mockToursBadge, replay: vi.fn() }),
}));

import { UserMenu } from "@/components/shell/UserMenu";

function baseMe(overrides: Partial<Me>): Me {
  return {
    user_id: "u1",
    email: "person@example.com",
    display_name: "Test Person",
    is_portal_admin: false,
    client_relationships: [],
    visible_client_count: 0,
    represented_client_count: 0,
    visible_employee_count: 0,
    client_scope_kind: "employee",
    is_business_partner: false,
    viewing_as: null,
    ...overrides,
  };
}

describe("UserMenu role label (Dev derived-access UX corrections, Task 3)", () => {
  beforeEach(() => {
    mockMe = null;
  });

  it("shows 'Business Partner' for a pure derived BP with no client relationships", () => {
    mockMe = baseMe({ is_business_partner: true, client_scope_kind: "employee" });
    render(<UserMenu />);
    expect(screen.getByText("Business Partner")).toBeInTheDocument();
  });

  it("shows 'Portal Administrator' regardless of any relationships or BP status", () => {
    mockMe = baseMe({
      is_portal_admin: true,
      is_business_partner: true,
      roles: ["portal_administrator"],
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_MANAGER", manager_scope: "TEAM_SCOPED" }],
    });
    render(<UserMenu />);
    expect(screen.getByText("Portal Administrator")).toBeInTheDocument();
    expect(screen.queryByText(/Business Partner/)).not.toBeInTheDocument();
  });

  it("shows combined function-role labels for a delegated user holding two roles", () => {
    mockMe = baseMe({
      roles: ["org_wide_viewer", "portal_content_editor"],
    });
    render(<UserMenu />);
    expect(screen.getByText("Portal Content Editor + Organisation-wide Viewer")).toBeInTheDocument();
  });

  it("shows 'Client Manager' for a direct Client Manager with no BP grant", () => {
    mockMe = baseMe({
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_MANAGER", manager_scope: "TEAM_SCOPED" }],
      client_scope_kind: "client",
    });
    render(<UserMenu />);
    expect(screen.getByText("Client Manager")).toBeInTheDocument();
  });

  it("shows a combined label in fixed precedence order for an additive Client Manager + Business Partner user", () => {
    mockMe = baseMe({
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_MANAGER", manager_scope: "TEAM_SCOPED" }],
      is_business_partner: true,
      client_scope_kind: "client",
    });
    render(<UserMenu />);
    expect(screen.getByText("Client Manager + Business Partner")).toBeInTheDocument();
  });

  it("shows no role label for a genuine no-relationship, non-BP user", () => {
    mockMe = baseMe({});
    render(<UserMenu />);
    expect(screen.getByText("Test Person")).toBeInTheDocument();
    expect(screen.queryByText(/Business Partner|Client Manager|Diji CS|Client User|Portal Admin/)).not.toBeInTheDocument();
  });
});

describe("UserMenu unified Help indicator (2.22.0)", () => {
  beforeEach(() => {
    mockMe = baseMe({});
    mockWhatsNewUnread = 0;
    mockToursBadge = false;
  });

  function openMenu() {
    render(<UserMenu />);
    fireEvent.click(screen.getByRole("button", { name: "User menu" }));
  }

  it("lists What's New and the User Guide under Help even with no tours", () => {
    openMenu();
    expect(screen.getByRole("group", { name: "Help" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /What's New/ })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "User Guide" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: /Guided Tours/ })).toBeNull();
  });

  it("shows no indicator when nothing is new", () => {
    openMenu();
    expect(screen.queryAllByRole("status", { name: "New in Help" })).toHaveLength(0);
  });

  it("lights one Help indicator for unread announcements and labels the source", () => {
    mockWhatsNewUnread = 2;
    render(<UserMenu />);
    expect(screen.getAllByRole("status", { name: "New in Help" })).toHaveLength(1); // on the avatar, menu closed
    fireEvent.click(screen.getByRole("button", { name: "User menu" }));
    expect(screen.getByRole("menuitem", { name: /What's New\s*2 new/ })).toBeInTheDocument();
  });

  it("lights the same indicator for an unacknowledged release tour", () => {
    mockToursBadge = true;
    render(<UserMenu />);
    expect(screen.getAllByRole("status", { name: "New in Help" })).toHaveLength(1);
  });
});
