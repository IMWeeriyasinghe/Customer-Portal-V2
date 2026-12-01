import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useUrlSubtab } from "../lib/useUrlSubtab";

let params = new URLSearchParams();
vi.mock("next/navigation", () => ({ useSearchParams: () => params }));

const VALUES = ["users", "lookup", "effective"] as const;

function visit(search: string) {
  window.history.replaceState(null, "", `/admin${search}`);
  params = new URLSearchParams(search);
}

describe("useUrlSubtab", () => {
  beforeEach(() => visit("?tab=access"));

  it("opens the linked sub-tab on the first render and leaves the link unchanged", () => {
    visit("?tab=access&acctab=lookup");
    const { result } = renderHook(() => useUrlSubtab("acctab", VALUES, "users"));
    expect(result.current[0]).toBe("lookup");
    expect(window.location.search).toBe("?tab=access&acctab=lookup");
  });

  it("uses the default for a missing or unknown value without changing the URL", () => {
    expect(renderHook(() => useUrlSubtab("acctab", VALUES, "users")).result.current[0]).toBe("users");
    expect(window.location.search).toBe("?tab=access");
    visit("?tab=access&acctab=nope");
    expect(renderHook(() => useUrlSubtab("acctab", VALUES, "users")).result.current[0]).toBe("users");
  });

  it("follows a later navigation", () => {
    const view = renderHook(() => useUrlSubtab("acctab", VALUES, "users"));
    visit("?tab=access&acctab=effective");
    view.rerender();
    expect(view.result.current[0]).toBe("effective");
    expect(window.location.search).toBe("?tab=access&acctab=effective");
  });

  it("writes a change back, keeps other parameters, and can then follow the original link again", () => {
    visit("?tab=access&acctab=lookup&q=a");
    const view = renderHook(() => useUrlSubtab("acctab", VALUES, "users"));
    act(() => view.result.current[1]("users"));
    expect(window.location.search).toBe("?tab=access&acctab=users&q=a");
    params = new URLSearchParams(window.location.search);
    view.rerender();
    visit("?tab=access&acctab=lookup");
    view.rerender();
    expect(view.result.current[0]).toBe("lookup");
  });
});
