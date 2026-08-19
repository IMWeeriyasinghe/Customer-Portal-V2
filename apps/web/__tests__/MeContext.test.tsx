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
      client_relationships: [], visible_client_count: 1, visible_employee_count: 1,
      client_scope_kind: "all", viewing_as: null,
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
      client_relationships: [], visible_client_count: 1, visible_employee_count: 1,
      client_scope_kind: "client",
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
});
