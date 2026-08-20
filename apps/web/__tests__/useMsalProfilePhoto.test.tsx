import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";

const mockAcquireTokenSilent = vi.fn();
const mockGetActiveAccount = vi.fn();
const mockGetAllAccounts = vi.fn();

vi.mock("@/lib/msal", () => ({
  get msalInstance() {
    return {
      acquireTokenSilent: mockAcquireTokenSilent,
      getActiveAccount: mockGetActiveAccount,
      getAllAccounts: mockGetAllAccounts,
    };
  },
}));

import { useMsalProfilePhoto } from "@/lib/useMsalProfilePhoto";

// A fresh homeAccountId per test - the hook's module-level fetch cache is
// keyed by this id, so reusing one across tests would make a later test
// see an earlier test's cached (mocked) result instead of exercising its
// own mock.
let accountCounter = 0;
function freshAccount() {
  accountCounter += 1;
  return { homeAccountId: `home-${accountCounter}` };
}

describe("useMsalProfilePhoto", () => {
  const realFetch = global.fetch;
  let account: { homeAccountId: string };

  beforeEach(() => {
    vi.clearAllMocks();
    account = freshAccount();
    mockGetActiveAccount.mockReturnValue(account);
    mockGetAllAccounts.mockReturnValue([account]);
  });

  afterEach(() => {
    global.fetch = realFetch;
  });

  it("returns null while disabled (e.g. dev mode or an active View-As session)", () => {
    const { result } = renderHook(() => useMsalProfilePhoto(false));
    expect(result.current).toBeNull();
    expect(mockAcquireTokenSilent).not.toHaveBeenCalled();
  });

  it("falls back to null on a 404 (no photo configured)", async () => {
    mockAcquireTokenSilent.mockResolvedValue({ accessToken: "graph-token" });
    global.fetch = vi.fn().mockResolvedValue({ ok: false, status: 404 }) as unknown as typeof fetch;

    const { result } = renderHook(() => useMsalProfilePhoto(true));

    await waitFor(() => expect(mockAcquireTokenSilent).toHaveBeenCalled());
    expect(result.current).toBeNull();
  });

  it("falls back to null on any Graph/token error, never throwing", async () => {
    mockAcquireTokenSilent.mockRejectedValue(new Error("interaction_required"));

    const { result } = renderHook(() => useMsalProfilePhoto(true));

    await waitFor(() => expect(mockAcquireTokenSilent).toHaveBeenCalled());
    expect(result.current).toBeNull();
  });

  it("never sends the access token via a URL/query param - only as a header", async () => {
    mockAcquireTokenSilent.mockResolvedValue({ accessToken: "graph-token-xyz" });
    const fetchSpy = vi.fn().mockResolvedValue({ ok: false, status: 404 });
    global.fetch = fetchSpy as unknown as typeof fetch;

    renderHook(() => useMsalProfilePhoto(true));

    await waitFor(() => expect(fetchSpy).toHaveBeenCalled());
    const [url, init] = fetchSpy.mock.calls[0];
    expect(String(url)).not.toContain("graph-token-xyz");
    expect((init as RequestInit).headers).toMatchObject({ Authorization: "Bearer graph-token-xyz" });
  });
});
