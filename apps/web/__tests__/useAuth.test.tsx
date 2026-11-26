import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, waitFor, act } from "@testing-library/react";

const mockUseAccessToken = vi.fn();

vi.mock("@/lib/useAccessToken", () => ({
  useAccessToken: () => mockUseAccessToken(),
}));

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    api: {
      ...actual.api,
      getPublicConfig: vi.fn(),
    },
  };
});

import { api } from "@/lib/api";
import { useAuth } from "@/lib/useAuth";

describe("useAuth", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  afterEach(() => {
    vi.mocked(api.getPublicConfig).mockReset();
    mockUseAccessToken.mockReset();
  });

  it("mode is msal when an Entra token is present, regardless of dev availability", async () => {
    mockUseAccessToken.mockReturnValue({ token: "real-token", status: "ok", message: null });
    vi.mocked(api.getPublicConfig).mockResolvedValue({ environment: "dev", dev_auth_enabled: true });

    const { result } = renderHook(() => useAuth());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.mode).toBe("msal");
    // The bearer token is the identity; the session/sign-in audit HINT header
    // (X-Auth-Event) rides along on the real-token path.
    expect(result.current.headers).toMatchObject({ Authorization: "Bearer real-token" });
    expect(result.current.headers).toHaveProperty("X-Auth-Event");
  });

  it("mode is dev when dev auth is enabled and an identity is selected", async () => {
    mockUseAccessToken.mockReturnValue({ token: null, status: "unauthenticated", message: null });
    vi.mocked(api.getPublicConfig).mockResolvedValue({ environment: "dev", dev_auth_enabled: true });

    const { result } = renderHook(() => useAuth());
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => result.current.selectDevIdentity("admin@example.com"));

    await waitFor(() => expect(result.current.mode).toBe("dev"));
    expect(result.current.headers).toEqual({ "X-Dev-User-Email": "admin@example.com" });
  });

  it("mode is unauthenticated when dev auth is available but no identity is chosen yet", async () => {
    mockUseAccessToken.mockReturnValue({ token: null, status: "unauthenticated", message: null });
    vi.mocked(api.getPublicConfig).mockResolvedValue({ environment: "dev", dev_auth_enabled: true });

    const { result } = renderHook(() => useAuth());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.mode).toBe("unauthenticated");
    expect(result.current.headers).toBeNull();
  });

  it("mode is not-configured when neither Entra nor dev auth is available", async () => {
    mockUseAccessToken.mockReturnValue({ token: null, status: "unauthenticated", message: null });
    vi.mocked(api.getPublicConfig).mockResolvedValue({ environment: "prod", dev_auth_enabled: false });

    const { result } = renderHook(() => useAuth());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.mode).toBe("not-configured");
    expect(result.current.headers).toBeNull();
  });

  it("never reports dev mode when the backend says dev_auth_enabled=false, even with a stale stored identity", async () => {
    window.sessionStorage.setItem("dev-identity-email", "leftover@example.com");
    mockUseAccessToken.mockReturnValue({ token: null, status: "unauthenticated", message: null });
    vi.mocked(api.getPublicConfig).mockResolvedValue({ environment: "prod", dev_auth_enabled: false });

    const { result } = renderHook(() => useAuth());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.mode).not.toBe("dev");
    expect(result.current.headers).toBeNull();
  });

  it("mode is auth-retry (not unauthenticated, not session-expired) when MSAL silent acquisition times out", async () => {
    mockUseAccessToken.mockReturnValue({ token: null, status: "timed-out", message: "acquireTokenSilent timed out" });
    vi.mocked(api.getPublicConfig).mockResolvedValue({ environment: "dev", dev_auth_enabled: false });

    const { result } = renderHook(() => useAuth());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.mode).toBe("auth-retry");
    expect(result.current.headers).toBeNull();
    expect(result.current.error).toBe("acquireTokenSilent timed out");
  });

  it("mode is auth-retry when an MSAL interaction is already in progress", async () => {
    mockUseAccessToken.mockReturnValue({ token: null, status: "interaction-in-progress", message: null });
    vi.mocked(api.getPublicConfig).mockResolvedValue({ environment: "dev", dev_auth_enabled: false });

    const { result } = renderHook(() => useAuth());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.mode).toBe("auth-retry");
  });

  it("mode is redirecting (not an error state) while an interactive redirect has just started", async () => {
    mockUseAccessToken.mockReturnValue({ token: null, status: "interactive-redirect-started", message: null });
    vi.mocked(api.getPublicConfig).mockResolvedValue({ environment: "dev", dev_auth_enabled: false });

    const { result } = renderHook(() => useAuth());
    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.mode).toBe("redirecting");
  });
});
