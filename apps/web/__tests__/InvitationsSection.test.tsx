import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { InvitationsSection } from "@/components/admin/InvitationsSection";
import { api, type Invitation, type InvitationCandidate, type MailHealth } from "@/lib/api";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      getMailHealth: vi.fn(),
      listInvitationCandidates: vi.fn(),
      listInvitationsPaged: vi.fn(),
      createInvitation: vi.fn(),
      sendInvitation: vi.fn(),
      resendInvitation: vi.fn(),
      revokeInvitation: vi.fn(),
      previewInvitation: vi.fn(),
      entraB2bInvite: vi.fn(),
    },
  };
});

const HEADERS = { Authorization: "Bearer x" };

const HEALTH: MailHealth = {
  transport: "null",
  sends_email: false,
  allowlist_enforced: true,
  allowlist: ["allow@gmail.com"],
  dev_outbox: "/tmp/dev_outbox.jsonl",
  note: "null transport",
};

const CAND: InvitationCandidate = {
  email: "new.hire@example.com",
  display_name: "New Hire",
  has_logged_in: false,
  roles: ["CLIENT_MANAGER"],
  target_user_id: null,
  entra_object_id: null,
  entra_tenant_id: null,
  entra_match: "none",
  entra_external_state: null,
  invitation_state: "",
  welcome_state: "not_submitted",
  first_login_state: "pending",
  client_labels: [],
};

const INV: Invitation = {
  id: "inv-1",
  email: "sent@example.com",
  email_normalized: "sent@example.com",
  status: "submitted",
  welcome_state: "not_submitted",
  match_confidence: "none",
  entra_object_id: "",
  cohort: "pilot",
  correlation_id: "c1",
  send_attempts: 1,
  sent_at: "2026-09-08T10:00:00Z",
  last_attempt_at: "2026-09-08T10:00:00Z",
  first_login_at: null,
  last_error: "",
  graph_message_id: "",
  b2b_redeem_url: "",
  created_at: "2026-09-08T09:00:00Z",
  updated_at: "2026-09-08T10:00:00Z",
};

beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState(null, "", "/");
  vi.mocked(api.getMailHealth).mockResolvedValue(HEALTH);
  vi.mocked(api.listInvitationCandidates).mockResolvedValue([CAND]);
  vi.mocked(api.listInvitationsPaged).mockResolvedValue({
    items: [INV], totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
  });
});

function renderSection() {
  return render(
    <InvitationsSection hidden={false} headers={HEADERS} onError={vi.fn()} bumpOverview={vi.fn()} />,
  );
}

describe("InvitationsSection", () => {
  it("shows the mail-health strip with the no-send transport", async () => {
    renderSection();
    await waitFor(() => expect(screen.getByText(/Transport:/)).toBeInTheDocument());
    expect(screen.getByText(/null \(no-send\)/)).toBeInTheDocument();
  });

  it("lists eligible recipients and 'Add invitation' creates one", async () => {
    vi.mocked(api.createInvitation).mockResolvedValue({ ...INV, id: "inv-2", email: CAND.email });
    renderSection();
    await waitFor(() => expect(screen.getByText("new.hire@example.com")).toBeInTheDocument());
    const row = screen.getByText("new.hire@example.com").closest("tr")!;
    fireEvent.click(within(row).getByRole("button", { name: /Add invitation/ }));
    await waitFor(() =>
      expect(api.createInvitation).toHaveBeenCalledWith(HEADERS, { email: "new.hire@example.com" }),
    );
  });

  it("lists invitations and resend prompts before calling the API", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.resendInvitation).mockResolvedValue({ ...INV, send_attempts: 2, status: "retried" });
    renderSection();
    await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
    const row = screen.getByText("sent@example.com").closest("tr")!;
    fireEvent.click(within(row).getByRole("button", { name: /Resend/ }));
    expect(confirmSpy).toHaveBeenCalled();
    await waitFor(() => expect(api.resendInvitation).toHaveBeenCalledWith(HEADERS, "inv-1", true));
    confirmSpy.mockRestore();
  });

  it("opens the branded email preview in a dialog", async () => {
    vi.mocked(api.previewInvitation).mockResolvedValue({
      subject: "You're invited to the Dijital Team Portal",
      html_body: "<div>Hi</div>",
      text_body: "Hi",
      recipient_email: "sent@example.com",
      recipient_roles: ["CLIENT_MANAGER"],
    });
    renderSection();
    await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
    const row = screen.getByText("sent@example.com").closest("tr")!;
    fireEvent.click(within(row).getByRole("button", { name: "Preview" }));
    await waitFor(() => expect(screen.getByRole("dialog", { name: /preview/i })).toBeInTheDocument());
    expect(screen.getByText(/Subject: You're invited/)).toBeInTheDocument();
  });

  it("does not fetch while hidden", async () => {
    render(<InvitationsSection hidden headers={HEADERS} onError={vi.fn()} bumpOverview={vi.fn()} />);
    await new Promise((r) => setTimeout(r, 50));
    expect(api.listInvitationsPaged).not.toHaveBeenCalled();
    expect(api.getMailHealth).not.toHaveBeenCalled();
  });
});
