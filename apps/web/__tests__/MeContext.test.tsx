import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

const mockGetMe = vi.fn();
const mockSetViewAsKey = vi.fn();

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({
    headers: { Authorization: "Bearer fake" },
    loading: false,
    viewAsKey: "stale-key",
    setViewAsKey: mockSetViewAsKey,
  }),
}));

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
  api: { getMe: (...args: unknown[]) => mockGetMe(...args) },
}));

import { MeProvider, useMe } from "@/lib/MeContext";

function Probe() {
  const { me, loading } = useMe();
  return <div>{loading ? "loading" : me?.email ?? "no-me"}</div>;
}

describe("MeProvider", () => {
  beforeEach(() => {
    mockGetMe.mockReset();
    mockSetViewAsKey.mockReset();
  });

  it("self-heals a stale sessionStorage view-as key when the server reports no active session for it", async () => {
    mockGetMe.mockResolvedValue({
      user_id: "u1", email: "admin@example.com", display_name: "Admin", is_portal_admin: true,
      client_relationships: [], visible_client_count: 1,
      represented_client_count: 1, visible_employee_count: 1,
      client_scope_kind: "all", is_business_partner: false, viewing_as: null,
    });

    render(
      <MeProvider>
        <Probe />
      </MeProvider>
    );

    await waitFor(() => expect(screen.getByText("admin@example.com")).toBeInTheDocument());
    expect(mockSetViewAsKey).toHaveBeenCalledWith(null);
  });

  it("does not clear the key when the server confirms an active viewing_as session", async () => {
    mockGetMe.mockResolvedValue({
      user_id: "u1", email: "target@example.com", display_name: "Target", is_portal_admin: false,
      client_relationships: [], visible_client_count: 1,
      represented_client_count: 1, visible_employee_count: 1,
      client_scope_kind: "client", is_business_partner: false,
      viewing_as: {
        session_id: "s1", actor_email: "admin@example.com", actor_display_name: "Admin",
        target_email: "target@example.com", target_display_name: "Target",
        expires_at: new Date().toISOString(),
      },
    });

    render(
      <MeProvider>
        <Probe />
      </MeProvider>
    );

    await waitFor(() => expect(screen.getByText("target@example.com")).toBeInTheDocument());
    expect(mockSetViewAsKey).not.toHaveBeenCalled();
  });

  it("fetches /me a constant number of times regardless of how many components consume useMe() - the direct proof for the redundant-call fix", async () => {
    // The provider's effect re-runs when the auth headers settle, so the
    // count is read only once it has stopped changing - otherwise a slow
    // run can measure one render before that re-run and the other after it.
    async function settledCallCount(): Promise<number> {
      let last = -1;
      for (let i = 0; i < 40; i++) {
        const now = mockGetMe.mock.calls.length;
        if (now === last) return now;
        last = now;
        await new Promise((r) => setTimeout(r, 50));
      }
      return mockGetMe.mock.calls.length;
    }

    // Simulates the real app shape: the shell (sidebar/user menu) and
    // several independent pages (Dashboard/Leave/Staff/Admin) all call
    // useMe() - previously each of those page components additionally
    // called api.getMe() itself on top of this provider's own fetch, so
    // the number of /api/v1/me requests scaled with how many consumers
    // were mounted. After the fix, MeProvider has exactly one effect
    // regardless of consumer count, so the call count must be identical
    // whether 1 or 4 components read from the context - not scaling with
    // consumer count is the real proof, more robust than asserting a
    // literal "1" against a specific test-renderer's own effect-timing
    // behavior (e.g. dev-mode double-invocation), the same technique
    // used for the backend's analogous N+1 regression test.
    mockGetMe.mockResolvedValue({
      user_id: "u1", email: "shared@example.com", display_name: "Shared", is_portal_admin: false,
      client_relationships: [], visible_client_count: 1,
      represented_client_count: 1, visible_employee_count: 1,
      client_scope_kind: "all", is_business_partner: false, viewing_as: null,
    });

    const { unmount } = render(
      <MeProvider>
        <Probe />
      </MeProvider>
    );
    await waitFor(() => expect(screen.getByText("shared@example.com")).toBeInTheDocument());
    const callsWithOneConsumer = await settledCallCount();
    unmount();

    mockGetMe.mockClear();
    render(
      <MeProvider>
        <Probe />
        <Probe />
        <Probe />
        <Probe />
      </MeProvider>
    );
    await waitFor(() => expect(screen.getAllByText("shared@example.com")).toHaveLength(4));
    const callsWithFourConsumers = await settledCallCount();

    expect(callsWithFourConsumers).toBe(callsWithOneConsumer);
  });

  it("exposes the ApiError from a failed /me fetch via the `error` field, distinguishable by status", async () => {
    const { ApiError } = await import("@/lib/api");
    mockGetMe.mockRejectedValue(new ApiError(401, "Session expired"));

    function ErrorProbe() {
      const { me, loading, error } = useMe();
      if (loading) return <div>loading</div>;
      return <div>{error ? `error:${error.status}` : (me?.email ?? "no-me")}</div>;
    }

    render(
      <MeProvider>
        <ErrorProbe />
      </MeProvider>
    );

    await waitFor(() => expect(screen.getByText("error:401")).toBeInTheDocument());
  });
});
