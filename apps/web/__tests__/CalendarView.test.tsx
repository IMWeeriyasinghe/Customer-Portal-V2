import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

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
    errorCode: string;
    constructor(status: number, message: string, errorCode = "unknown") {
      super(message);
      this.status = status;
      this.errorCode = errorCode;
    }
  },
  api: {
    getCalendarHolidays: vi.fn(),
  },
}));

import { api } from "@/lib/api";
import { CalendarView } from "@/components/CalendarView";

const mockHolidays = [
  { date: "2026-01-01", name: "Duruthu Full Moon Poya Day", category: "poya" },
  { date: "2026-02-04", name: "Independence Day", category: "independence" },
];

describe("CalendarView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows an honest empty state when the holiday feed is not configured", async () => {
    vi.mocked(api.getCalendarHolidays).mockResolvedValue({
      year: 2026,
      configured: false,
      holidays: [],
      error: null,
      fetched_at: null,
    });

    render(<CalendarView />);

    await waitFor(() =>
      expect(screen.getByText("Public holiday calendar is not configured in this environment.")).toBeInTheDocument()
    );
  });

  it("renders the month grid, legend and upcoming list when configured", async () => {
    vi.mocked(api.getCalendarHolidays).mockResolvedValue({
      year: 2026,
      configured: true,
      holidays: mockHolidays,
      error: null,
      fetched_at: "2026-08-19T00:00:00Z",
    });

    render(<CalendarView />);

    await waitFor(() => expect(screen.getByText("Upcoming public holidays")).toBeInTheDocument());
    expect(screen.getByText("Duruthu Full Moon Poya Day")).toBeInTheDocument();
    expect(screen.getByText("Independence Day")).toBeInTheDocument();
    expect(screen.getByText("Poya / Vesak")).toBeInTheDocument();
  });

  it("navigates months with Prev/Next and jumps back with Today", async () => {
    vi.mocked(api.getCalendarHolidays).mockResolvedValue({
      year: 2026,
      configured: true,
      holidays: mockHolidays,
      error: null,
      fetched_at: "2026-08-19T00:00:00Z",
    });

    render(<CalendarView />);
    await waitFor(() => expect(screen.getByText("Upcoming public holidays")).toBeInTheDocument());

    const monthHeading = screen.getByRole("heading", { name: /\d{4}$/ });
    const initialMonth = monthHeading.textContent;

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Next month" }));
    expect(screen.getByRole("heading", { name: /\d{4}$/ }).textContent).not.toBe(initialMonth);

    await user.click(screen.getByRole("button", { name: "Today" }));
    expect(screen.getByRole("heading", { name: /\d{4}$/ }).textContent).toBe(initialMonth);
  });

  it("shows a retry-capable error state when the feed fetch fails", async () => {
    vi.mocked(api.getCalendarHolidays).mockResolvedValue({
      year: 2026,
      configured: true,
      holidays: [],
      error: "Could not reach the holiday calendar feed",
      fetched_at: null,
    });

    render(<CalendarView />);

    await waitFor(() => expect(screen.getByText("Could not reach the holiday calendar feed")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("retries the fetch when Retry is clicked", async () => {
    // headers is a fresh object identity every render (lib/useAuth.ts), so
    // the fetch effect can legitimately re-fire more than once before the
    // user acts - this mock only flips to success once told to, rather
    // than assuming an exact call count.
    let succeed = false;
    vi.mocked(api.getCalendarHolidays).mockImplementation(() =>
      Promise.resolve(
        succeed
          ? { year: 2026, configured: true, holidays: mockHolidays, error: null, fetched_at: "2026-08-19T00:00:00Z" }
          : { year: 2026, configured: true, holidays: [], error: "boom", fetched_at: null }
      )
    );

    render(<CalendarView />);
    await waitFor(() => expect(screen.getByText("boom")).toBeInTheDocument());

    succeed = true;
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => expect(screen.getByText("Independence Day")).toBeInTheDocument());
  });
});
