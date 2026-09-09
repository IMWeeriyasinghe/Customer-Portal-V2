import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";

import type { PagedResult } from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

function paged<T>(items: T[], over: Partial<PagedResult<T>> = {}): PagedResult<T> {
  return { items, totalCount: items.length, totalPages: 1, page: 1, nextCursor: null, ...over };
}

describe("useServerTable", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/admin");
  });

  it("fetches the first page and exposes rows / loading", async () => {
    const fetcher = vi.fn().mockResolvedValue(paged([{ id: "1" }, { id: "2" }]));
    const { result } = renderHook(() =>
      useServerTable<{ id: string }>({ urlKey: "users", fetcher }),
    );

    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.rows).toHaveLength(2));
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(fetcher.mock.calls[0][0]).toMatchObject({ page: 1, q: "", dir: "desc" });
  });

  it("debounces the search term and resets to page 1", async () => {
    const fetcher = vi.fn(async (q: ServerTableQuery) => paged([{ id: q.q || "none" }]));
    const { result } = renderHook(() =>
      useServerTable<{ id: string }>({ urlKey: "users", fetcher, debounceMs: 20 }),
    );
    await waitFor(() => expect(result.current.rows).toHaveLength(1));

    act(() => result.current.setPage(3));
    await waitFor(() => expect(result.current.page).toBe(3));

    act(() => result.current.setQ("nadia"));
    // not applied synchronously
    expect(fetcher.mock.calls.at(-1)?.[0].q).not.toBe("nadia");
    await waitFor(() => expect(fetcher.mock.calls.at(-1)?.[0].q).toBe("nadia"));
    expect(result.current.page).toBe(1);
  });

  it("toggleSort flips direction on the same column and switches column otherwise", async () => {
    const fetcher = vi.fn().mockResolvedValue(paged<{ id: string }>([]));
    const { result } = renderHook(() =>
      useServerTable<{ id: string }>({
        urlKey: "users",
        fetcher,
        defaultSort: { col: "email", dir: "asc" },
      }),
    );
    await waitFor(() => expect(fetcher).toHaveBeenCalled());

    act(() => result.current.toggleSort("email"));
    await waitFor(() => expect(result.current.dir).toBe("desc"));

    act(() => result.current.toggleSort("display_name"));
    await waitFor(() => expect(result.current.sort).toBe("display_name"));
    expect(result.current.dir).toBe("asc");
  });

  it("round-trips sort + filter + page through the URL query string", async () => {
    const fetcher = vi.fn().mockResolvedValue(paged<{ id: string }>([]));
    const { result } = renderHook(() =>
      useServerTable<{ id: string }>({
        urlKey: "rel",
        fetcher,
        filterKeys: ["status"],
      }),
    );
    await waitFor(() => expect(fetcher).toHaveBeenCalled());

    act(() => result.current.setFilter("status", "ACTIVE"));
    act(() => result.current.toggleSort("client_name", { firstDir: "asc" }));
    await waitFor(() => {
      const p = new URLSearchParams(window.location.search);
      return (
        p.get("rel.status") === "ACTIVE" &&
        p.get("rel.sort") === "client_name" &&
        p.get("rel.dir") === "asc"
      );
    });
    expect(new URLSearchParams(window.location.search).get("rel.status")).toBe("ACTIVE");
  });

  it("keyset mode pages forward via nextCursor and back via the cursor stack", async () => {
    const fetcher = vi.fn(async (q: ServerTableQuery) => {
      if (q.cursor === null) return paged([{ id: "a" }], { nextCursor: "cur1", totalPages: null });
      if (q.cursor === "cur1") return paged([{ id: "b" }], { nextCursor: null, totalPages: null });
      return paged<{ id: string }>([]);
    });
    const { result } = renderHook(() =>
      useServerTable<{ id: string }>({ urlKey: "audit", fetcher, mode: "keyset" }),
    );
    await waitFor(() => expect(result.current.rows).toEqual([{ id: "a" }]));
    expect(result.current.hasNext).toBe(true);

    act(() => result.current.nextPage());
    await waitFor(() => expect(result.current.rows).toEqual([{ id: "b" }]));
    expect(result.current.hasNext).toBe(false);
    expect(result.current.hasPrev).toBe(true);

    act(() => result.current.prevPage());
    await waitFor(() => expect(result.current.rows).toEqual([{ id: "a" }]));
  });

  it("mutateRow / removeRow splice the current page with no refetch", async () => {
    const fetcher = vi.fn().mockResolvedValue(paged([{ id: "1", active: true }, { id: "2", active: true }]));
    const { result } = renderHook(() =>
      useServerTable<{ id: string; active: boolean }>({ urlKey: "users", fetcher }),
    );
    await waitFor(() => expect(result.current.rows).toHaveLength(2));

    act(() => result.current.mutateRow((r) => r.id === "1", (r) => ({ ...r, active: false })));
    expect(result.current.rows[0]).toEqual({ id: "1", active: false });

    act(() => result.current.removeRow((r) => r.id === "2"));
    expect(result.current.rows).toHaveLength(1);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
