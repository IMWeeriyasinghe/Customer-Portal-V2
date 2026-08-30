import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const mockEndViewAs = vi.fn();
const mockSetViewAsKey = vi.fn();
let mockViewAsKey: string | null = "raw-key-123";
let mockViewingAs: {
  session_id: string;
  actor_email: string;
  actor_display_name: string;
  target_email: string;
  target_display_name: string;
  expires_at: string;
  is_prospective?: boolean;
} | null = null;

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({
    headers: { Authorization: "Bearer fake" },
    viewAsKey: mockViewAsKey,
    setViewAsKey: mockSetViewAsKey,
  }),
}));

vi.mock("@/lib/MeContext", () => ({
  useMe: () => ({
    me: mockViewingAs
      ? {
          user_id: "u1", email: "target@example.com", display_name: "Target", is_portal_admin: false,
          client_relationships: [], visible_client_count: 0,
      represented_client_count: 0, visible_employee_count: 0,
          client_scope_kind: "client", is_business_partner: false, viewing_as: mockViewingAs,
        }
      : null,
    loading: false,
  }),
}));

vi.mock("@/lib/api", () => ({
  api: { endViewAs: (...args: unknown[]) => mockEndViewAs(...args) },
}));

import { ViewAsBanner } from "@/components/shell/ViewAsBanner";

describe("ViewAsBanner", () => {
  beforeEach(() => {
    mockEndViewAs.mockReset().mockResolvedValue(undefined);
    mockSetViewAsKey.mockReset();
    mockViewAsKey = "raw-key-123";
    mockViewingAs = null;
  });

  it("renders nothing when there is no active view-as session", () => {
    render(<ViewAsBanner />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("shows the target identity and expiry when an active session is present", () => {
    mockViewingAs = {
      session_id: "s1", actor_email: "admin@example.com", actor_display_name: "Admin",
      target_email: "cu.a@example.com", target_display_name: "Client User A",
      expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(),
    };
    render(<ViewAsBanner />);
    expect(screen.getByText(/Viewing as/)).toBeInTheDocument();
    expect(screen.getByText(/Client User A/)).toBeInTheDocument();
    expect(screen.getByText(/cu\.a@example\.com/)).toBeInTheDocument();
  });

  it("renders nothing when viewing_as is present but this tab never received the key", () => {
    mockViewAsKey = null;
    mockViewingAs = {
      session_id: "s1", actor_email: "admin@example.com", actor_display_name: "Admin",
      target_email: "cu.a@example.com", target_display_name: "Client User A",
      expires_at: new Date().toISOString(),
    };
    render(<ViewAsBanner />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("exiting calls endViewAs and clears the stored key", async () => {
    mockViewingAs = {
      session_id: "s1", actor_email: "admin@example.com", actor_display_name: "Admin",
      target_email: "cu.a@example.com", target_display_name: "Client User A",
      expires_at: new Date().toISOString(),
    };
    const user = userEvent.setup();
    render(<ViewAsBanner />);

    await user.click(screen.getByRole("button", { name: /Exit view/ }));

    await waitFor(() => expect(mockEndViewAs).toHaveBeenCalledWith(expect.anything(), "s1"));
    expect(mockSetViewAsKey).toHaveBeenCalledWith(null);
  });

  it("shows a distinct 'Preview - not yet signed in' state for a prospective session (Task 5)", () => {
    mockViewingAs = {
      session_id: "s2", actor_email: "admin@example.com", actor_display_name: "Admin",
      target_email: "future.bp@example.com", target_display_name: "Future BP",
      expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(),
      is_prospective: true,
    };
    render(<ViewAsBanner />);
    expect(screen.getByText(/Preview — not yet signed in/)).toBeInTheDocument();
    expect(screen.queryByText(/^Viewing as/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Exit preview/ })).toBeInTheDocument();
  });

  it("clears the key even if the endViewAs call fails (already expired server-side)", async () => {
    mockEndViewAs.mockRejectedValue(new Error("410 gone"));
    mockViewingAs = {
      session_id: "s1", actor_email: "admin@example.com", actor_display_name: "Admin",
      target_email: "cu.a@example.com", target_display_name: "Client User A",
      expires_at: new Date().toISOString(),
    };
    const user = userEvent.setup();
    render(<ViewAsBanner />);

    await user.click(screen.getByRole("button", { name: /Exit view/ }));

    await waitFor(() => expect(mockSetViewAsKey).toHaveBeenCalledWith(null));
  });
});
