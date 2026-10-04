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
  it("shows a prompt before any query is typed", async () => {
    const user = userEvent.setup();
    renderSection();
    const input = screen.getByRole("combobox", { name: "Search by email, name or client" });
    expect(input).toBeInTheDocument();
    // The combobox's popup (and therefore its empty-state message) only
    // renders once open - focusing it is what a real user does before
    // seeing this prompt, same as any native search affordance.
    await user.click(input);
    expect(await screen.findByText("Start typing to search.")).toBeInTheDocument();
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
    // Reopen the (now-empty) popup to confirm the pristine prompt is back.
    await user.click(input);
    expect(await screen.findByText("Start typing to search.")).toBeInTheDocument();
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
