import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccessLookupSection } from "@/components/admin/AccessLookupSection";
import { api, type AccessLookupDetail, type AccessLookupSummary } from "@/lib/api";

/**
 * Access Lookup (v2.9.0; async combobox + Clear + "Manage team visibility"
 * added v2.10.0) - consolidated, read-only pre-login identity inspection
 * tool. Covers loading/empty/no-result/error/retry states, the async
 * ARIA combobox (keyboard nav, free-text submit), Clear, source badges in
 * the detail pane, and the contextual "Manage team visibility" action.
 */
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      searchAccessLookup: vi.fn(),
      getAccessLookupDetail: vi.fn(),
    },
  };
});

const HEADERS = { Authorization: "Bearer x" };

const SUMMARY: AccessLookupSummary = {
  email_normalized: "bp.manager@example.com",
  display_name: "BP Manager",
  provisioning_state: "not_signed_in",
  client_names: ["Acme Corp"],
  access_types: ["BUSINESS_PARTNER"],
  invitation_state: null,
  preassignment_state: null,
  effective_employee_count: 1,
  last_relevant_update_at: null,
};

const DETAIL: AccessLookupDetail = {
  email_normalized: "bp.manager@example.com",
  display_name: "BP Manager",
  provisioning_state: "not_signed_in",
  bamboo_relationships: [
    {
      client_id: "c1",
      client_name: "Acme Corp",
      relationship_type: "BUSINESS_PARTNER",
      employee_count: 1,
      employee_names: ["Nadia Silva"],
      source_label: "BambooHR",
      is_active: true,
    },
  ],
  preassignment: null,
  provisioned_access: null,
  overrides: { portal_added_employee_names: [], hidden_employee_names: [] },
  invitation: null,
  effective_access: { employee_total: 1, employee_names: ["Nadia Silva"], breakdown_by_source: { business_partner: 1 } },
};

// A pending TEAM_SCOPED CLIENT_MANAGER preassignment - the shape that
// makes "Manage team visibility" applicable (v2.10.0 §3).
const TEAM_SCOPED_DETAIL: AccessLookupDetail = {
  ...DETAIL,
  preassignment: {
    id: "pa-1",
    client_id: "c1",
    intended_role: "CLIENT_MANAGER",
    client_hint_name: "Acme Corp",
    manager_scope: "TEAM_SCOPED",
    selected_team_member_names: ["Nadia Silva"],
    status: "PENDING",
    created_at: "2026-01-01T00:00:00Z",
    conversion_state: "pending",
  },
};

beforeEach(() => {
  vi.mocked(api.searchAccessLookup).mockReset();
  vi.mocked(api.getAccessLookupDetail).mockReset();
});

function renderSection(overrides: Partial<React.ComponentProps<typeof AccessLookupSection>> = {}) {
  return render(
    <AccessLookupSection
      headers={HEADERS}
      hidden={false}
      initialOptions={[]}
      canManageTeamVisibility={false}
      onManageTeamVisibility={() => {}}
      {...overrides}
    />,
  );
}

async function typeQuery(user: ReturnType<typeof userEvent.setup>, text: string) {
  const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
  await user.type(input, text);
}

