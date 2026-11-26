import { describe, it, expect, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";

import { useMutation } from "@/lib/useMutation";

describe("useMutation", () => {
  it("sets pendingId synchronously, then clears it and reports success", async () => {
    const { result } = renderHook(() => useMutation());
    let resolveFn: (v: string) => void = () => {};
    const fn = () => new Promise<string>((res) => (resolveFn = res));

    let p: Promise<void>;
    act(() => {
      p = result.current.run("row-1", fn);
    });
    // pending is visible immediately, before the request resolves
    expect(result.current.pendingId).toBe("row-1");
    expect(result.current.isPending).toBe(true);

    await act(async () => {
      resolveFn("ok");
      await p;
    });
    expect(result.current.pendingId).toBeNull();
    expect(result.current.succeededId).toBe("row-1");
    expect(result.current.error).toBeNull();
  });

  it("ignores a second run for the same id while one is in flight (double-submit guard)", async () => {
    const { result } = renderHook(() => useMutation());
    const fn = vi.fn(() => new Promise<void>(() => {})); // never resolves

    act(() => {
      void result.current.run("row-1", fn);
      void result.current.run("row-1", fn);
      void result.current.run("row-1", fn);
    });
    expect(fn).toHaveBeenCalledTimes(1);
  });

  it("on failure keeps no success and exposes an inline error for that id; other ids unaffected", async () => {
    const { result } = renderHook(() => useMutation());
    const onSuccess = vi.fn();

    await act(async () => {
      await result.current.run("row-1", () => Promise.reject(new Error("nope")), { onSuccess });
    });
    expect(onSuccess).not.toHaveBeenCalled();
    expect(result.current.error).toEqual({ id: "row-1", message: "nope" });
    expect(result.current.succeededId).toBeNull();

    // a mutation on a different row does not carry the previous error
    await act(async () => {
      await result.current.run("row-2", () => Promise.resolve("fine"));
    });
    expect(result.current.error).toEqual({ id: "row-1", message: "nope" });
    expect(result.current.succeededId).toBe("row-2");
  });

  it("passes the resolved value to onSuccess", async () => {
    const { result } = renderHook(() => useMutation());
    const onSuccess = vi.fn();
    await act(async () => {
      await result.current.run("row-1", () => Promise.resolve({ id: "row-1", roles: ["x"] }), { onSuccess });
    });
    expect(onSuccess).toHaveBeenCalledWith({ id: "row-1", roles: ["x"] });
  });
});
