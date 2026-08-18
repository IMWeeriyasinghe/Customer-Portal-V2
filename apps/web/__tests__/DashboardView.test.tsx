import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

vi.mock("@/lib/useAccessToken", () => ({
  useAccessToken: () => ({ token: "fake-token", loading: false, error: null }),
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
});
