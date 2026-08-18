import { describe, it, expect, vi, beforeEach } from "vitest";
import { BrowserAuthError, BrowserAuthErrorCodes } from "@azure/msal-browser";

/**
 * Regression coverage for the real MSAL lifecycle bug this module fixes:
 * React Strict Mode / component remounts calling handleRedirectPromise()
 * more than once, and acquireTokenSilent's BrowserAuthError("timed_out")
 * surfacing as an unhandled rejection / redirect loop instead of a
 * classified, recoverable result.
 */

const mockAccount = { homeAccountId: "home-id", username: "user@example.com" } as const;

function makeMockPca(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    initialize: vi.fn().mockResolvedValue(undefined),
    handleRedirectPromise: vi.fn().mockResolvedValue(null),
    getActiveAccount: vi.fn().mockReturnValue(null),
    getAllAccounts: vi.fn().mockReturnValue([]),
    setActiveAccount: vi.fn(),
    acquireTokenSilent: vi.fn(),
    acquireTokenRedirect: vi.fn().mockResolvedValue(undefined),
    loginRedirect: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
}

let mockPca: ReturnType<typeof makeMockPca>;

vi.mock("@azure/msal-browser", async () => {
  const actual = await vi.importActual<typeof import("@azure/msal-browser")>("@azure/msal-browser");
  function FakePublicClientApplication() {
    return mockPca;
  }
  return {
    ...actual,
    PublicClientApplication: FakePublicClientApplication,
  };
});

vi.mock("@/lib/config", () => ({
  config: {
    apiBaseUrl: "http://localhost:8010",
    entraTenantId: "tenant-id",
    entraClientId: "client-id",
    entraApiScope: "api://client-id/access_as_user",
  },
  isEntraConfigured: () => true,
}));

describe("lib/msal acquireApiToken", () => {
  beforeEach(() => {
    vi.resetModules();
    mockPca = makeMockPca();
  });

  it("calls handleRedirectPromise exactly once even when acquireApiToken is invoked concurrently (Strict Mode double-invoke)", async () => {
    mockPca.handleRedirectPromise.mockResolvedValue({ account: mockAccount });
    mockPca.acquireTokenSilent.mockResolvedValue({ accessToken: "token-abc" });

    const { acquireApiToken } = await import("@/lib/msal");

    const [first, second] = await Promise.all([acquireApiToken(), acquireApiToken()]);

    expect(mockPca.handleRedirectPromise).toHaveBeenCalledTimes(1);
    expect(mockPca.setActiveAccount).toHaveBeenCalledWith(mockAccount);
    expect(first).toEqual({ status: "ok", token: "token-abc" });
    expect(second).toEqual({ status: "ok", token: "token-abc" });
  });

  it("classifies a timed_out BrowserAuthError as a distinct, non-throwing result - never an unhandled rejection", async () => {
    mockPca.getActiveAccount.mockReturnValue(mockAccount);
    mockPca.acquireTokenSilent.mockRejectedValue(
      new BrowserAuthError(BrowserAuthErrorCodes.timedOut, "acquireTokenSilent timed out")
    );

    const { acquireApiToken } = await import("@/lib/msal");

    const result = await acquireApiToken();

    expect(result.status).toBe("timed-out");
    if (result.status === "timed-out") {
      expect(result.message).toContain("timed_out");
    }
    // Never falls through to a second interactive attempt on its own.
    expect(mockPca.loginRedirect).not.toHaveBeenCalled();
    expect(mockPca.acquireTokenRedirect).not.toHaveBeenCalled();
  });

  it("never starts a second loginRedirect while one is already in progress", async () => {
    let resolveLogin: () => void = () => {};
    mockPca.loginRedirect.mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          resolveLogin = resolve;
        })
    );

    const { startInteractiveSignIn, isInteractionInProgress } = await import("@/lib/msal");

    const firstCall = startInteractiveSignIn();
    expect(isInteractionInProgress()).toBe(true);

    // A second call while the first is still in flight must be a no-op.
    await startInteractiveSignIn();
    expect(mockPca.loginRedirect).toHaveBeenCalledTimes(1);

    resolveLogin();
    await firstCall;
  });

  it("does not classify an ordinary unauthenticated state (no cached account) as an error", async () => {
    const { acquireApiToken } = await import("@/lib/msal");

    const result = await acquireApiToken();

    expect(result).toEqual({ status: "unauthenticated" });
    expect(mockPca.acquireTokenSilent).not.toHaveBeenCalled();
  });
});
