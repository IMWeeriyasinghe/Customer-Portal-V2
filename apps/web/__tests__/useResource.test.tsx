import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";

import {
  clearResource,
  invalidateResource,
  mutateResource,
  useResource,
} from "@/lib/useResource";

describe("useResource", () => {
  beforeEach(() => {
    ["r:a", "r:b", "r:dedupe"].forEach(clearResource);
  });

  it("fetches once and exposes data / loading", async () => {
    const fetcher = vi.fn().mockResolvedValue([1, 2, 3]);
    const { result } = renderHook(() => useResource("r:a", fetcher));

    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.data).toEqual([1, 2, 3]));
    expect(result.current.loading).toBe(false);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("two subscribers of the same key share one in-flight fetch", async () => {
    let resolveFn: (v: number[]) => void = () => {};
    const fetcher = vi.fn(() => new Promise<number[]>((res) => (resolveFn = res)));

    const a = renderHook(() => useResource("r:dedupe", fetcher));
    const b = renderHook(() => useResource("r:dedupe", fetcher));
    expect(fetcher).toHaveBeenCalledTimes(1);

    await act(async () => {
      resolveFn([9]);
      await Promise.resolve();
    });
    await waitFor(() => expect(a.result.current.data).toEqual([9]));
    expect(b.result.current.data).toEqual([9]);
  });

  it("mutate() transforms the cached value with no fetch and notifies subscribers", async () => {
    const fetcher = vi.fn().mockResolvedValue([{ id: "1", n: 1 }]);
    const { result } = renderHook(() => useResource<{ id: string; n: number }[]>("r:b", fetcher));
    await waitFor(() => expect(result.current.data).toEqual([{ id: "1", n: 1 }]));

    act(() => {
      mutateResource<{ id: string; n: number }[]>("r:b", (prev) =>
        (prev ?? []).map((x) => (x.id === "1" ? { ...x, n: 99 } : x)),
      );
    });
    expect(result.current.data).toEqual([{ id: "1", n: 99 }]);
    expect(fetcher).toHaveBeenCalledTimes(1); // no extra fetch
  });

  it("invalidateResource() triggers exactly one background refetch for a live subscriber", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(["v1"])
      .mockResolvedValueOnce(["v2"]);
    const { result } = renderHook(() => useResource("r:a", fetcher));
    await waitFor(() => expect(result.current.data).toEqual(["v1"]));

    act(() => invalidateResource("r:a"));
    await waitFor(() => expect(result.current.data).toEqual(["v2"]));
    expect(fetcher).toHaveBeenCalledTimes(2);
  });
});
