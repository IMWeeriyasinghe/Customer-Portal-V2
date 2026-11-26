import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import type { Me, WhatsNewFeature, WhatsNewRelease } from "@/lib/api";

let mockMe: Me | null = null;
let mockState: { data?: { releases: WhatsNewRelease[]; unread_count: number; read_only: boolean }; unreadCount: number; readOnly: boolean } = {
  unreadCount: 0,
  readOnly: false,
};
let mockPath = "/";
const acknowledge = vi.fn();

vi.mock("next/navigation", () => ({ usePathname: () => mockPath, useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/lib/MeContext", () => ({ useMe: () => ({ me: mockMe, loading: false }) }));
vi.mock("@/lib/whatsNew/useWhatsNew", () => ({ useWhatsNew: () => ({ ...mockState, acknowledge }) }));
vi.mock("@/lib/AuthContext", () => ({ useAuthContext: () => ({ signOut: vi.fn(), mode: "dev" }) }));
let mockToursBadge = false;
vi.mock("@/lib/tours/TourRuntimeContext", () => ({
  useTourRuntime: () => ({ eligibleTours: [], hasBadge: mockToursBadge, replay: vi.fn() }),
}));

import { Sidebar } from "@/components/shell/Sidebar";
import { MobileDrawer } from "@/components/shell/MobileDrawer";
import { UserMenu } from "@/components/shell/UserMenu";
import { WhatsNewDiscoveryCard } from "@/components/whats-new/WhatsNewDiscovery";
import { dismissalKey, readDismissed, shouldShowDiscoveryCard, writeDismissed } from "@/lib/whatsNew/dashboardCard";

function me(overrides: Partial<Me> = {}): Me {
  return {
    user_id: "u1",
    email: "p@example.com",
    display_name: "Person",
    is_portal_admin: false,
    client_relationships: [],
    visible_client_count: 0,
    represented_client_count: 0,
    visible_employee_count: 0,
    client_scope_kind: "client",
    is_business_partner: false,
    viewing_as: null,
    permissions: [],
    ...overrides,
  };
}

function feature(id: string, is_new: boolean): WhatsNewFeature {
  return { id, title: id, description: "", category: "help", icon: "sparkle", route: null, tour_id: null, doc_section_id: null, is_read: !is_new, is_new };
}

function setUnread(ids: string[], extra: Partial<typeof mockState> = {}) {
  const releases: WhatsNewRelease[] = [
    { id: "1.0.0", version: "1.0.0", title: "R", summary: "", released_on: null, features: [...ids.map((i) => feature(i, true)), feature("old", false)] },
  ];
  mockState = { data: { releases, unread_count: ids.length, read_only: false }, unreadCount: ids.length, readOnly: false, ...extra };
}

beforeEach(() => {
  mockMe = me();
  mockPath = "/";
  mockToursBadge = false;
  acknowledge.mockReset();
  window.localStorage.clear();
  setUnread([]);
});

describe("Sidebar What's New entry", () => {
  it("is always present for a signed-in user, even with nothing unread", () => {
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    const link = screen.getByRole("link", { name: "What's New" });
    expect(link).toHaveAttribute("href", "/whats-new");
    expect(link).toHaveAttribute("data-tour", "nav-whats-new");
    expect(screen.queryByTestId("whats-new-nav-badge")).toBeNull();
  });

  it("shows a New badge and an accessible count while announcements are unread", () => {
    setUnread(["a", "b"]);
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.getByRole("link", { name: "What's New, 2 new updates" })).toBeInTheDocument();
    expect(screen.getByTestId("whats-new-nav-badge")).toHaveTextContent("2 New");
  });

  it("keeps the link but drops the badge once acknowledged", () => {
    setUnread(["a"]);
    const { rerender } = render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.getByTestId("whats-new-nav-badge")).toBeInTheDocument();
    setUnread([]);
    rerender(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.queryByTestId("whats-new-nav-badge")).toBeNull();
    expect(screen.getByRole("link", { name: "What's New" })).toBeInTheDocument();
  });

  it("collapsed sidebar shows a dot on the icon instead of the text badge", () => {
    setUnread(["a"]);
    render(<Sidebar collapsed onToggleCollapse={() => {}} />);
    const badge = screen.getByTestId("whats-new-nav-badge");
    expect(badge).not.toHaveTextContent("New");
    expect(screen.getByRole("link", { name: "What's New, 1 new update" })).toBeInTheDocument();
  });

  it("highlights as the active route on /whats-new", () => {
    mockPath = "/whats-new";
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.getByRole("link", { name: "What's New" })).toHaveAttribute("aria-current", "page");
  });

  it("never shows a badge during View-As (unread is 0 and read-only)", () => {
    mockMe = me({
      viewing_as: { session_id: "s", actor_email: "a", actor_display_name: "A", target_email: "t", target_display_name: "T", expires_at: "", is_prospective: false },
    });
    mockState = { unreadCount: 0, readOnly: true };
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.getByRole("link", { name: "What's New" })).toBeInTheDocument();
    expect(screen.queryByTestId("whats-new-nav-badge")).toBeNull();
  });
});

