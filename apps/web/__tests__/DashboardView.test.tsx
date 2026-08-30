import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({
    headers: { Authorization: "Bearer fake-token" },
    loading: false,
    mode: "msal",
    error: null,
    devAuthAvailable: false,
    devEmail: null,
    selectDevIdentity: vi.fn(),
    entraConfigured: true,
  }),
}));

// DashboardView now reads `me` from MeContext (via useMe()) instead of
// calling api.getMe() itself - the whole point of consolidating the
// previously-duplicate /me fetch onto the shared context. Mocked via a
// hoisted mutable ref so individual tests can set their own `me` value
// the same way they used to control api.getMe's mock resolution.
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

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
  api: {
    getDashboard: vi.fn(),
  },
}));

import { api } from "@/lib/api";
import { DashboardView } from "@/components/DashboardView";

describe("DashboardView", () => {
  beforeEach(() => {
    vi.mocked(api.getDashboard).mockReset();
    mockMeState.current = {
      me: {
        user_id: "u1",
        email: "user@example.com",
        display_name: "Test User",
        is_portal_admin: false,
        client_relationships: [
          { client_id: "c1", assignment_type: "CLIENT_MANAGER", manager_scope: "CLIENT_WIDE" },
          { client_id: "c2", assignment_type: "CLIENT_MANAGER", manager_scope: "CLIENT_WIDE" },
        ],
        visible_client_count: 2,
      represented_client_count: 2,
        visible_employee_count: 4,
        client_scope_kind: "client", is_business_partner: false, viewing_as: null,
      },
      loading: false,
      error: null,
    };
  });

  it("renders the hero announcement and news items when present", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({
      hero: [{ id: "h1", title: "Welcome Back", subtitle: "Great to see you", cta_label: "", cta_url: "", image_url: "", alt_text: "", display_area: "Hero", published_at: "2026-06-01" }],
      news: [{ id: "n1", title: "New feature", subtitle: "Details here", cta_label: "", cta_url: "", image_url: "", alt_text: "", display_area: "News", published_at: "2026-06-01" }],
    });

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Welcome Back")).toBeInTheDocument());
    expect(screen.getByText("Great to see you")).toBeInTheDocument();
    expect(screen.getByText("New feature")).toBeInTheDocument();
  });

  it("shows real, scoped totals from /api/v1/me - not a generic/placeholder count", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Client(s) you have access to")).toBeInTheDocument());
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("Active Team Members in Your Scope")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
  });

  it("labels totals as 'Total clients'/'Active Team Members' for a Portal Admin", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });
    mockMeState.current.me = {
      user_id: "u1", email: "admin@example.com", display_name: "Admin", is_portal_admin: true,
      client_relationships: [], visible_client_count: 5,
      represented_client_count: 5, visible_employee_count: 42, client_scope_kind: "all", is_business_partner: false, viewing_as: null,
    };

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Total clients")).toBeInTheDocument());
    expect(screen.getByText("Active Team Members")).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
  });

  it("labels totals as 'Assigned Clients' for a Diji CS user, regardless of client count", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });
    mockMeState.current.me = {
      user_id: "u1", email: "cs@example.com", display_name: "CS", is_portal_admin: false,
      client_relationships: [{ client_id: "c1", assignment_type: "DIJI_CS", manager_scope: null }],
      visible_client_count: 1,
      represented_client_count: 1, visible_employee_count: 4, client_scope_kind: "assigned", is_business_partner: false, viewing_as: null,
    };

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Assigned Clients")).toBeInTheDocument());
    expect(screen.queryByText("Client(s) you have access to")).not.toBeInTheDocument();
  });

  it("omits the redundant client-count card for a single-client Client User", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });
    mockMeState.current.me = {
      user_id: "u1", email: "cu@example.com", display_name: "CU", is_portal_admin: false,
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_USER", manager_scope: null }],
      visible_client_count: 1,
      represented_client_count: 1, visible_employee_count: 4, client_scope_kind: "client", is_business_partner: false, viewing_as: null,
    };

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Active Team Members in Your Scope")).toBeInTheDocument());
    expect(screen.queryByText("Client(s) you have access to")).not.toBeInTheDocument();
  });

  it("shows 'Represented Clients: 0' as an explicit empty state for a Diji BP with zero represented clients", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });
    mockMeState.current.me = {
      user_id: "u1", email: "bp@example.com", display_name: "BP", is_portal_admin: false,
      client_relationships: [], visible_client_count: 0,
      represented_client_count: 0, visible_employee_count: 1, client_scope_kind: "employee", is_business_partner: false, viewing_as: null,
    };

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Active Team Members in Your Scope")).toBeInTheDocument());
    expect(screen.queryByText("Client(s) you have access to")).not.toBeInTheDocument();
    expect(screen.queryByText("Total clients")).not.toBeInTheDocument();
    expect(screen.queryByText("Assigned Clients")).not.toBeInTheDocument();
    // Dev derived-access UX/authorization corrections (Issue 3): a pure BP
    // still gets a Total-Clients-equivalent card - "Represented Clients" -
    // showing 0 explicitly, never hidden entirely (visible_client_count
    // alone would always read 0 for a BP by design).
    expect(screen.getByText("Represented Clients")).toBeInTheDocument();
    expect(screen.getByText("0")).toBeInTheDocument();
  });

  it("shows the distinct represented-client count (not visible_client_count) for a Diji BP with scoped employees", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });
    mockMeState.current.me = {
      user_id: "u1", email: "bp@example.com", display_name: "BP", is_portal_admin: false,
      client_relationships: [], visible_client_count: 0,
      represented_client_count: 2, visible_employee_count: 3, client_scope_kind: "employee", is_business_partner: true, viewing_as: null,
    };

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Represented Clients")).toBeInTheDocument());
    expect(screen.getByText("2")).toBeInTheDocument();
  });

  it("shows the empty-news state when there are no active news items", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText(/No news right now/)).toBeInTheDocument());
    expect(screen.getByText("Welcome to the Customer Portal")).toBeInTheDocument();
  });

  it("shows an error state when the API call fails", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.getDashboard).mockRejectedValue(new ApiError(500, "Server error"));

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Server error")).toBeInTheDocument());
  });

  it("shows a session-expired state (not a generic error) on a 401", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.getDashboard).mockRejectedValue(new ApiError(401, "Token expired"));

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText(/session has expired/i)).toBeInTheDocument());
  });

  it("renders navigation dots and switches slides when multiple hero items are active", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({
      hero: [
        { id: "h1", title: "Slide One", subtitle: "First", cta_label: "", cta_url: "", image_url: "", alt_text: "", display_area: "Hero", published_at: "2026-06-01" },
        { id: "h2", title: "Slide Two", subtitle: "Second", cta_label: "", cta_url: "", image_url: "", alt_text: "", display_area: "Hero", published_at: "2026-06-01" },
      ],
      news: [],
    });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByText("Slide One")).toBeInTheDocument());

    const dots = screen.getAllByRole("tab");
    expect(dots).toHaveLength(2);

    dots[1].click();
    await waitFor(() => expect(screen.getByText("Slide Two")).toBeInTheDocument());
  });

  function newsItem(id: string, title: string) {
    return {
      id, title, subtitle: `${title} subtitle`, cta_label: "", cta_url: "", image_url: "", alt_text: "",
      display_area: "News", published_at: "2026-06-01",
    };
  }

  it("renders a lead-only layout with no supporting/rail sections for a single news item", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [newsItem("n1", "Only Story")] });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByText("Only Story")).toBeInTheDocument());
    expect(screen.queryByLabelText("Latest news")).not.toBeInTheDocument();
  });

  it("renders lead + 2 supporting cards + a 2-item Latest list + an image grid for everything else (Dev/UAT dashboard parity, Task 2)", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({
      hero: [],
      news: [
        newsItem("n1", "Lead Story"),
        newsItem("n2", "Support One"),
        newsItem("n3", "Support Two"),
        newsItem("n4", "Latest One"),
        newsItem("n5", "Latest Two"),
        newsItem("n6", "Grid Item"),
      ],
    });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByText("Lead Story")).toBeInTheDocument());

    // Exactly 2 supporting cards beside the hero.
    const filmstrip = screen.getByLabelText("More top stories");
    expect(filmstrip.textContent).toContain("Support One");
    expect(filmstrip.textContent).toContain("Support Two");
    expect(filmstrip.textContent).not.toContain("Latest One");

    // Exactly 2 items in the compact "Latest" list, title+date only (no
    // subtitle, no image) - never a plain-text rail for anything beyond.
    const latest = screen.getByLabelText("Latest news");
    expect(latest.textContent).toContain("Latest One");
    expect(latest.textContent).toContain("Latest Two");
    expect(latest.textContent).not.toContain("Latest One subtitle");
    expect(latest.textContent).not.toContain("Grid Item");

    // Everything beyond hero+supporting+latest gets a real image-led card
    // in the grid, never demoted to the plain-text list.
    const grid = screen.getByLabelText("More stories");
    expect(grid.textContent).toContain("Grid Item");
    expect(grid.textContent).toContain("Grid Item subtitle");
  });

  it("omits the Latest-list column (2-column hero row) when there are only enough items for lead + supporting", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({
      hero: [],
      news: [newsItem("n1", "Lead Story"), newsItem("n2", "Support One"), newsItem("n3", "Support Two")],
    });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByText("Lead Story")).toBeInTheDocument());
    expect(screen.getByText("Support Two")).toBeInTheDocument();
    expect(screen.queryByLabelText("Latest news")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("More stories")).not.toBeInTheDocument();
  });

  it("shows the empty state, not a hand-rolled dashed box, when there are zero news items", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });
    render(<DashboardView />);
    await waitFor(() => expect(screen.getByText("No news right now.")).toBeInTheDocument());
  });

  it("never auto-advances the hero under prefers-reduced-motion", async () => {
    const matchMediaMock = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("prefers-reduced-motion"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    vi.stubGlobal("matchMedia", matchMediaMock);
    vi.useFakeTimers();

    vi.mocked(api.getDashboard).mockResolvedValue({
      hero: [
        { id: "h1", title: "Slide One", subtitle: "", cta_label: "", cta_url: "", image_url: "", alt_text: "", display_area: "Hero", published_at: "2026-06-01" },
        { id: "h2", title: "Slide Two", subtitle: "", cta_label: "", cta_url: "", image_url: "", alt_text: "", display_area: "Hero", published_at: "2026-06-01" },
      ],
      news: [],
    });

    render(<DashboardView />);
    await vi.waitFor(() => expect(screen.getByText("Slide One")).toBeInTheDocument());

    vi.advanceTimersByTime(30000);
    expect(screen.getByText("Slide One")).toBeInTheDocument();
    expect(screen.queryByText("Slide Two")).not.toBeInTheDocument();

    vi.useRealTimers();
    vi.unstubAllGlobals();
  });
});
