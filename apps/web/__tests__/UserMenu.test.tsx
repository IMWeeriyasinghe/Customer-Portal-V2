import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";

const mockUseMsalProfilePhoto = vi.fn();

vi.mock("@/lib/useMsalProfilePhoto", () => ({
  useMsalProfilePhoto: (enabled: boolean) => mockUseMsalProfilePhoto(enabled),
}));

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({ signOut: vi.fn(), mode: "msal" }),
}));

const mockMe = vi.fn();
vi.mock("@/lib/MeContext", () => ({
  useMe: () => ({ me: mockMe(), loading: false }),
}));

import { UserMenu } from "@/components/shell/UserMenu";

describe("UserMenu", () => {
  it("requests the Graph photo when no View-As session is active", () => {
    mockMe.mockReturnValue({
      display_name: "Nadia Silva",
      is_portal_admin: false,
      client_relationships: [],
      viewing_as: null,
    });
    mockUseMsalProfilePhoto.mockReturnValue(null);

    render(<UserMenu />);

    expect(mockUseMsalProfilePhoto).toHaveBeenCalledWith(true);
  });

  it("never requests the real admin's photo while viewing as another user", () => {
    mockMe.mockReturnValue({
      display_name: "Target User",
      is_portal_admin: false,
      client_relationships: [],
      viewing_as: {
        session_id: "s1",
        actor_email: "admin@example.com",
        actor_display_name: "Admin",
        target_email: "target@example.com",
        target_display_name: "Target User",
        expires_at: "2026-01-01T00:00:00Z",
      },
    });
    mockUseMsalProfilePhoto.mockReturnValue(null);

    render(<UserMenu />);

    expect(mockUseMsalProfilePhoto).toHaveBeenCalledWith(false);
  });

  it("falls back to initials when no photo is available", () => {
    mockMe.mockReturnValue({
      display_name: "Nadia Silva",
      is_portal_admin: false,
      client_relationships: [],
      viewing_as: null,
    });
    mockUseMsalProfilePhoto.mockReturnValue(null);

    render(<UserMenu />);

    expect(screen.getByText("NS")).toBeInTheDocument();
  });
});
