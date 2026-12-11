import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams(),
}));

const headers = { Authorization: "Bearer fake-token" };
vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({ headers, loading: false, mode: "msal" }),
}));

let mockMe: Record<string, unknown> | null = null;
vi.mock("@/lib/MeContext", () => ({
  useMe: () => ({
    me: mockMe,
    loading: false,
    error: null,
    refetchMe: () => {},
  }),
}));

vi.mock("@/lib/api", () => ({
  api: { listLeaveNotifications: vi.fn(), markLeaveNotificationsRead: vi.fn() },
}));

import {
  api,
  type LeaveNotification,
  type LeaveNotificationList,
} from "@/lib/api";
import { LeaveNotificationsBell } from "@/components/leave/LeaveNotificationsBell";
import { loginRedirectRequest } from "@/lib/msal";

function item(o: Partial<LeaveNotification> = {}): LeaveNotification {
  return {
    id: "n1",
    request_id: "r1",
    team_member: "Nadia Silva",
    client_name: "Acme Corp",
    leave_type: "Annual",
    start_date: "2027-04-05",
    end_date: "2027-04-06",
    amount: 2,
    units: "days",
    created_at: "2026-12-11T09:00:00Z",
    status: "pending_approval",
    state: "awaiting",
    resolution: "",
    is_read: false,
    is_new: true,
    link: "/leave?tab=approvals&request=r1",
    ...o,
  };
}

function list(o: Partial<LeaveNotificationList> = {}): LeaveNotificationList {
  return {
    enabled: true,
    read_only: false,
    preview: false,
    unread: 1,
    items: [item()],
    ...o,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockMe = { user_id: "u1", can_approve_leave: true, viewing_as: null };
  vi.mocked(api.markLeaveNotificationsRead).mockResolvedValue({
    changed: 1,
    unread: 0,
  });
});

describe("LeaveNotificationsBell", () => {
  it("shows the new count and lists notification details", async () => {
    vi.mocked(api.listLeaveNotifications).mockResolvedValue(
      list({
        unread: 1,
        items: [
          item(),
          item({
            id: "n2",
            request_id: "r2",
            is_new: false,
            is_read: true,
            state: "resolved",
            status: "approved",
            team_member: "Kasun Perera",
          }),
        ],
      }),
    );
    render(<LeaveNotificationsBell />);
    const bell = await screen.findByRole("button", {
      name: "Leave approval notifications, 1 new",
    });
    expect(
      screen.getByTestId("leave-notifications-new-count"),
    ).toHaveTextContent("1");
    await userEvent.click(bell);
    expect(screen.getByText("Nadia Silva")).toBeInTheDocument();
    expect(screen.getAllByText("Acme Corp · Annual")).toHaveLength(2);
    expect(screen.getByText("Awaiting your approval")).toBeInTheDocument();
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getAllByText("New")).toHaveLength(1);
  });

  it("opening an item marks it read and follows the deep link", async () => {
    vi.mocked(api.listLeaveNotifications).mockResolvedValue(list());
    render(<LeaveNotificationsBell />);
    await userEvent.click(
      await screen.findByTestId("leave-notifications-bell"),
    );
    await userEvent.click(screen.getByTestId("leave-notification-item"));
    expect(api.markLeaveNotificationsRead).toHaveBeenCalledWith(headers, {
      ids: ["n1"],
    });
    expect(push).toHaveBeenCalledWith("/leave?tab=approvals&request=r1");
  });

  it("mark all as read", async () => {
    vi.mocked(api.listLeaveNotifications).mockResolvedValue(list());
    render(<LeaveNotificationsBell />);
    await userEvent.click(
      await screen.findByTestId("leave-notifications-bell"),
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Mark all as read" }),
    );
    expect(api.markLeaveNotificationsRead).toHaveBeenCalledWith(headers, {
      all: true,
    });
  });

  it("View-As is a labelled read-only preview that never marks read", async () => {
    mockMe = {
      user_id: "u1",
      can_approve_leave: false,
      viewing_as: { session_id: "s" },
    };
    vi.mocked(api.listLeaveNotifications).mockResolvedValue(
      list({ read_only: true, preview: true }),
    );
    render(<LeaveNotificationsBell />);
    await userEvent.click(
      await screen.findByRole("button", { name: /\(preview\)/ }),
    );
    expect(screen.getByTestId("leave-notifications-preview")).toHaveTextContent(
      "Preview - read only",
    );
    expect(
      screen.queryByRole("button", { name: "Mark all as read" }),
    ).toBeNull();
    await userEvent.click(screen.getByTestId("leave-notification-item"));
    expect(api.markLeaveNotificationsRead).not.toHaveBeenCalled();
    expect(push).toHaveBeenCalledWith("/leave?tab=approvals&request=r1");
  });

  it("renders nothing when the feature is off, for non-approvers, or with no notifications", async () => {
    vi.mocked(api.listLeaveNotifications).mockResolvedValue(
      list({ enabled: false, items: [], unread: 0 }),
    );
    const { container, unmount } = render(<LeaveNotificationsBell />);
    await waitFor(() => expect(api.listLeaveNotifications).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
    unmount();
    vi.clearAllMocks();
    mockMe = { user_id: "u2", can_approve_leave: false, viewing_as: null };
    const second = render(<LeaveNotificationsBell />);
    expect(second.container).toBeEmptyDOMElement();
    expect(api.listLeaveNotifications).not.toHaveBeenCalled();
  });
});

describe("sign-in deep link", () => {
  it("returns to the exact page, query string included", () => {
    const href =
      "https://portal.example.com/leave?tab=approvals&request=0b6f6c1e-1111-4222-8333-944455556666";
    expect(loginRedirectRequest(href).redirectStartPage).toBe(href);
  });
});
