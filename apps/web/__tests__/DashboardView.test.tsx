import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, fireEvent, cleanup, act } from "@testing-library/react";

vi.mock("@/lib/whatsNew/useWhatsNew", () => ({
  useWhatsNew: () => ({ data: undefined, unreadCount: 0, readOnly: false, acknowledge: vi.fn() }),
}));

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

  // Guarantee no fake-timer / global-stub state leaks into the next test
  // even if a timer-based test throws before its own cleanup line.
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    // A failed timer assertion skips the test's own mockRestore; never let a
    // setInterval/clearInterval spy (and its recorded calls) leak forward.
    for (const fn of [window.setInterval, window.clearInterval]) {
      if (vi.isMockFunction(fn)) fn.mockRestore();
    }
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
    // The dashboard can re-fetch once its request headers settle, which
    // remounts the carousel; wait until the fetch count is stable so the
    // dots clicked below are the ones actually on screen.
    let seen = -1;
    await waitFor(() => {
      const n = vi.mocked(api.getDashboard).mock.calls.length;
      const stable = n === seen;
      seen = n;
      expect(stable).toBe(true);
      expect(screen.getByText("Slide One")).toBeInTheDocument();
    });

    const dots = screen.getAllByRole("tab");
    expect(dots).toHaveLength(2);

    act(() => {
      dots[1].click();
    });
    await waitFor(() => expect(screen.getByText("Slide Two")).toBeInTheDocument());
  });

  function newsItem(id: string, title: string) {
    return {
      id, title, subtitle: `${title} subtitle`, cta_label: "", cta_url: "", image_url: "", alt_text: "",
      display_area: "News", published_at: "2026-06-01",
    };
  }

  function manyNews(n: number) {
    return Array.from({ length: n }, (_, i) => newsItem(`n${i + 1}`, `Story ${i + 1}`));
  }

  it("renders a single featured tile with no carousel controls and no rail for one news item (UAT parity)", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [newsItem("n1", "Only Story")] });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByText("Only Story")).toBeInTheDocument());

    const featured = screen.getByLabelText("Featured story");
    expect(featured).not.toHaveAttribute("aria-roledescription", "carousel");
    expect(screen.queryByLabelText("Latest news")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /story rotation/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Next story" })).not.toBeInTheDocument();
  });

  it("renders the featured carousel + up to 8 supporting tiles + a Latest rail for the remainder (UAT parity)", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: manyNews(11) });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByLabelText("Featured story")).toBeInTheDocument());

    const featured = screen.getByLabelText("Featured story");
    expect(featured).toHaveAttribute("aria-roledescription", "carousel");
    // Story 1 is featured; Stories 2-9 are the 8 supporting tiles; 10-11 land in the rail.
    expect(featured.textContent).toContain("Story 1");
    const tiles = screen.getAllByRole("button", { name: /^Feature story:/ });
    expect(tiles).toHaveLength(8);
    // Supporting tiles are Stories 2-9, in publish order, without gaps, and
    // never repeat the featured Story 1.
    expect(tiles.map((t) => (t.textContent ?? "").match(/Story (\d+)/)?.[1]))
      .toEqual(["2", "3", "4", "5", "6", "7", "8", "9"]);

    const rail = screen.getByLabelText("Latest news");
    expect(rail.textContent).toContain("Story 10");
    expect(rail.textContent).toContain("Story 11");
    expect(rail.textContent).not.toContain("Story 9");

    // <=7 posts show dots; 11 posts show the compact "N / total" counter.
    expect(screen.getByText("1 / 11")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Choose story" })).not.toBeInTheDocument();
  });

  it("renders exactly 8 supporting tiles and no rail when there are exactly 9 news items", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: manyNews(9) });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByLabelText("Featured story")).toBeInTheDocument());

    expect(screen.getAllByRole("button", { name: /^Feature story:/ })).toHaveLength(8);
    expect(screen.queryByLabelText("Latest news")).not.toBeInTheDocument();
  });

  it("renders only the available supporting tiles with no placeholder cards when fewer than 8 are eligible", async () => {
    // 6 items -> featured (Story 1) + 5 supporting tiles, no rail, no blanks.
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: manyNews(6) });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByLabelText("Featured story")).toBeInTheDocument());

    const tiles = screen.getAllByRole("button", { name: /^Feature story:/ });
    expect(tiles).toHaveLength(5);
    expect(tiles.map((t) => (t.textContent ?? "").match(/Story (\d+)/)?.[1]))
      .toEqual(["2", "3", "4", "5", "6"]);
    expect(screen.queryByLabelText("Latest news")).not.toBeInTheDocument();
  });

  it("never shows the same news item in both the featured slot and a supporting tile", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: manyNews(10) });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByLabelText("Featured story")).toBeInTheDocument());

    const featuredNum = (screen.getByLabelText("Featured story").textContent ?? "").match(/Story (\d+)/)?.[1];
    const tileNums = screen.getAllByRole("button", { name: /^Feature story:/ })
      .map((t) => (t.textContent ?? "").match(/Story (\d+)/)?.[1]);
    expect(tileNums).not.toContain(featuredNum);
    expect(new Set(tileNums).size).toBe(tileNums.length); // no duplicate tiles
  });

  it("shows individual dot indicators (not a counter) when there are 7 or fewer posts (UAT parity)", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: manyNews(4) });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByLabelText("Featured story")).toBeInTheDocument());

    const dotGroup = screen.getByRole("group", { name: "Choose story" });
    expect(dotGroup.querySelectorAll("button")).toHaveLength(4);
    expect(dotGroup.querySelector(".dash-news-navdot.is-active")).toHaveAttribute("aria-label", "Go to story 1");
    // 4 items -> featured (Story 1) + 3 compact tiles, no rail.
    expect(screen.getAllByRole("button", { name: /^Feature story:/ })).toHaveLength(3);
    expect(screen.queryByLabelText("Latest news")).not.toBeInTheDocument();
  });

  // The carousel-behaviour tests run on REAL timers for determinism: the
  // News auto-rotation interval is a real window.setInterval, so its
  // presence / teardown is asserted with spies (deterministic), and the
  // one end-to-end auto-advance check simply waits out a real 7s tick.
  async function renderNews(count: number) {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: manyNews(count) });
    render(<DashboardView />);
    await screen.findByLabelText("Featured story");
  }
  const featuredText = () => screen.getByLabelText("Featured story").textContent ?? "";
  const activeDotLabel = () =>
    screen
      .getByRole("group", { name: "Choose story" })
      .querySelector(".dash-news-navdot.is-active")
      ?.getAttribute("aria-label");

  it("the featured tile auto-advances on its own (real 7s tick) (UAT parity)", async () => {
    await renderNews(3);
    expect(featuredText()).toContain("Story 1");

    // One real rotation interval elapses -> next post is featured.
    await waitFor(() => expect(featuredText()).toContain("Story 2"), { timeout: 10000 });
    // ...and it keeps going.
    await waitFor(() => expect(featuredText()).toContain("Story 3"), { timeout: 10000 });
  }, 30000);

  it("previous / next controls change the featured post and update the pagination state, wrapping around (UAT parity)", async () => {
    await renderNews(4);
    // Manual controls only: stop the real 7 s auto-rotation first, or a slow
    // run can rotate the carousel between an action and its assertion.
    fireEvent.click(screen.getByRole("button", { name: "Pause story rotation" }));
    await screen.findByRole("button", { name: "Resume story rotation" });

    fireEvent.click(screen.getByRole("button", { name: "Next story" }));
    await waitFor(() => expect(featuredText()).toContain("Story 2"));
    expect(activeDotLabel()).toBe("Go to story 2");

    // Previous from the first item wraps to the last.
    fireEvent.click(screen.getByRole("button", { name: "Previous story" }));
    await waitFor(() => expect(featuredText()).toContain("Story 1"));
    fireEvent.click(screen.getByRole("button", { name: "Previous story" }));
    await waitFor(() => expect(featuredText()).toContain("Story 4"));
    expect(activeDotLabel()).toBe("Go to story 4");
  }, 15000);

  it("the pause control tears down the rotation timer and toggles state; resume rebuilds it (UAT parity)", async () => {
    const setSpy = vi.spyOn(window, "setInterval");
    const clearSpy = vi.spyOn(window, "clearInterval");
    await renderNews(3);

    // Running by default: the 7s rotation interval is registered, control
    // offers "Pause". The autoplay effect runs after the featured story
    // commits, so wait for React to flush it rather than asserting mid-commit.
    await waitFor(() => expect(setSpy).toHaveBeenCalledWith(expect.any(Function), 7000));
    expect(screen.getByRole("button", { name: "Pause story rotation" })).toHaveAttribute(
      "aria-pressed",
      "false"
    );

    // Pause -> interval torn down, control flips to "Resume" (pressed),
    // and no new rotation interval is registered while paused.
    setSpy.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Pause story rotation" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Resume story rotation" })).toHaveAttribute(
        "aria-pressed",
        "true"
      )
    );
    expect(setSpy).not.toHaveBeenCalledWith(expect.any(Function), 7000);

    // Resume -> a fresh rotation interval is registered again.
    fireEvent.click(screen.getByRole("button", { name: "Resume story rotation" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Pause story rotation" })).toHaveAttribute(
        "aria-pressed",
        "false"
      )
    );
    expect(setSpy).toHaveBeenCalledWith(expect.any(Function), 7000);

    setSpy.mockRestore();
    clearSpy.mockRestore();
  }, 15000);

  it("clicking a compact tile promotes it into the featured slot (UAT parity)", async () => {
    await renderNews(4);

    const tileForStory3 = screen
      .getAllByRole("button", { name: /^Feature story:/ })
      .find((el) => el.textContent?.includes("Story 3"));
    expect(tileForStory3).toBeTruthy();
    fireEvent.click(tileForStory3!);

    await waitFor(() => expect(featuredText()).toContain("Story 3"), { timeout: 5000 });
    // The now-featured story is no longer offered as a compact tile.
    expect(
      screen.getAllByRole("button", { name: /^Feature story:/ }).map((t) => t.textContent).join(" ")
    ).not.toContain("Story 3");
  }, 15000);

  it("does not register a rotation timer under prefers-reduced-motion, and hides the pause control (UAT parity)", async () => {
    const matchMediaMock = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("prefers-reduced-motion"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }));
    vi.stubGlobal("matchMedia", matchMediaMock);
    const setSpy = vi.spyOn(window, "setInterval");
    await renderNews(3);

    // Autoplay effect returns early under reduced motion - the 7s
    // rotation interval is never registered, and no play/pause control is
    // offered - but manual navigation stays available.
    expect(setSpy).not.toHaveBeenCalledWith(expect.any(Function), 7000);
    expect(screen.queryByRole("button", { name: /story rotation/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next story" })).toBeInTheDocument();
    // And it does not move on its own across a real rotation interval.
    await new Promise((r) => setTimeout(r, 250));
    expect(featuredText()).toContain("Story 1");

    setSpy.mockRestore();
  }, 15000);

  it("clears the News auto-rotation timer on unmount (no post-unmount timer work)", async () => {
    await renderNews(3);
    const clearSpy = vi.spyOn(window, "clearInterval");

    cleanup();
    expect(clearSpy).toHaveBeenCalled();

    clearSpy.mockRestore();
  }, 15000);

  it("preserves role-aware dashboard metric cards alongside the reworked News section", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: manyNews(9) });

    render(<DashboardView />);
    await waitFor(() => expect(screen.getByLabelText("Featured story")).toBeInTheDocument());

    // The represented-client / team-member metric cards from the prior
    // closure work are untouched by the News rework.
    expect(screen.getByText("Active Team Members in Your Scope")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.getByText("News & updates")).toBeInTheDocument();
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