describe("Mobile navigation What's New entry", () => {
  it("includes the entry with the same badge", () => {
    setUnread(["a"]);
    render(<MobileDrawer open onClose={() => {}} returnFocusRef={{ current: null }} />);
    expect(screen.getByRole("link", { name: "What's New, 1 new update" })).toHaveAttribute("href", "/whats-new");
    expect(screen.getByTestId("whats-new-nav-badge")).toHaveTextContent("New");
  });
});

describe("Avatar indicator does not compete with the sidebar badge", () => {
  it("lights only below lg for announcements (the sidebar badge covers desktop)", () => {
    setUnread(["a"]);
    render(<UserMenu />);
    const dot = screen.getByRole("status", { name: "New in Help" });
    expect(dot.className).toContain("lg:hidden");
  });

  it("lights at every size for unacknowledged tours", () => {
    mockToursBadge = true;
    render(<UserMenu />);
    expect(screen.getByRole("status", { name: "New in Help" }).className).not.toContain("lg:hidden");
  });
});

describe("Dashboard discovery card", () => {
  it("is hidden when nothing applicable is unread", () => {
    render(<WhatsNewDiscoveryCard />);
    expect(screen.queryByTestId("whats-new-discovery-card")).toBeNull();
  });

  it("shows with a link to What's New when there are unread announcements", () => {
    setUnread(["a"]);
    render(<WhatsNewDiscoveryCard />);
    expect(screen.getByRole("region", { name: "Discover What's New" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Explore What's New/ })).toHaveAttribute("href", "/whats-new");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("dismissing hides it without marking anything read, and it stays hidden on return", () => {
    setUnread(["a", "b"]);
    const { unmount } = render(<WhatsNewDiscoveryCard />);
    fireEvent.click(screen.getByRole("button", { name: "Dismiss What's New card" }));
    expect(screen.queryByTestId("whats-new-discovery-card")).toBeNull();
    expect(acknowledge).not.toHaveBeenCalled();
    unmount();
    render(<WhatsNewDiscoveryCard />);
    expect(screen.queryByTestId("whats-new-discovery-card")).toBeNull();
  });

  it("reappears when a genuinely new applicable announcement arrives", () => {
    setUnread(["a"]);
    const { unmount } = render(<WhatsNewDiscoveryCard />);
    fireEvent.click(screen.getByRole("button", { name: "Dismiss What's New card" }));
    unmount();
    setUnread(["a", "c"]);
    render(<WhatsNewDiscoveryCard />);
    expect(screen.getByTestId("whats-new-discovery-card")).toBeInTheDocument();
  });

  it("is per user: another user's dismissal does not hide it", () => {
    writeDismissed("someone-else", ["a"]);
    setUnread(["a"]);
    render(<WhatsNewDiscoveryCard />);
    expect(screen.getByTestId("whats-new-discovery-card")).toBeInTheDocument();
  });

  it("never shows during View-As", () => {
    setUnread(["a"], { readOnly: true, unreadCount: 0 });
    render(<WhatsNewDiscoveryCard />);
    expect(screen.queryByTestId("whats-new-discovery-card")).toBeNull();
  });
});

describe("dismissal storage", () => {
  it("round-trips and tolerates corrupt values", () => {
    writeDismissed("u1", ["a", "a", "b"]);
    expect([...readDismissed("u1")]).toEqual(["a", "b"]);
    window.localStorage.setItem(dismissalKey("u2"), "{not json");
    expect(readDismissed("u2").size).toBe(0);
  });

  it("shows only while some unread id was not dismissed", () => {
    expect(shouldShowDiscoveryCard([], new Set())).toBe(false);
    expect(shouldShowDiscoveryCard(["a"], new Set(["a"]))).toBe(false);
    expect(shouldShowDiscoveryCard(["a", "b"], new Set(["a"]))).toBe(true);
  });
});
