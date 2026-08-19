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
    getMe: vi.fn(),
  },
}));

import { api } from "@/lib/api";
import { DashboardView } from "@/components/DashboardView";

describe("DashboardView", () => {
  beforeEach(() => {
    vi.mocked(api.getDashboard).mockReset();
    vi.mocked(api.getMe).mockReset();
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u1",
      email: "user@example.com",
      display_name: "Test User",
      is_portal_admin: false,
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_USER", manager_scope: null }],
      visible_client_count: 1,
      visible_employee_count: 4,
    });
  });

  it("renders the hero announcement and news items when present", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({
      hero: [{ id: "h1", title: "Welcome Back", subtitle: "Great to see you", cta_label: "", cta_url: "", image_url: "", display_area: "Hero" }],
      news: [{ id: "n1", title: "New feature", subtitle: "Details here", cta_label: "", cta_url: "", image_url: "", display_area: "News" }],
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
    expect(screen.getByText("1")).toBeInTheDocument();
    expect(screen.getByText("Employee(s) visible to you")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
  });

  it("labels totals as 'Total clients'/'Total employees' for a Portal Admin", async () => {
    vi.mocked(api.getDashboard).mockResolvedValue({ hero: [], news: [] });
    vi.mocked(api.getMe).mockResolvedValue({
      user_id: "u1", email: "admin@example.com", display_name: "Admin", is_portal_admin: true,
      client_relationships: [], visible_client_count: 5, visible_employee_count: 42,
    });

    render(<DashboardView />);

    await waitFor(() => expect(screen.getByText("Total clients")).toBeInTheDocument());
    expect(screen.getByText("Total employees")).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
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
        { id: "h1", title: "Slide One", subtitle: "First", cta_label: "", cta_url: "", image_url: "", display_area: "Hero" },
        { id: "h2", title: "Slide Two", subtitle: "Second", cta_label: "", cta_url: "", image_url: "", display_area: "Hero" },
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
});
