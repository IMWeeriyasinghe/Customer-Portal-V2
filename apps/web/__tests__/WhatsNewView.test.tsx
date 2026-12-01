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
// The API returns only the articles this viewer may open ("entra-match" is not one).
vi.mock("@/lib/help/useHelp", async (original) => ({
  ...(await original<typeof import("@/lib/help/useHelp")>()),
  useHelpHome: () => ({
    data: { access: "a", features: [], categories: [{ id: "leave", label: "Leave", articles: [{ id: "leave" }] }] },
  }),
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

  it("shows New for You first, newest first, without repeating those cards below", () => {
    setData([
      release("2.24.0", [feature("n1", { is_new: true })], "2026-11-21"),
      release("2.22.0", [feature("n2", { is_new: true }), feature("h1")]),
      release("2.20.0", [feature("h2")]),
    ]);
    const { container } = render(<WhatsNewView />);
    const forYou = screen.getByTestId("whats-new-for-you");
    expect(within(forYou).getByText("2 unread")).toBeInTheDocument();
    const order = within(forYou).getAllByTestId(/whats-new-feature-/).map((el) => el.getAttribute("data-testid"));
    expect(order).toEqual(["whats-new-feature-n1", "whats-new-feature-n2"]);
    // Each card is rendered exactly once on the page.
    for (const id of ["n1", "n2", "h1", "h2"]) expect(screen.getAllByTestId(`whats-new-feature-${id}`)).toHaveLength(1);
    expect(within(screen.getByTestId("whats-new-featured")).getByText(/shown in New for You above/)).toBeInTheDocument();
    // New for You sits before the featured release.
    const html = container.innerHTML;
    expect(html.indexOf("whats-new-for-you")).toBeLessThan(html.indexOf("whats-new-featured"));
    // History is collapsed: expanding it is a deliberate choice.
    container.querySelectorAll("details").forEach((d) => expect(d).not.toHaveAttribute("open"));
  });

  it("hides New for You when nothing is unread", () => {
    setData([release("2.24.0", [feature("a")]), release("2.22.0", [feature("b")])]);
    render(<WhatsNewView />);
    expect(screen.queryByTestId("whats-new-for-you")).toBeNull();
    expect(screen.getByTestId("whats-new-feature-a")).toBeInTheDocument();
  });

  it("search filters the authorized list as you type, highlights matches, and never acknowledges", async () => {
    setData([
      release("2.24.0", [feature("s", { title: "Search updates", is_new: true })]),
      release("2.20.0", [feature("m", { title: "Branded catalogue", route: "/services/merchandise" })]),
    ]);
    render(<WhatsNewView />);
    const box = screen.getByRole("searchbox", { name: "Search updates, features or releases" });
    fireEvent.change(box, { target: { value: "branded" } });
    const results = await screen.findByTestId("whats-new-search-results");
    expect(within(results).getByText("1 update matches \"branded\".")).toBeInTheDocument();
    expect(within(results).getByTestId("whats-new-feature-m")).toBeInTheDocument();
    expect(within(results).queryByTestId("whats-new-feature-s")).toBeNull();
    expect(within(results).getByText("Branded").tagName).toBe("MARK");
    fireEvent.click(within(results).getByRole("button", { name: "Open" }));
    expect(push).toHaveBeenCalledWith("/services/merchandise");
    expect(acknowledge).not.toHaveBeenCalled();
  });

  it("search shows a helpful empty state and can be cleared", async () => {
    setData([release("2.24.0", [feature("s", { is_new: true })])]);
    render(<WhatsNewView />);
    const box = screen.getByRole("searchbox", { name: "Search updates, features or releases" });
    fireEvent.change(box, { target: { value: "zzz" } });
    expect(await screen.findByText("No matching updates")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(box).toHaveValue("");
    expect(await screen.findByTestId("whats-new-for-you")).toBeInTheDocument();
  });

  it("search matches release versions", async () => {
    setData([release("2.24.0", [feature("s")]), release("2.15.0", [feature("l", { title: "Leave balances" })])]);
    render(<WhatsNewView />);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search updates, features or releases" }), { target: { value: "2.15" } });
    const results = await screen.findByTestId("whats-new-search-results");
    expect(within(results).getByTestId("whats-new-feature-l")).toBeInTheDocument();
    expect(within(results).queryByTestId("whats-new-feature-s")).toBeNull();
  });
});
