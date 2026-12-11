import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SyncStatusOverview } from "@/components/admin/SyncStatusOverview";
import { api, ApiError, type SyncStatus } from "@/lib/api";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { getSyncStatus: vi.fn() } };
});

const HEADERS = { Authorization: "Bearer x" };
// Browser clock is 10 minutes BEHIND the server: the countdown must use server time.
const BROWSER_NOW = new Date("2026-12-11T13:00:00Z").getTime();
const SERVER_NOW = "2026-12-11T13:10:00Z";

function status(over: Partial<SyncStatus> = {}): SyncStatus {
  return {
    now: SERVER_NOW, timezone: "UTC", scheduler_enabled: true, scheduler_status: "active",
    bamboo_configured: true, scheduled_mode: "LIVE", cron_hour: "0,6,12,18", cron_minute: "0",
    config_fallback: false, schedule_description: "Every 6 hours at 00:00, 06:00, 12:00 and 18:00 UTC",
    effective_schedule_description: "Every 6 hours at 00:00, 06:00, 12:00 and 18:00 UTC",
    next_run_at: "2026-12-11T13:10:05Z", previous_scheduled_at: "2026-12-11T12:00:00Z",
    delayed: false, delayed_grace_minutes: 15, running: false, lock_held: false, lock_acquired_at: null,
    lock_holder: null, current_run: null,
    last_successful_refresh: {
      id: "a", status: "SUCCESS", mode: "LIVE", source: "scheduled",
      started_at: "2026-12-11T12:00:01Z", completed_at: "2026-12-11T12:02:01Z", duration_seconds: 120,
    },
    last_attempt: null, last_dry_run: null, last_failure: null, last_completed: null,
    last_duration_seconds: 120, last_outcome: "SUCCESS", state: "ok", ...over,
  };
}

async function flush() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.useFakeTimers();
  vi.setSystemTime(BROWSER_NOW);
});
afterEach(() => vi.useRealTimers());

