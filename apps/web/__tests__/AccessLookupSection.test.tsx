import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccessLookupSection } from "@/components/admin/AccessLookupSection";
import { api, type AccessLookupDetail, type AccessLookupSummary } from "@/lib/api";

/**
 * Access Lookup (v2.9.0) - consolidated, read-only pre-login identity
 * inspection tool. Covers loading/empty/no-result/error/retry states,
 * source badges, and that selecting a result loads its full detail.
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

beforeEach(() => {
  vi.mocked(api.searchAccessLookup).mockReset();
  vi.mocked(api.getAccessLookupDetail).mockReset();
});

async function typeQuery(user: ReturnType<typeof userEvent.setup>, text: string) {
  const input = screen.getByLabelText("Search by email, name or client");
  await user.type(input, text);
}

describe("AccessLookupSection", () => {
  it("shows a prompt before any query is typed", () => {
    render(<AccessLookupSection headers={HEADERS} hidden={false} />);
    expect(screen.getByText("Start typing to search.")).toBeInTheDocument();
  });

  it("searches and renders results with provisioning state and access-type badges", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    const user = userEvent.setup();
    render(<AccessLookupSection headers={HEADERS} hidden={false} />);

    await typeQuery(user, "bp.manager");

    await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalledWith(HEADERS, "bp.manager", 25));
    expect(await screen.findByText("BP Manager")).toBeInTheDocument();
    expect(screen.getByText("Not yet signed in")).toBeInTheDocument();
    expect(screen.getByText("BUSINESS_PARTNER")).toBeInTheDocument();
  });

  it("shows an empty state when the search returns no matches", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([]);
    const user = userEvent.setup();
    render(<AccessLookupSection headers={HEADERS} hidden={false} />);

    await typeQuery(user, "nobody");

    await waitFor(() => expect(api.searchAccessLookup).toHaveBeenCalled());
    expect(await screen.findByText(/No matches found/)).toBeInTheDocument();
  });

  it("shows a retry affordance on search error and recovers on retry", async () => {
    vi.mocked(api.searchAccessLookup).mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce([SUMMARY]);
    const user = userEvent.setup();
    render(<AccessLookupSection headers={HEADERS} hidden={false} />);

    await typeQuery(user, "bp.manager");
    const retry = await screen.findByText("Retry");
    await user.click(retry);

    expect(await screen.findByText("BP Manager")).toBeInTheDocument();
  });

  it("loads full detail (including source badges) when a result is selected", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    vi.mocked(api.getAccessLookupDetail).mockResolvedValue(DETAIL);
    const user = userEvent.setup();
    render(<AccessLookupSection headers={HEADERS} hidden={false} />);

    await typeQuery(user, "bp.manager");
    const row = await screen.findByText("BP Manager");
    await user.click(row);

    await waitFor(() =>
      expect(api.getAccessLookupDetail).toHaveBeenCalledWith(HEADERS, "bp.manager@example.com"),
    );
    expect(await screen.findByText("BambooHR")).toBeInTheDocument();
    expect(screen.getAllByText(/Nadia Silva/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Total employees visible/)).toBeInTheDocument();
  });

  it("is reachable by keyboard: the search input and result buttons are focusable controls", async () => {
    vi.mocked(api.searchAccessLookup).mockResolvedValue([SUMMARY]);
    const user = userEvent.setup();
    render(<AccessLookupSection headers={HEADERS} hidden={false} />);

    await typeQuery(user, "bp.manager");
    const resultButton = await screen.findByRole("button", { name: /BP Manager/ });
    resultButton.focus();
    expect(resultButton).toHaveFocus();
  });
});
