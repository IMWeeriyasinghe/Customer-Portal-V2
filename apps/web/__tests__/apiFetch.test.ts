import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

// lib/config reads NEXT_PUBLIC_API_BASE_URL at module-eval time — mock it
// directly so this test controls the configured origin regardless of the
// actual build environment.
vi.mock("@/lib/config", () => ({
  config: {
    apiBaseUrl: "https://app-dt-next-customer-portal-api-dev-d5byeuezdag3hfc5.southeastasia-01.azurewebsites.net",
    entraTenantId: "",
    entraClientId: "",
    entraApiScope: "",
  },
}));

describe("apiFetch URL construction and auth", () => {
  const originalFetch = global.fetch;

  beforeEach(() => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ ok: true }),
    });
  });

  afterEach(() => {
    global.fetch = originalFetch;
    vi.resetModules();
  });

  it("requests the configured Azure origin, never a local/loopback address", async () => {
    const { api } = await import("@/lib/api");
    await api.getMe({ Authorization: "Bearer test-token" });

    expect(global.fetch).toHaveBeenCalledTimes(1);
    const calledUrl = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
    expect(calledUrl).toBe(
      "https://app-dt-next-customer-portal-api-dev-d5byeuezdag3hfc5.southeastasia-01.azurewebsites.net/api/v1/me"
    );
    expect(calledUrl).not.toMatch(/127\.0\.0\.1|localhost/);
  });

  it("does not produce a duplicated /api/v1 in the request URL", async () => {
    const { api } = await import("@/lib/api");
    await api.getDashboard({ Authorization: "Bearer test-token" });

    const calledUrl = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0][0] as string;
    const occurrences = calledUrl.split("/api/v1").length - 1;
    expect(occurrences).toBe(1);
  });

  it("attaches the auth header only to the configured trusted origin's request", async () => {
    const { api } = await import("@/lib/api");
    await api.getMe({ Authorization: "Bearer test-token" });

    const [calledUrl, calledInit] = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(calledUrl).toMatch(/^https:\/\/app-dt-next-customer-portal-api-dev/);
    expect((calledInit as RequestInit).headers).toMatchObject({ Authorization: "Bearer test-token" });
  });

  it("never calls fetch at all when unauthenticated (fails closed, not to any origin)", async () => {
    const { api } = await import("@/lib/api");
    await expect(api.getMe(null)).rejects.toThrow();
    expect(global.fetch).not.toHaveBeenCalled();
  });
});
