import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { Me, WhatsNewFeature, WhatsNewRelease } from "@/lib/api";

let mockMe: Me | null = null;
let mockState: Record<string, unknown> = {};
const acknowledge = vi.fn();
const replay = vi.fn();
const push = vi.fn();
let launchable = new Set<string>();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/MeContext", () => ({ useMe: () => ({ me: mockMe, loading: false }) }));
vi.mock("@/lib/tours/TourRuntimeContext", () => ({
  useTourRuntime: () => ({ replay, canLaunchTour: (id: string) => launchable.has(id) }),
}));
vi.mock("@/lib/whatsNew/useWhatsNew", () => ({
  useWhatsNew: () => ({ acknowledge, refetch: vi.fn(), loading: false, error: null, ...mockState }),
}));

import { WhatsNewView } from "@/components/whats-new/WhatsNewView";

function feature(id: string, overrides: Partial<WhatsNewFeature> = {}): WhatsNewFeature {
  return {
    id,
    title: `Title ${id}`,
    description: `About ${id}`,
    category: "client-services",
    icon: "gift",
    route: null,
    tour_id: null,
    doc_section_id: null,
    is_read: false,
    is_new: false,
    ...overrides,
  };
}

function release(version: string, features: WhatsNewFeature[], released_on: string | null = null): WhatsNewRelease {
  return { id: version, version, title: `Release ${version}`, summary: `Summary ${version}`, released_on, features };
}

function baseMe(): Me {
  return {
    user_id: "u1",
    email: "p@example.com",
    display_name: "P",
    is_portal_admin: false,
    client_relationships: [],
    visible_client_count: 0,
    represented_client_count: 0,
    visible_employee_count: 0,
    client_scope_kind: "client",
    is_business_partner: false,
    viewing_as: null,
    permissions: ["leave.view"],
  };
}

function setData(releases: WhatsNewRelease[], extra: Record<string, unknown> = {}) {
  const unread = releases.reduce((n, r) => n + r.features.filter((f) => f.is_new).length, 0);
  mockState = { data: { releases, unread_count: unread, read_only: false }, unreadCount: unread, readOnly: false, ...extra };
}

describe("WhatsNewView", () => {
  beforeEach(() => {
    mockMe = baseMe();
    launchable = new Set();
    acknowledge.mockReset();
    replay.mockReset();
    push.mockReset();
    setData([]);
  });

  it("features the newest returned release and lists earlier ones under Previous releases", () => {
    setData([
      release("2.17.0", [feature("a")], "2026-11-18"),
      release("2.16.0", [feature("b")]),
      release("2.15.0", [feature("c")]),
    ]);
    render(<WhatsNewView />);
    const featured = screen.getByTestId("whats-new-featured");
    expect(within(featured).getByText("Release 2.17.0")).toBeInTheDocument();
    expect(within(featured).getByText(/18 November 2026/)).toBeInTheDocument();
    const previous = screen.getByRole("region", { name: "Previous releases" });
    expect(within(previous).getByText("Release 2.16.0")).toBeInTheDocument();
    expect(within(previous).getByText("Release 2.15.0")).toBeInTheDocument();
    expect(within(previous).queryByText("Release 2.17.0")).toBeNull();
  });

  it("shows a release without a recorded date as version only", () => {
    setData([release("2.16.0", [feature("a")])]);
    render(<WhatsNewView />);
    expect(screen.getByText("Version 2.16.0")).toBeInTheDocument();
  });

  it("shows Show me only for launchable tours and launches the tour", () => {
    launchable = new Set(["t-ok"]);
    setData([release("1.0.0", [feature("a", { tour_id: "t-ok" }), feature("b", { tour_id: "t-no" })])]);
    render(<WhatsNewView />);
    const a = screen.getByTestId("whats-new-feature-a");
    fireEvent.click(within(a).getByRole("button", { name: "Show me" }));
    expect(replay).toHaveBeenCalledWith("t-ok");
    expect(within(screen.getByTestId("whats-new-feature-b")).queryByRole("button", { name: "Show me" })).toBeNull();
  });

  it("links Learn more only to Help sections the viewer can see", () => {
    setData([release("1.0.0", [feature("a", { doc_section_id: "leave" }), feature("b", { doc_section_id: "entra-match" })])]);
    render(<WhatsNewView />);
    const link = within(screen.getByTestId("whats-new-feature-a")).getByRole("link", { name: "Learn more" });
    expect(link).toHaveAttribute("href", "/help?section=leave");
    expect(within(screen.getByTestId("whats-new-feature-b")).queryByRole("link", { name: "Learn more" })).toBeNull();
  });

  it("offers Open for a feature with a page but no tour", () => {
    setData([release("1.0.0", [feature("a", { route: "/services/merchandise" })])]);
    render(<WhatsNewView />);
    fireEvent.click(within(screen.getByTestId("whats-new-feature-a")).getByRole("button", { name: "Open" }));
    expect(push).toHaveBeenCalledWith("/services/merchandise");
  });

  it("marks new items and offers Mark all as read, without acknowledging on open", () => {
    setData([release("1.0.0", [feature("a", { is_new: true }), feature("b")])]);
    render(<WhatsNewView />);
    expect(screen.getAllByText("New")).toHaveLength(1);
    expect(acknowledge).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Mark all as read" }));
    expect(acknowledge).toHaveBeenCalledWith("all");
  });

  it("hides Mark all as read when nothing is unread", () => {
    setData([release("1.0.0", [feature("a")])]);
    render(<WhatsNewView />);
    expect(screen.queryByRole("button", { name: "Mark all as read" })).toBeNull();
  });

  it("is read-only during View-As", () => {
    setData([release("1.0.0", [feature("a")])], { readOnly: true, unreadCount: 0 });
    render(<WhatsNewView />);
    expect(screen.getByText(/viewing as/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark all as read" })).toBeNull();
  });

  it("shows an empty state when nothing applies", () => {
    setData([]);
    render(<WhatsNewView />);
    expect(screen.getByText("No updates to show yet")).toBeInTheDocument();
  });

  it("shows a retryable error without breaking the page", () => {
    mockState = { data: undefined, error: new Error("boom"), unreadCount: 0, readOnly: false };
    render(<WhatsNewView />);
    expect(screen.getByText(/couldn't load the latest updates/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("opens previous releases that still have new items", () => {
    setData([release("2.0.0", [feature("a")]), release("1.0.0", [feature("b", { is_new: true })]), release("0.9.0", [feature("c")])]);
    const { container } = render(<WhatsNewView />);
    const details = container.querySelectorAll("details");
    expect(details[0]).toHaveAttribute("open");
    expect(details[1]).not.toHaveAttribute("open");
  });
});
