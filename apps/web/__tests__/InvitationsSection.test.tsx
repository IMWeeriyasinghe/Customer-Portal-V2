import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { InvitationsSection } from "@/components/admin/InvitationsSection";
import { ApiError, api, type Invitation, type InvitationCandidate, type MailHealth } from "@/lib/api";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    ApiError: class ApiError extends Error {
      status: number;
      constructor(status: number, message: string) {
        super(message);
        this.status = status;
      }
    },
    api: {
      getMailHealth: vi.fn(),
      listInvitationCandidates: vi.fn(),
      listInvitationsPaged: vi.fn(),
      createInvitation: vi.fn(),
      sendInvitation: vi.fn(),
      resendInvitation: vi.fn(),
      sendInvitationBatch: vi.fn(),
      reopenInvitation: vi.fn(),
      getInvitation: vi.fn(),
      revokeInvitation: vi.fn(),
      previewInvitation: vi.fn(),
      entraB2bInvite: vi.fn(),
      refreshEntraDirectory: vi.fn(),
      getEntraDirectoryStatus: vi.fn(),
      getInvitationDeliveryControls: vi.fn(),
      addMailAllowlistEntry: vi.fn(),
      updateMailAllowlistEntry: vi.fn(),
      deleteMailAllowlistEntry: vi.fn(),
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
  environment: "azure-dev",
  invitation_policy: "internal_allowlist",
  delivery_enabled: false,
  delivery_label: "Development — Internal test delivery disabled",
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
  delivery_status: "sent",
  delivery_reason: "",
  created_at: "2026-09-08T09:00:00Z",
  updated_at: "2026-09-08T10:00:00Z",
};

const CONTROLS = {
  environment: "azure-dev",
  environment_label: "Development — Internal test delivery only",
  policy: "internal_allowlist",
  is_production: false,
  is_non_production: true,
  corporate_domain_required: false,
  internal_domain: "dijitalteam.com",
  delivery_enabled: false,
  delivery_label: "Development — Internal test delivery disabled",
  entries: [
    { id: null, normalized_email: "corp@dijitalteam.com", enabled: true, note: "", source: "environment" as const },
    { id: "e1", normalized_email: "madusankaweeriyasinghe20@gmail.com", enabled: true, note: "gmail test", source: "portal_managed" as const },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState(null, "", "/");
  vi.mocked(api.getMailHealth).mockResolvedValue(HEALTH);
  vi.mocked(api.listInvitationCandidates).mockResolvedValue([CAND]);
  vi.mocked(api.listInvitationsPaged).mockResolvedValue({
    items: [INV], totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
  });
  vi.mocked(api.getInvitationDeliveryControls).mockResolvedValue(CONTROLS);
  vi.mocked(api.getEntraDirectoryStatus).mockResolvedValue({
    last_success_at: null, last_attempted_at: null, last_error: "",
  });
});

function renderSection(
  activeSubsection: "eligible" | "history" | "controls" = "eligible",
  showDeliveryControlsTab = true,
) {
  return render(
    <InvitationsSection
      hidden={false}
      headers={HEADERS}
      onError={vi.fn()}
      bumpOverview={vi.fn()}
      activeSubsection={activeSubsection}
      showDeliveryControlsTab={showDeliveryControlsTab}
    />,
  );
}