describe("SyncStatusOverview", () => {
  it("does not fetch until active", () => {
    render(<SyncStatusOverview headers={HEADERS} active={false} reloadKey={0} />);
    expect(api.getSyncStatus).not.toHaveBeenCalled();
  });

  it("counts down every second using the server clock offset, without per-second fetches", async () => {
    vi.mocked(api.getSyncStatus).mockResolvedValue(status({ next_run_at: "2026-12-11T13:12:00Z" }));
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    // Server says 13:10:00, next at 13:12:00 -> 2 minutes (a raw browser clock would say 12 min).
    expect(screen.getByTestId("sync-countdown")).toHaveTextContent("2m 00s");
    await act(async () => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.getByTestId("sync-countdown")).toHaveTextContent("1m 57s");
    expect(api.getSyncStatus).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("sync-diagnostics")).toHaveTextContent("Every 6 hours at 00:00, 06:00, 12:00 and 18:00 UTC");
  });

  it("refetches every 60 s", async () => {
    vi.mocked(api.getSyncStatus).mockResolvedValue(status({ next_run_at: "2026-12-11T18:00:00Z" }));
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    await act(async () => {
      vi.advanceTimersByTime(60_000);
    });
    await flush();
    expect(api.getSyncStatus).toHaveBeenCalledTimes(2);
  });

  it("refetches when the countdown reaches zero, with backoff rather than every tick", async () => {
    // next run 5 s after the first server now; the server clock advances with the fake timers
    const SKEW = new Date(SERVER_NOW).getTime() - BROWSER_NOW;
    vi.mocked(api.getSyncStatus).mockImplementation(async () =>
      status({ now: new Date(Date.now() + SKEW).toISOString() }),
    );
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    expect(api.getSyncStatus).toHaveBeenCalledTimes(1);
    await act(async () => {
      vi.advanceTimersByTime(5000);
    });
    await flush();
    expect(api.getSyncStatus).toHaveBeenCalledTimes(2); // zero reached -> one refetch
    await act(async () => {
      vi.advanceTimersByTime(4000);
    });
    await flush();
    expect(api.getSyncStatus).toHaveBeenCalledTimes(2); // still within the 5 s backoff
    await act(async () => {
      vi.advanceTimersByTime(2000);
    });
    await flush();
    expect(api.getSyncStatus).toHaveBeenCalledTimes(3);
    expect(screen.getByTestId("sync-countdown")).toHaveTextContent("Due now");
  });

  it("shows paused with no next refresh and no countdown", async () => {
    vi.mocked(api.getSyncStatus).mockResolvedValue(
      status({
        scheduler_enabled: false, scheduler_status: "paused", state: "paused", next_run_at: null,
        previous_scheduled_at: null, schedule_description: "Automatic synchronisation paused",
        refresh_frequency: "Every 6 hours",
      }),
    );
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    expect(screen.getByRole("heading", { name: "Automatic synchronisation paused" })).toBeInTheDocument();
    expect(screen.getByTestId("sync-next")).toHaveTextContent("Next refresh: Not scheduled");
    expect(screen.getByTestId("sync-countdown")).toHaveTextContent("Not scheduled");
    expect(screen.queryByTestId("sync-cycle-progress")).toBeNull();
    expect(screen.queryByTestId("sync-countdown-sr")).toBeNull();
    expect(screen.getByTestId("sync-state")).toHaveTextContent("Paused");
  });

  it.each([
    ["Every 30 minutes", "*", "0,30", "2026-12-11T13:30:00Z", "2026-12-11T13:00:00Z", "20m 00s", 33],
    ["Every 6 hours", "0,6,12,18", "0", "2026-12-11T18:00:00Z", "2026-12-11T12:00:00Z", "4h 50m 00s", 19],
  ])("shows %s from the server config with countdown and cycle progress", async (freq, hour, minute, next, prev, cd, pct) => {
    vi.mocked(api.getSyncStatus).mockResolvedValue(
      status({ refresh_frequency: freq, cron_hour: hour, cron_minute: minute, next_run_at: next, previous_scheduled_at: prev }),
    );
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    expect(screen.getByTestId("sync-schedule")).toHaveTextContent(freq);
    expect(screen.getByTestId("sync-countdown")).toHaveTextContent(cd);
    expect(screen.getByTestId("sync-countdown")).toHaveAttribute("aria-live", "off");
    expect(screen.getByTestId("sync-countdown-sr")).toHaveAttribute("aria-live", "polite");
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", String(pct));
    expect(screen.getByTestId("sync-state")).toHaveTextContent("On schedule");
    expect(screen.getByTestId("sync-health")).toHaveTextContent("Healthy");
    // Status shown once: no duplicate state banners.
    expect(screen.getAllByRole("status")).toHaveLength(1);
  });

  it("screen-reader countdown text changes at most once a minute", async () => {
    vi.mocked(api.getSyncStatus).mockResolvedValue(status({ next_run_at: "2026-12-11T13:15:00Z" }));
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    const before = screen.getByTestId("sync-countdown-sr").textContent;
    await act(async () => {
      vi.advanceTimersByTime(5000);
    });
    expect(screen.getByTestId("sync-countdown-sr").textContent).toBe(before);
    expect(before).toBe("Next refresh in 5 minutes.");
  });

  it("shows a running state", async () => {
    vi.mocked(api.getSyncStatus).mockResolvedValueOnce(
      status({
        state: "running", running: true,
        current_run: {
          id: "r", status: "RUNNING", mode: "LIVE", source: "manual",
          started_at: "2026-12-11T13:08:00Z", completed_at: null, duration_seconds: null,
        },
      }),
    );
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    expect(screen.getByTestId("sync-state")).toHaveTextContent("Running now");
    expect(screen.getByTestId("sync-running")).toHaveTextContent("Running");
    expect(screen.getByTestId("sync-state-detail")).toHaveTextContent(/Live · Manual run in progress/);
    expect(screen.getByTestId("sync-diagnostics")).not.toBeVisible();
  });

  it("auto-expands diagnostics for an active failure and shows only the safe summary", async () => {
    vi.mocked(api.getSyncStatus).mockResolvedValueOnce(
      status({
        state: "failed", last_outcome: "FAILED",
        last_completed: {
          id: "f", status: "FAILED", mode: "LIVE", source: "scheduled", started_at: "2026-12-11T12:00:01Z",
          completed_at: "2026-12-11T12:01:00Z", duration_seconds: 59,
        },
        last_failure: {
          id: "f", status: "FAILED", mode: "LIVE", source: "scheduled", started_at: "2026-12-11T12:00:01Z",
          completed_at: "2026-12-11T12:01:00Z", duration_seconds: 59,
          error_preview: "Database constraint conflict while saving employee data",
        },
      }),
    );
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    expect(screen.getByTestId("sync-state")).toHaveTextContent("Last run failed");
    expect(screen.getByTestId("sync-health")).toHaveTextContent("Failing");
    expect(screen.getByTestId("sync-diagnostics-toggle")).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("sync-diagnostics")).toBeVisible();
    expect(screen.getAllByText(/Database constraint conflict while saving employee data/).length).toBeGreaterThan(0);
    const text = screen.getByTestId("sync-status-overview").textContent ?? "";
    for (const leak of ["IntegrityError", "UQ_", "dbo.", "INSERT INTO", "Traceback", "@"]) expect(text).not.toContain(leak);
  });

  it("auto-expands diagnostics for a delayed slot", async () => {
    vi.mocked(api.getSyncStatus).mockResolvedValueOnce(status({ state: "delayed", delayed: true }));
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    expect(screen.getByTestId("sync-state")).toHaveTextContent("Delayed");
    expect(screen.getByTestId("sync-state-detail")).toHaveTextContent(/has not started/);
    expect(screen.getByTestId("sync-diagnostics-toggle")).toHaveAttribute("aria-expanded", "true");
  });

  it("an old failure followed by successes looks healthy; diagnostics collapsed and toggleable", async () => {
    const ok = {
      id: "s", status: "SUCCESS", mode: "LIVE", source: "scheduled", started_at: "2026-12-11T12:00:01Z",
      completed_at: "2026-12-11T12:02:01Z", duration_seconds: 120,
    };
    vi.mocked(api.getSyncStatus).mockResolvedValue(
      status({
        last_completed: ok, last_attempt: ok,
        last_failure: {
          id: "old", status: "FAILED", mode: "LIVE", source: "scheduled", started_at: "2026-12-09T06:00:01Z",
          completed_at: "2026-12-09T06:01:00Z", duration_seconds: 59, error_preview: "BambooHR request timed out",
        },
      }),
    );
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    expect(screen.getByTestId("sync-state")).toHaveTextContent("On schedule");
    expect(screen.getByTestId("sync-health")).toHaveTextContent("Healthy");
    expect(screen.queryByTestId("sync-state-detail")).toBeNull();
    const toggle = screen.getByRole("button", { name: "Diagnostics" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByTestId("sync-diagnostics")).not.toBeVisible();
    expect(screen.getByTestId("sync-historical-note")).toHaveTextContent("Earlier failure since resolved");
    await act(async () => {
      fireEvent.click(toggle);
    });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("sync-diagnostics")).toBeVisible();
    expect(screen.getByTestId("sync-last-failure")).toHaveTextContent("Historical - later runs completed successfully.");
  });

  it("is honest when the schedule cannot be loaded", async () => {
    vi.mocked(api.getSyncStatus).mockRejectedValue(new ApiError(500, "Server error"));
    render(<SyncStatusOverview headers={HEADERS} active reloadKey={0} />);
    await flush();
    expect(screen.getByText("Schedule unavailable")).toBeInTheDocument();
  });
});