describe("AccessLookupSection", () => {
  it("shows a bounded, real initial list of portal users on focus, before any query is typed (v2.11.0)", async () => {
    const user = userEvent.setup();
    const initial: AccessLookupSummary[] = [
      { ...SUMMARY, email_normalized: "alice@example.com", display_name: "Alice Admin", provisioning_state: "provisioned" },
      { ...SUMMARY, email_normalized: "bob@example.com", display_name: "Bob Builder", provisioning_state: "provisioned" },
    ];
    renderSection({ initialOptions: initial });
    const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
    // The combobox's popup only renders once open - focusing it is what a
    // real user does first; it must show real, selectable rows, not just
    // instructional text (the exact gap this release closes).
    await user.click(input);
    expect(await screen.findByRole("option", { name: /Alice Admin/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Bob Builder/ })).toBeInTheDocument();
    expect(
      screen.getByText(
        "Showing available portal users. Start typing to also search BambooHR contacts, preassignments, invitations or another email address.",
      ),
    ).toBeInTheDocument();
    // Typing a search never calls searchAccessLookup for the pristine list -
    // confirms the initial list is rendered purely from the already-fetched
    // prop, never a fresh network call on open.
    expect(api.searchAccessLookup).not.toHaveBeenCalled();
  });

  it("shows a distinct empty message when there are no initial options and nothing has been typed", async () => {
    const user = userEvent.setup();
    renderSection({ initialOptions: [] });
    const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
    await user.click(input);
    expect(
      await screen.findByText(
        "No portal users available yet. Start typing to search BambooHR contacts, preassignments and invitations.",
      ),
    ).toBeInTheDocument();
  });

  it("the dropdown chevron opens the popup (showing the initial list) without typing", async () => {
    const user = userEvent.setup();
    const initial: AccessLookupSummary[] = [SUMMARY];
    renderSection({ initialOptions: initial });
    // The chevron is aria-hidden (decorative), so it's located structurally
    // rather than by accessible name - the input itself carries the real
    // combobox semantics, per Combobox's own contract.
    const root = screen.getByRole("combobox", { name: "Search by email, name or client" }).parentElement!;
    const chevron = root.querySelector('button[aria-hidden="true"]');
    expect(chevron).not.toBeNull();
    await user.click(chevron as HTMLButtonElement);
    expect(await screen.findByRole("option", { name: /BP Manager/ })).toBeInTheDocument();
  });

  it("typing replaces the initial list with full server-side search results", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([
      { ...SUMMARY, email_normalized: "nadia@example.com", display_name: "Nadia Silva" },
    ]);
    const user = userEvent.setup();
    const initial: AccessLookupSummary[] = [
      { ...SUMMARY, email_normalized: "alice@example.com", display_name: "Alice Admin" },
    ];
    renderSection({ initialOptions: initial });

    const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
    await user.click(input);
    expect(await screen.findByRole("option", { name: /Alice Admin/ })).toBeInTheDocument();

    await typeQuery(user, "nadia");
    await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalledWith(HEADERS, "nadia", 25));
    expect(await screen.findByRole("option", { name: /Nadia Silva/ })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /Alice Admin/ })).not.toBeInTheDocument();
  });

  it("searches and renders a suggestion with correct ARIA combobox semantics", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    const user = userEvent.setup();
    renderSection();

    const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
    await typeQuery(user, "bp.manager");

    await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalledWith(HEADERS, "bp.manager", 25));
    expect(input).toHaveAttribute("aria-expanded", "true");
    const option = await screen.findByRole("option", { name: /BP Manager/ });
    expect(option).toBeInTheDocument();
  });

  it("shows an empty state when the search returns no matches", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([]);
    const user = userEvent.setup();
    renderSection();

    await typeQuery(user, "nobody");

    await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalled());
    expect(await screen.findByText(/No matches found/)).toBeInTheDocument();
  });

  it("shows a retry affordance on search error and recovers on retry", async () => {
    vi.mocked(api.searchAccessLookup).mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce([SUMMARY]);
    const user = userEvent.setup();
    renderSection();

    await typeQuery(user, "bp.manager");
    const retry = await screen.findByText("Retry");
    await user.click(retry);

    await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalledTimes(2));
    // Clicking the external Retry button blurs/closes the combobox's own
    // popup - refocus the input to reopen it and see the now-successful
    // result, same as a real user would.
    const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
    await user.click(input);
    expect(await screen.findByRole("option", { name: /BP Manager/ })).toBeInTheDocument();
  });

  it("loads full detail (including source badges) when a suggestion is selected via the keyboard", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(DETAIL);
    const user = userEvent.setup();
    renderSection();

    await typeQuery(user, "bp.manager");
    await screen.findByRole("option", { name: /BP Manager/ });
    // Keyboard-only selection: ArrowDown to the first option, Enter to commit.
    await user.keyboard("{ArrowDown}{Enter}");

    await waitFor(() =>
      expect(api.getAccessLookupDetail).toHaveBeenCalledWith(HEADERS, "bp.manager@example.com"),
    );
    expect(await screen.findByText("BambooHR")).toBeInTheDocument();
    expect(screen.getAllByText(/Nadia Silva/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Total employees visible/)).toBeInTheDocument();
  });

  it("looks up a manually-typed email directly on Enter, even when it matches no suggestion (free text)", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([]);
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(DETAIL);
    const user = userEvent.setup();
    renderSection();

    await typeQuery(user, "bp.manager@example.com");
    await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalled());
    await user.keyboard("{Enter}");

    await waitFor(() =>
      expect(api.getAccessLookupDetail).toHaveBeenCalledWith(HEADERS, "bp.manager@example.com"),
    );
    expect(await screen.findByText("BambooHR")).toBeInTheDocument();
  });

  it("Clear resets query, suggestions, selected identity, detail and errors in one action", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(DETAIL);
    const user = userEvent.setup();
    renderSection();

    await typeQuery(user, "bp.manager");
    await screen.findByRole("option", { name: /BP Manager/ });
    await user.keyboard("{ArrowDown}{Enter}");
    await screen.findByText("BambooHR");

    const clearButton = screen.getByRole("button", { name: "Clear Access Lookup search" });
    await user.click(clearButton);

    const input = screen.getByRole("combobox", { name: "Search by email, name or client" }) as HTMLInputElement;
    expect(input.value).toBe("");
    expect(screen.getByText("Select a search result to see its full access detail.")).toBeInTheDocument();
    expect(screen.queryByText("BambooHR")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Clear Access Lookup search" })).not.toBeInTheDocument();
    // Reopen the (now-empty, no initialOptions here) popup to confirm the
    // pristine empty state is back, not a stale search result.
    await user.click(input);
    expect(
      await screen.findByText(
        "No portal users available yet. Start typing to search BambooHR contacts, preassignments and invitations.",
      ),
    ).toBeInTheDocument();
  });

  it("Clear also restores the bounded initial list (not an empty popup) when one is available", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(DETAIL);
    const user = userEvent.setup();
    const initial: AccessLookupSummary[] = [
      { ...SUMMARY, email_normalized: "alice@example.com", display_name: "Alice Admin" },
    ];
    renderSection({ initialOptions: initial });

    await typeQuery(user, "bp.manager");
    await screen.findByRole("option", { name: /BP Manager/ });
    await user.keyboard("{ArrowDown}{Enter}");
    await screen.findByText("BambooHR");

    await user.click(screen.getByRole("button", { name: "Clear Access Lookup search" }));

    const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
    await user.click(input);
    expect(await screen.findByRole("option", { name: /Alice Admin/ })).toBeInTheDocument();
  });

  it('"Manage team visibility" is hidden without the permission, even for an applicable TEAM_SCOPED preassignment', async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(TEAM_SCOPED_DETAIL);
    const user = userEvent.setup();
    renderSection({ canManageTeamVisibility: false });

    await typeQuery(user, "bp.manager");
    await screen.findByRole("option", { name: /BP Manager/ });
    await user.keyboard("{ArrowDown}{Enter}");
    await screen.findByText(/Total employees visible/);

    expect(screen.queryByRole("button", { name: "Manage team visibility" })).not.toBeInTheDocument();
  });

  it('"Manage team visibility" is hidden when there is no applicable TEAM_SCOPED relationship, even with the permission', async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(DETAIL); // no preassignment at all
    const user = userEvent.setup();
    renderSection({ canManageTeamVisibility: true });

    await typeQuery(user, "bp.manager");
    await screen.findByRole("option", { name: /BP Manager/ });
    await user.keyboard("{ArrowDown}{Enter}");
    await screen.findByText(/Total employees visible/);

    expect(screen.queryByRole("button", { name: "Manage team visibility" })).not.toBeInTheDocument();
  });

  it('"Manage team visibility" navigates with {email_normalized, client_id} when applicable and permitted', async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(TEAM_SCOPED_DETAIL);
    const onManageTeamVisibility = vi.fn();
    const user = userEvent.setup();
    renderSection({ canManageTeamVisibility: true, onManageTeamVisibility });

    await typeQuery(user, "bp.manager");
    await screen.findByRole("option", { name: /BP Manager/ });
    await user.keyboard("{ArrowDown}{Enter}");

    const manageButton = await screen.findByRole("button", { name: "Manage team visibility" });
    await user.click(manageButton);

    expect(onManageTeamVisibility).toHaveBeenCalledWith({
      email_normalized: "bp.manager@example.com",
      client_id: "c1",
    });
  });

  describe("loading indicator and chevron (v2.11.1)", () => {
    it("shows the shared inline spinner (not the chevron) while the initial options list is loading", async () => {
      renderSection({ initialOptions: [], initialOptionsLoading: true });
      expect(screen.getByRole("status", { name: "Loading suggestions…" })).toBeInTheDocument();
      // Never both at once: the chevron is swapped out entirely while loading.
      const root = screen.getByRole("combobox", { name: "Search by email, name or client" }).parentElement!;
      expect(root.querySelector('button[aria-hidden="true"]')).toBeNull();
    });

    it("spinner disappears and the chevron returns once the initial options finish loading", async () => {
      const { rerender } = renderSection({ initialOptions: [], initialOptionsLoading: true });
      expect(screen.getByRole("status", { name: "Loading suggestions…" })).toBeInTheDocument();

      rerender(
        <AccessLookupSection
          headers={HEADERS}
          hidden={false}
          initialOptions={[SUMMARY]}
          initialOptionsLoading={false}
          canManageTeamVisibility={false}
          onManageTeamVisibility={() => {}}
        />,
      );

      expect(screen.queryByRole("status", { name: "Loading suggestions…" })).not.toBeInTheDocument();
      const root = screen.getByRole("combobox", { name: "Search by email, name or client" }).parentElement!;
      expect(root.querySelector('button[aria-hidden="true"]')).not.toBeNull();
    });

    it("shows the spinner while a typed search is in flight, and the typed value stays visible and editable", async () => {
      let resolveSearch!: (rows: AccessLookupSummary[]) => void;
      vi.mocked(api.searchAccessLookup).mockImplementation(
        () => new Promise((res) => { resolveSearch = res; }),
      );
      const user = userEvent.setup();
      renderSection();

      await typeQuery(user, "bp.manager");
      await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalled());

      expect(screen.getByRole("status", { name: "Loading suggestions…" })).toBeInTheDocument();
      const input = screen.getByRole("combobox", { name: "Search by email, name or client" }) as HTMLInputElement;
      expect(input.value).toBe("bp.manager");
      expect(input).not.toBeDisabled();

      resolveSearch([SUMMARY]);
      await waitFor(() =>
        expect(screen.queryByRole("status", { name: "Loading suggestions…" })).not.toBeInTheDocument(),
      );
    });

    it("spinner disappears after an empty search response", async () => {
      let resolveSearch!: (rows: AccessLookupSummary[]) => void;
      vi.mocked(api.searchAccessLookup).mockImplementation(
        () => new Promise((res) => { resolveSearch = res; }),
      );
      const user = userEvent.setup();
      renderSection();

      await typeQuery(user, "nobody");
      await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalled());
      expect(screen.getByRole("status", { name: "Loading suggestions…" })).toBeInTheDocument();

      resolveSearch([]);
      await waitFor(() =>
        expect(screen.queryByRole("status", { name: "Loading suggestions…" })).not.toBeInTheDocument(),
      );
    });

    it("spinner disappears after a failed search response", async () => {
      let rejectSearch!: (err: Error) => void;
      vi.mocked(api.searchAccessLookup).mockImplementation(
        () => new Promise((_res, rej) => { rejectSearch = rej; }),
      );
      const user = userEvent.setup();
      renderSection();

      await typeQuery(user, "bp.manager");
      await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalled());
      expect(screen.getByRole("status", { name: "Loading suggestions…" })).toBeInTheDocument();

      rejectSearch(new Error("network down"));
      await waitFor(() =>
        expect(screen.queryByRole("status", { name: "Loading suggestions…" })).not.toBeInTheDocument(),
      );
      // The error text legitimately appears twice (the field's own error
      // paragraph, and the dropdown's emptyMessage) - assert via the
      // unambiguous Retry affordance instead, same as the existing retry
      // test in this file.
      expect(await screen.findByText("Retry")).toBeInTheDocument();
    });

    it("Clear resets the loading/open presentation along with everything else, even mid-search", async () => {
      vi.mocked(api.searchAccessLookup).mockImplementation(() => new Promise(() => {})); // never resolves
      const user = userEvent.setup();
      renderSection();

      await typeQuery(user, "bp.manager");
      await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalled());
      expect(screen.getByRole("status", { name: "Loading suggestions…" })).toBeInTheDocument();

      await user.click(screen.getByRole("button", { name: "Clear Access Lookup search" }));

      expect(screen.queryByRole("status", { name: "Loading suggestions…" })).not.toBeInTheDocument();
      const input = screen.getByRole("combobox", { name: "Search by email, name or client" }) as HTMLInputElement;
      expect(input.value).toBe("");
    });
  });

  it("is reachable by keyboard: the search combobox is a focusable control with correct ARIA attributes", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    const user = userEvent.setup();
    renderSection();

    const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
    input.focus();
    expect(input).toHaveFocus();
    expect(input).toHaveAttribute("aria-expanded");

    await typeQuery(user, "bp.manager");
    await screen.findByRole("option", { name: /BP Manager/ });
    expect(input).toHaveAttribute("aria-expanded", "true");
    // aria-activedescendant is only set once an option is actually
    // highlighted via keyboard navigation, not merely because the popup
    // is open - confirm both states explicitly.
    await user.keyboard("{ArrowDown}");
    expect(input).toHaveAttribute("aria-activedescendant");
  });
});