describe("InvitationsSection", () => {
  it("shows a friendly delivery-state banner and the raw transport behind a technical expander", async () => {
    renderSection();
    await waitFor(() =>
      expect(screen.getByText("Development — Internal test delivery disabled")).toBeInTheDocument(),
    );
    // never the raw "Transport: null" / "Allowlist: empty" wording at top level -
    // it's demoted to the administrator-only technical-details expander.
    expect(screen.getByText(/Transport:/)).toBeInTheDocument();
    expect(screen.getByText(/null \(no-send\)/)).toBeInTheDocument();
  });

  it("paginates the eligible recipients list (25 per page)", async () => {
    const many = Array.from({ length: 60 }, (_, i) => ({
      ...CAND,
      email: `cand${String(i).padStart(2, "0")}@example.com`,
      display_name: `Cand ${String(i).padStart(2, "0")}`,
    }));
    vi.mocked(api.listInvitationCandidates).mockResolvedValue(many);
    renderSection();
    await waitFor(() => expect(screen.getByText("cand00@example.com")).toBeInTheDocument());
    // page 1: first 25 only (sorted by name, zero-padded == numeric order)
    expect(screen.getByText("cand24@example.com")).toBeInTheDocument();
    expect(screen.queryByText("cand25@example.com")).not.toBeInTheDocument();
    expect(screen.getByText(/60 eligible recipients · showing 1–25/)).toBeInTheDocument();
    // go to page 2
    fireEvent.click(screen.getByRole("button", { name: /next page/i }));
    await waitFor(() => expect(screen.getByText("cand25@example.com")).toBeInTheDocument());
    expect(screen.queryByText("cand24@example.com")).not.toBeInTheDocument();
  });

  it("lists eligible recipients and 'Add invitation' creates one without sending", async () => {
    vi.mocked(api.createInvitation).mockResolvedValue({ ...INV, id: "inv-2", email: CAND.email });
    renderSection();
    await waitFor(() => expect(screen.getByText("new.hire@example.com")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Add invitation/ }));
    await waitFor(() =>
      expect(api.createInvitation).toHaveBeenCalledWith(HEADERS, { email: "new.hire@example.com" }),
    );
    // creating a record must never trigger a send / resend / batch / reopen
    expect(api.sendInvitation).not.toHaveBeenCalled();
    expect(api.resendInvitation).not.toHaveBeenCalled();
    expect(api.sendInvitationBatch).not.toHaveBeenCalled();
    expect(api.reopenInvitation).not.toHaveBeenCalled();
  });

  it("mount and data loading never auto-invoke a send path", async () => {
    renderSection("history");
    await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByText("new.hire@example.com")).toBeInTheDocument());
    // candidates + invitations + mail-health all loaded; no send/resend/batch/reopen
    expect(api.sendInvitation).not.toHaveBeenCalled();
    expect(api.resendInvitation).not.toHaveBeenCalled();
    expect(api.sendInvitationBatch).not.toHaveBeenCalled();
    expect(api.reopenInvitation).not.toHaveBeenCalled();
  });

  it("the Send action requires an explicit confirm", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
    vi.mocked(api.listInvitationsPaged).mockResolvedValue({
      items: [{ ...INV, status: "ready_to_send", sent_at: null, send_attempts: 0, delivery_status: "not_attempted" }],
      totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
    });
    vi.mocked(api.sendInvitation).mockResolvedValue({ ...INV, status: "submitted" });
    renderSection("history");
    await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /^Send$/ }));
    expect(confirmSpy).toHaveBeenCalled();
    // declined -> no API call
    expect(api.sendInvitation).not.toHaveBeenCalled();
    confirmSpy.mockReturnValue(true);
    fireEvent.click(screen.getByRole("button", { name: /^Send$/ }));
    await waitFor(() => expect(api.sendInvitation).toHaveBeenCalledWith(HEADERS, "inv-1"));
    confirmSpy.mockRestore();
  });

  it("Production shows a dedicated confirmation dialog instead of window.confirm, and Cancel sends nothing", async () => {
    vi.mocked(api.getMailHealth).mockResolvedValue({
      ...HEALTH, transport: "graph", sends_email: true, environment: "prod", portal_url: "https://customerportal.dijitalteam.com",
    });
    vi.mocked(api.listInvitationsPaged).mockResolvedValue({
      items: [{ ...INV, status: "ready_to_send", sent_at: null, send_attempts: 0, delivery_status: "not_attempted", email: "client@example.org", cohort: "Acme Co" }],
      totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
    });
    const confirmSpy = vi.spyOn(window, "confirm");
    renderSection("history");
    await waitFor(() => expect(screen.getByText("client@example.org")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /^Send$/ }));

    const dialog = await screen.findByRole("dialog", { name: "Production invitation" });
    expect(within(dialog).getByText("client@example.org")).toBeInTheDocument();
    expect(within(dialog).getByText("Acme Co")).toBeInTheDocument();
    expect(within(dialog).getByText("https://customerportal.dijitalteam.com")).toBeInTheDocument();
    expect(confirmSpy).not.toHaveBeenCalled(); // the dedicated dialog replaces window.confirm here
    expect(api.sendInvitation).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog", { name: "Production invitation" })).not.toBeInTheDocument();
    expect(api.sendInvitation).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  it("Production 'Send invitation' in the dialog actually sends", async () => {
    vi.mocked(api.getMailHealth).mockResolvedValue({ ...HEALTH, environment: "prod" });
    vi.mocked(api.listInvitationsPaged).mockResolvedValue({
      items: [{ ...INV, status: "ready_to_send", sent_at: null, send_attempts: 0, delivery_status: "not_attempted", email: "client@example.org" }],
      totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
    });
    vi.mocked(api.sendInvitation).mockResolvedValue({ ...INV, status: "submitted", email: "client@example.org" });
    renderSection("history");
    await waitFor(() => expect(screen.getByText("client@example.org")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /^Send$/ }));
    const dialog = await screen.findByRole("dialog", { name: "Production invitation" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Send live invitation" }));
    await waitFor(() => expect(api.sendInvitation).toHaveBeenCalledWith(HEADERS, "inv-1"));
  });

  it("lists invitations and resend prompts before calling the API", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.resendInvitation).mockResolvedValue({ ...INV, send_attempts: 2, status: "retried" });
    renderSection("history");
    await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Resend/ }));
    expect(confirmSpy).toHaveBeenCalled();
    await waitFor(() => expect(api.resendInvitation).toHaveBeenCalledWith(HEADERS, "inv-1", true));
    confirmSpy.mockRestore();
  });

  describe("Send vs Resend label reflects delivery history, not lifecycle status", () => {
    // Regression for the bug reported live: a row showing Status=Logged in
    // (first_login_completed), Delivery=Sent, Attempts=1 still showed
    // "Send" because the old check only recognised status "submitted" or
    // "retried". The label must be driven by send_attempts/sent_at/
    // delivery_status - durable evidence a send happened - never by which
    // lifecycle status the invitation has since moved on to.
    async function renderWithRow(overrides: Partial<Invitation>) {
      vi.mocked(api.listInvitationsPaged).mockResolvedValue({
        items: [{ ...INV, ...overrides }],
        totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
      });
      renderSection("history");
      await waitFor(() => expect(screen.getByText(overrides.email ?? INV.email)).toBeInTheDocument());
    }

    it("1. never sent (not_sent, zero attempts, no sent_at) -> Send", async () => {
      await renderWithRow({
        status: "not_sent", send_attempts: 0, sent_at: null, delivery_status: "not_attempted",
      });
      expect(screen.getByRole("button", { name: /^Send$/ })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Resend/ })).not.toBeInTheDocument();
    });

    it("2. status=submitted + sent -> Resend", async () => {
      await renderWithRow({
        status: "submitted", send_attempts: 1, sent_at: "2026-10-20T00:00:00Z", delivery_status: "sent",
      });
      expect(screen.getByRole("button", { name: /Resend/ })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /^Send$/ })).not.toBeInTheDocument();
    });

    it("3. status=retried + sent -> Resend", async () => {
      await renderWithRow({
        status: "retried", send_attempts: 2, sent_at: "2026-10-20T00:00:00Z", delivery_status: "sent",
      });
      expect(screen.getByRole("button", { name: /Resend/ })).toBeInTheDocument();
    });

    it("4. status=first_login_completed (Logged in) with a prior sent attempt -> Resend (the exact reported bug)", async () => {
      await renderWithRow({
        status: "first_login_completed", send_attempts: 1, sent_at: "2026-10-21T08:49:38Z",
        delivery_status: "sent", first_login_at: "2026-10-21T09:00:00Z",
      });
      expect(screen.getByRole("button", { name: /Resend/ })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /^Send$/ })).not.toBeInTheDocument();
    });

    it("5. a later lifecycle state (access_disabled) with a prior sent attempt -> Resend", async () => {
      await renderWithRow({
        status: "access_disabled", send_attempts: 1, sent_at: "2026-10-20T00:00:00Z", delivery_status: "sent",
      });
      expect(screen.getByRole("button", { name: /Resend/ })).toBeInTheDocument();
    });

    it("6. revoked -> neither Send nor Resend is offered; the existing 'Reopen and resend' action is unaffected", async () => {
      await renderWithRow({
        status: "revoked", send_attempts: 1, sent_at: "2026-10-20T00:00:00Z", delivery_status: "sent",
      });
      await waitFor(() => expect(screen.getByRole("button", { name: /Reopen and resend/ })).toBeInTheDocument());
      expect(screen.queryByRole("button", { name: /^Send$/ })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /^Resend$/ })).not.toBeInTheDocument();
    });

    it("7. entra_unmatched, delivery not attempted, zero attempts -> Send", async () => {
      await renderWithRow({
        status: "entra_unmatched", send_attempts: 0, sent_at: null, delivery_status: "not_attempted",
      });
      expect(screen.getByRole("button", { name: /^Send$/ })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Resend/ })).not.toBeInTheDocument();
    });

    it("Resend still prompts the existing confirm dialog and calls resendInvitation (handler unchanged)", async () => {
      const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
      vi.mocked(api.resendInvitation).mockResolvedValue({ ...INV, status: "first_login_completed", send_attempts: 2 });
      await renderWithRow({
        status: "first_login_completed", send_attempts: 1, sent_at: "2026-10-21T08:49:38Z", delivery_status: "sent",
      });
      fireEvent.click(screen.getByRole("button", { name: /Resend/ }));
      expect(confirmSpy).toHaveBeenCalledWith(expect.stringMatching(/^Resend the invitation to/));
      await waitFor(() => expect(api.resendInvitation).toHaveBeenCalledWith(HEADERS, "inv-1", true));
      confirmSpy.mockRestore();
    });

    it("Send (never-sent row) still prompts the existing confirm dialog and calls sendInvitation (handler unchanged)", async () => {
      const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
      vi.mocked(api.sendInvitation).mockResolvedValue({ ...INV, status: "submitted" });
      await renderWithRow({
        status: "not_sent", send_attempts: 0, sent_at: null, delivery_status: "not_attempted",
      });
      fireEvent.click(screen.getByRole("button", { name: /^Send$/ }));
      expect(confirmSpy).toHaveBeenCalledWith(expect.stringMatching(/^Send the invitation email to/));
      await waitFor(() => expect(api.sendInvitation).toHaveBeenCalledWith(HEADERS, "inv-1"));
      confirmSpy.mockRestore();
    });
  });

  it("shows a blocked-send error in full, without a mid-word cut, and still exposes it via a tooltip", async () => {
    const fullMessage =
      "Invitation not sent. This email address is not currently approved for portal invitations. " +
      "Add it to the Mail Allowlist and try again.";
    vi.mocked(api.listInvitationsPaged).mockResolvedValue({
      items: [{ ...INV, status: "send_failed", last_error: fullMessage }],
      totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
    });
    renderSection("history");
    // the full ~133-char message renders untruncated (under the 140 cap) -
    // never a mid-word cut like the old fixed 80-char slice produced
    await waitFor(() => expect(screen.getByText(fullMessage)).toBeInTheDocument());
    expect(screen.queryByText(/portal inv$/)).not.toBeInTheDocument();
    expect(screen.getByTitle(fullMessage)).toBeInTheDocument();
  });

  it("opens the branded email preview in a dialog with the new subject", async () => {
    vi.mocked(api.previewInvitation).mockResolvedValue({
      subject: "You're invited to the Dijital Team Customer Portal",
      html_body:
        '<div>Access the Customer Portal <a href="https://customerportal-dev.dijitalteam.com">link</a></div>',
      text_body: "Hi",
      recipient_email: "sent@example.com",
      recipient_roles: ["CLIENT_MANAGER"],
    });
    renderSection("history");
    await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    await waitFor(() => expect(screen.getByRole("dialog", { name: /preview/i })).toBeInTheDocument());
    expect(
      screen.getByText("Subject: You're invited to the Dijital Team Customer Portal"),
    ).toBeInTheDocument();
    // preview only reads - it never sends
    expect(api.sendInvitation).not.toHaveBeenCalled();
    expect(api.resendInvitation).not.toHaveBeenCalled();
  });

  it("does not fetch while hidden", async () => {
    render(<InvitationsSection hidden headers={HEADERS} onError={vi.fn()} bumpOverview={vi.fn()} />);
    await new Promise((r) => setTimeout(r, 50));
    expect(api.listInvitationsPaged).not.toHaveBeenCalled();
    expect(api.getMailHealth).not.toHaveBeenCalled();
  });

  describe("Reopen and resend (Issue 2)", () => {
    const REVOKED: Invitation = { ...INV, id: "inv-rev", email: "rev@example.com", status: "revoked" };

    beforeEach(() => {
      vi.spyOn(window, "confirm").mockReturnValue(true);
      vi.mocked(api.listInvitationsPaged).mockResolvedValue({
        items: [REVOKED], totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
      });
    });

    async function openHistory() {
      renderSection("history");
      await waitFor(() => expect(screen.getByText("rev@example.com")).toBeInTheDocument());
      return screen.getByText("rev@example.com").closest("tr")!;
    }

    it("calls POST /reopen with { send:true, force:true } and shows 'Reopening…'", async () => {
      let resolve!: (v: Invitation) => void;
      vi.mocked(api.reopenInvitation).mockImplementation(() => new Promise((r) => (resolve = r)));
      const row = await openHistory();

      fireEvent.click(within(row).getByRole("button", { name: /Reopen and resend/ }));
      expect(api.reopenInvitation).toHaveBeenCalledWith(HEADERS, "inv-rev");
      await waitFor(() => expect(within(row).getByText("Reopening…")).toBeInTheDocument());
      // not callable again while pending
      fireEvent.click(within(row).getByRole("button", { name: /Reopening/ }));
      expect(api.reopenInvitation).toHaveBeenCalledTimes(1);

      resolve({ ...REVOKED, status: "retried", send_attempts: 2 });
      await waitFor(() =>
        expect(within(row).queryByRole("button", { name: /Reopen and resend/ })).not.toBeInTheDocument(),
      );
    });

    it("on success replaces the row from the authoritative response and refetches candidates", async () => {
      vi.mocked(api.reopenInvitation).mockResolvedValue({ ...REVOKED, status: "retried", send_attempts: 2 });
      const candCalls = vi.mocked(api.listInvitationCandidates).mock.calls.length;
      const row = await openHistory();

      fireEvent.click(within(row).getByRole("button", { name: /Reopen and resend/ }));
      await waitFor(() => expect(within(row).getByText("Recorded (resend)")).toBeInTheDocument());
      expect(within(row).queryByRole("button", { name: /Reopen and resend/ })).not.toBeInTheDocument();
      await waitFor(() =>
        expect(vi.mocked(api.listInvitationCandidates).mock.calls.length).toBeGreaterThan(candCalls),
      );
    });

    it("an Entra-unmatched reopen shows guidance, never a 'sent' message", async () => {
      vi.mocked(api.reopenInvitation).mockResolvedValue({ ...REVOKED, status: "entra_unmatched" });
      const row = await openHistory();

      fireEvent.click(within(row).getByRole("button", { name: /Reopen and resend/ }));
      await waitFor(() =>
        expect(within(row).getByText(/Entra match is required/i)).toBeInTheDocument(),
      );
      // the status cell shows the honest state, not a success label
      expect(within(row).getByText("Entra unmatched")).toBeInTheDocument();
      expect(within(row).queryByText(/^(Resent|Submitted|Logged in)$/)).not.toBeInTheDocument();
      expect(within(row).getByRole("button", { name: /Entra B2B invite/ })).toBeInTheDocument();
    });

    it("on 409 re-reads the row from the server and surfaces the conflict", async () => {
      const onError = vi.fn();
      vi.mocked(api.reopenInvitation).mockRejectedValue(
        new ApiError(409, "Invitation is not revoked (currently retried)"),
      );
      vi.mocked(api.getInvitation).mockResolvedValue({ ...REVOKED, status: "retried" });
      render(
        <InvitationsSection
          hidden={false} headers={HEADERS} onError={onError} bumpOverview={vi.fn()} activeSubsection="history"
        />,
      );
      await waitFor(() => expect(screen.getByText("rev@example.com")).toBeInTheDocument());
      const row = screen.getByText("rev@example.com").closest("tr")!;

      fireEvent.click(within(row).getByRole("button", { name: /Reopen and resend/ }));
      await waitFor(() => expect(api.getInvitation).toHaveBeenCalledWith(HEADERS, "inv-rev"));
      await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringMatching(/not revoked/)));
      // the button is gone because the fresh row says it is no longer revoked
      await waitFor(() =>
        expect(within(row).queryByRole("button", { name: /Reopen and resend/ })).not.toBeInTheDocument(),
      );
    });

    it("does not touch the table query state (filters / sort / page)", async () => {
      vi.mocked(api.reopenInvitation).mockResolvedValue({ ...REVOKED, status: "retried" });
      const row = await openHistory();
      fireEvent.click(within(row).getByRole("button", { name: /Reopen and resend/ }));
      await waitFor(() => expect(api.reopenInvitation).toHaveBeenCalled());
      for (const call of vi.mocked(api.listInvitationsPaged).mock.calls) {
        expect(call[1]).toMatchObject({ page: 1 });
        expect(call[1].q).toBeFalsy();
        expect(call[1].status).toBeFalsy();
      }
    });
  });

  describe("Delivery status is separate from the invitation record status", () => {
    it("a null-transport 'recorded' invitation never shows as Sent", async () => {
      vi.mocked(api.listInvitationsPaged).mockResolvedValue({
        items: [{ ...INV, status: "submitted", delivery_status: "disabled", delivery_reason: "Email delivery is disabled in this environment (no-send transport); no email was sent." }],
        totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
      });
      renderSection("history");
      await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
      const row = screen.getByText("sent@example.com").closest("tr")!;
      expect(within(row).getByText("Not sent — delivery disabled")).toBeInTheDocument();
      expect(within(row).queryByText("Sent")).not.toBeInTheDocument();
    });

    it("a Graph-accepted send shows Sent with its timestamp", async () => {
      vi.mocked(api.listInvitationsPaged).mockResolvedValue({
        items: [{ ...INV, status: "submitted", delivery_status: "sent" }],
        totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
      });
      renderSection("history");
      await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
      const row = screen.getByText("sent@example.com").closest("tr")!;
      expect(within(row).getByText("Sent")).toBeInTheDocument();
    });

    it("a policy-blocked send shows 'Blocked by policy' in the Delivery column", async () => {
      vi.mocked(api.listInvitationsPaged).mockResolvedValue({
        items: [{ ...INV, status: "send_failed", delivery_status: "blocked", delivery_reason: "Not on the allowlist." }],
        totalCount: 1, totalPages: 1, page: 1, nextCursor: null,
      });
      renderSection("history");
      await waitFor(() => expect(screen.getByText("sent@example.com")).toBeInTheDocument());
      expect(screen.getByText("Blocked by policy")).toBeInTheDocument();
    });
  });

  describe("The Production banner is derived from transport AND policy together", () => {
    it("Production + null transport reads 'configured, but email delivery disabled', never 'enabled'", async () => {
      vi.mocked(api.getMailHealth).mockResolvedValue({
        ...HEALTH,
        transport: "null",
        sends_email: false,
        environment: "prod",
        invitation_policy: "production",
        delivery_enabled: false,
        delivery_label: "Production configured, but email delivery disabled",
      });
      renderSection();
      await waitFor(() =>
        expect(screen.getByText("Production configured, but email delivery disabled")).toBeInTheDocument(),
      );
      expect(screen.queryByText(/Live client delivery enabled/)).not.toBeInTheDocument();
    });

    it("Production + graph transport reads 'Live client delivery enabled'", async () => {
      vi.mocked(api.getMailHealth).mockResolvedValue({
        ...HEALTH,
        transport: "graph",
        sends_email: true,
        environment: "prod",
        invitation_policy: "production",
        delivery_enabled: true,
        delivery_label: "Production — Live client delivery enabled",
      });
      renderSection();
      await waitFor(() =>
        expect(screen.getByText("Production — Live client delivery enabled")).toBeInTheDocument(),
      );
    });
  });

  describe("Delivery Controls sub-tab", () => {
    it("shows the environment indicator and the effective allowlist with source badges", async () => {
      renderSection("controls");
      await waitFor(() =>
        expect(screen.getByText(/Development — Internal test delivery only/)).toBeInTheDocument(),
      );
      expect(screen.getByText("corp@dijitalteam.com")).toBeInTheDocument();
      expect(screen.getByText("madusankaweeriyasinghe20@gmail.com")).toBeInTheDocument();
      expect(screen.getByText("Environment")).toBeInTheDocument();
      expect(screen.getByText("Portal managed")).toBeInTheDocument();
      // the environment row is read-only
      const envRow = screen.getByText("corp@dijitalteam.com").closest("tr")!;
      expect(within(envRow).getByText("read-only")).toBeInTheDocument();
      expect(within(envRow).queryByRole("button", { name: /Remove/ })).not.toBeInTheDocument();
    });

    it("adding an approved recipient calls the CRUD API and never sends an invitation", async () => {
      vi.mocked(api.addMailAllowlistEntry).mockResolvedValue({
        id: "e2", normalized_email: "tester@dijitalteam.com", enabled: true, note: "", source: "portal_managed",
      });
      renderSection("controls");
      await waitFor(() => expect(screen.getByText("corp@dijitalteam.com")).toBeInTheDocument());
      fireEvent.change(screen.getByLabelText("Recipient email to approve"), {
        target: { value: "tester@dijitalteam.com" },
      });
      fireEvent.click(screen.getByRole("button", { name: /Add recipient/ }));
      await waitFor(() =>
        expect(api.addMailAllowlistEntry).toHaveBeenCalledWith(HEADERS, {
          email: "tester@dijitalteam.com",
          note: undefined,
        }),
      );
      expect(api.sendInvitation).not.toHaveBeenCalled();
      expect(api.resendInvitation).not.toHaveBeenCalled();
      expect(api.createInvitation).not.toHaveBeenCalled();
    });

    it("blocks an invalid or plus-addressed email before calling the API", async () => {
      renderSection("controls");
      await waitFor(() => expect(screen.getByText("corp@dijitalteam.com")).toBeInTheDocument());
      const input = screen.getByLabelText("Recipient email to approve");
      fireEvent.change(input, { target: { value: "not-an-email" } });
      expect(screen.getByText(/valid email address/i)).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Add recipient/ })).toBeDisabled();
      fireEvent.change(input, { target: { value: "corp+tag@dijitalteam.com" } });
      expect(screen.getByText(/Plus-addressed/i)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: /Add recipient/ }));
      expect(api.addMailAllowlistEntry).not.toHaveBeenCalled();
    });

    it("removing a portal-managed entry asks for confirmation", async () => {
      const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
      vi.mocked(api.deleteMailAllowlistEntry).mockResolvedValue({
        deleted: true, normalized_email: "madusankaweeriyasinghe20@gmail.com",
      });
      renderSection("controls");
      await waitFor(() =>
        expect(screen.getByText("madusankaweeriyasinghe20@gmail.com")).toBeInTheDocument(),
      );
      const row = screen.getByText("madusankaweeriyasinghe20@gmail.com").closest("tr")!;
      fireEvent.click(within(row).getByRole("button", { name: /Remove/ }));
      expect(confirmSpy).toHaveBeenCalled();
      expect(api.deleteMailAllowlistEntry).not.toHaveBeenCalled();
      confirmSpy.mockReturnValue(true);
      fireEvent.click(within(row).getByRole("button", { name: /Remove/ }));
      await waitFor(() => expect(api.deleteMailAllowlistEntry).toHaveBeenCalledWith(HEADERS, "e1"));
      confirmSpy.mockRestore();
    });
  });

  describe("showDeliveryControlsTab (Production defense-in-depth)", () => {
    it("never renders the Delivery Controls panel when showDeliveryControlsTab is false, even if activeSubsection is 'controls'", async () => {
      renderSection("controls", false);
      await waitFor(() => expect(api.getMailHealth).toHaveBeenCalled());
      expect(screen.queryByText("Invitation Delivery Controls")).not.toBeInTheDocument();
      expect(api.getInvitationDeliveryControls).not.toHaveBeenCalled();
    });
  });

  describe("Entra match (2.13.0)", () => {
    it("shows the friendly label for each match state, never the raw backend value", async () => {
      vi.mocked(api.listInvitationCandidates).mockResolvedValue([
        { ...CAND, email: "a@example.com", entra_match: "oid" },
        { ...CAND, email: "b@example.com", entra_match: "email" },
        { ...CAND, email: "c@example.com", entra_match: "not_synced" },
        { ...CAND, email: "d@example.com", entra_match: "none" },
      ]);
      renderSection();
      await waitFor(() => expect(screen.getByText("a@example.com")).toBeInTheDocument());
      const rowFor = (email: string) => screen.getByText(email).closest("tr")!;
      expect(within(rowFor("a@example.com")).getByText("Matched by ID")).toBeInTheDocument();
      expect(within(rowFor("b@example.com")).getByText("Matched by email")).toBeInTheDocument();
      expect(within(rowFor("c@example.com")).getByText("Not checked")).toBeInTheDocument();
      expect(within(rowFor("d@example.com")).getByText("None")).toBeInTheDocument();
      // "not_synced" must never render as - or be confused with - a genuine "None"
      expect(screen.queryByText("not_synced")).not.toBeInTheDocument();
    });

    it("Refresh directory shows a loading state, then a success summary and reloads candidates", async () => {
      let resolve!: (v: Awaited<ReturnType<typeof api.refreshEntraDirectory>>) => void;
      vi.mocked(api.refreshEntraDirectory).mockImplementation(
        () => new Promise((r) => (resolve = r)),
      );
      renderSection();
      await waitFor(() => expect(screen.getByText("new.hire@example.com")).toBeInTheDocument());
      const callsBefore = vi.mocked(api.listInvitationCandidates).mock.calls.length;

      fireEvent.click(screen.getByRole("button", { name: /Refresh directory/i }));
      expect(screen.getByText(/Checking Entra directory/i)).toBeInTheDocument();

      resolve({
        synced: true, users_retrieved: 10, created: 2, updated: 1, removed: 0, unchanged: 7,
        error: null, permission_denied: false,
      });
      await waitFor(() =>
        expect(screen.getByLabelText(/Entra matching sync status/i)).toBeInTheDocument(),
      );
      const status = screen.getByLabelText(/Entra matching sync status/i);
      expect(status.textContent).toMatch(/2 new/i);
      expect(status.textContent).toMatch(/1 updated/i);
      expect(status.textContent).toMatch(/0 removed/i);
      await waitFor(() =>
        expect(vi.mocked(api.listInvitationCandidates).mock.calls.length).toBeGreaterThan(callsBefore),
      );
    });

    it("Refresh directory shows a clear permission-denied message on failure, without crashing", async () => {
      vi.mocked(api.refreshEntraDirectory).mockResolvedValue({
        synced: false, users_retrieved: 0, created: 0, updated: 0, removed: 0, unchanged: 0,
        error: "GET ... returned 403", permission_denied: true,
      });
      renderSection();
      await waitFor(() => expect(screen.getByText("new.hire@example.com")).toBeInTheDocument());
      fireEvent.click(screen.getByRole("button", { name: /Refresh directory/i }));
      await waitFor(() =>
        expect(screen.getByLabelText(/Entra matching sync status/i).textContent).toMatch(/permission not yet granted/i),
      );
    });

    it("shows a 'never synced' state when the directory has not yet synced", async () => {
      renderSection();
      await waitFor(() =>
        expect(screen.getByLabelText(/Entra matching sync status/i).textContent).toMatch(/has not synced yet/i),
      );
    });

    it("shows the last successful sync time, and updates it after a successful manual refresh", async () => {
      vi.mocked(api.getEntraDirectoryStatus).mockResolvedValue({
        last_success_at: "2026-10-12T11:48:23Z", last_attempted_at: "2026-10-12T11:48:23Z", last_error: "",
      });
      vi.mocked(api.refreshEntraDirectory).mockResolvedValue({
        synced: true, users_retrieved: 968, created: 0, updated: 968, removed: 0, unchanged: 0,
        error: null, permission_denied: false,
      });
      renderSection();
      await waitFor(() =>
        expect(screen.getByLabelText(/Entra matching sync status/i).textContent).toMatch(/last synced/i),
      );
      expect(screen.getByLabelText(/Entra matching sync status/i).textContent).not.toMatch(/has not synced yet/i);

      vi.mocked(api.getEntraDirectoryStatus).mockResolvedValue({
        last_success_at: "2026-10-12T12:30:00Z", last_attempted_at: "2026-10-12T12:30:00Z", last_error: "",
      });
      fireEvent.click(screen.getByRole("button", { name: /Refresh directory/i }));
      await waitFor(() =>
        expect(vi.mocked(api.getEntraDirectoryStatus).mock.calls.length).toBeGreaterThan(1),
      );
    });
  });
});
