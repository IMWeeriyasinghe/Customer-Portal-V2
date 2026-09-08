import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SyncHistoryPanel } from "@/components/admin/SyncHistoryPanel";
import { api, type PagedResult, type SyncRun } from "@/lib/api";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { listSyncRunsPaged: vi.fn() } };
});

const HEADERS = { Authorization: "Bearer x" };

function run(id: string, over: Partial<SyncRun> = {}): SyncRun {
  return {
    id, correlation_id: "c", status: "SUCCESS", mode: "LIVE", source: "scheduled",
    started_at: "2026-08-24T06:00:00Z", completed_at: "2026-08-24T06:01:13Z",
    step_results: {}, sanitized_error: "", ...over,
  } as SyncRun;
}
const page = (items: SyncRun[], nextCursor: string | null = null): PagedResult<SyncRun> => ({
  items, totalCount: null, totalPages: null, page: null, nextCursor,
});

beforeEach(() => vi.clearAllMocks());

describe("SyncHistoryPanel", () => {
  it("does not fetch until it becomes active", () => {
    render(<SyncHistoryPanel headers={HEADERS} active={false} reloadKey={0} />);
    expect(api.listSyncRunsPaged).not.toHaveBeenCalled();
  });

  it("keyset-paginates: Next passes the cursor, Prev walks back, a filter change resets to page 1", async () => {
    vi.mocked(api.listSyncRunsPaged)
      .mockResolvedValueOnce(page([run("aaaaaaaa-1")], "CURSOR_P2"))
      .mockResolvedValueOnce(page([run("cccccccc-3")], null))
      .mockResolvedValueOnce(page([run("aaaaaaaa-1")], "CURSOR_P2"))
      .mockResolvedValueOnce(page([run("dddddddd-4", { status: "FAILED" })], null));

    render(<SyncHistoryPanel headers={HEADERS} active reloadKey={0} />);
    await waitFor(() => expect(screen.getByText("aaaaaaaa")).toBeInTheDocument());
    expect(api.listSyncRunsPaged).toHaveBeenLastCalledWith(HEADERS, { cursor: null, limit: 25, status: undefined });

    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    await waitFor(() => expect(screen.getByText("cccccccc")).toBeInTheDocument());
    expect(api.listSyncRunsPaged).toHaveBeenLastCalledWith(HEADERS, { cursor: "CURSOR_P2", limit: 25, status: undefined });
    expect(screen.getByText(/Page 2/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Previous/ }));
    await waitFor(() =>
      expect(api.listSyncRunsPaged).toHaveBeenLastCalledWith(HEADERS, { cursor: null, limit: 25, status: undefined }),
    );

    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "FAILED" } });
    await waitFor(() =>
      expect(api.listSyncRunsPaged).toHaveBeenLastCalledWith(HEADERS, { cursor: null, limit: 25, status: "FAILED" }),
    );
  });

  it("renders friendly labels + a dash duration for a still-running run", async () => {
    vi.mocked(api.listSyncRunsPaged).mockResolvedValue(
      page([run("eeeeeeee-5", { source: "manual", mode: "DRY_RUN", status: "RUNNING", completed_at: null })]),
    );
    render(<SyncHistoryPanel headers={HEADERS} active reloadKey={0} />);
    const table = () => within(screen.getByRole("table"));
    await waitFor(() => expect(table().getByText("Manual")).toBeInTheDocument());
    expect(table().getByText("Dry Run")).toBeInTheDocument();
    expect(table().getByText("Running")).toBeInTheDocument();
    expect(table().getAllByText("—").length).toBeGreaterThanOrEqual(1);
  });

  it("shows an inline error + Retry, then recovers", async () => {
    vi.mocked(api.listSyncRunsPaged).mockRejectedValueOnce(new Error("boom"));
    render(<SyncHistoryPanel headers={HEADERS} active reloadKey={0} />);
    await waitFor(() => expect(screen.getByText(/Could not load sync runs/)).toBeInTheDocument());
    vi.mocked(api.listSyncRunsPaged).mockResolvedValue(page([run("ffffffff-6")]));
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByText("ffffffff")).toBeInTheDocument());
  });
});
