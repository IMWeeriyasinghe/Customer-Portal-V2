import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";

let mockServices: Record<string, string[]> = {};
let mockViewing: unknown = null;
let mockReadOnly = false;

vi.mock("next/navigation", () => ({
  usePathname: () => "/services/merchandise",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({ headers: { Authorization: "Bearer fake" }, viewAsKey: null, loading: false }),
}));
vi.mock("@/lib/MeContext", () => ({
  useMe: () => ({
    me: {
      user_id: "u1", email: "cu@example.com", display_name: "Client User", is_portal_admin: false,
      client_relationships: [], visible_client_count: 1, represented_client_count: 1, visible_employee_count: 1,
      client_scope_kind: "client", is_business_partner: false, viewing_as: mockViewing, roles: [], permissions: [],
      client_services: mockServices, client_services_read_only: mockReadOnly,
    },
    loading: false,
  }),
}));
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    api: {
      ...actual.api,
      getMerchandiseCatalogue: vi.fn(),
      submitMerchandiseRequest: vi.fn(),
      listAdminMerchandiseRequests: vi.fn(),
      reconcileMerchandiseRequest: vi.fn(),
      releaseMerchandiseRequest: vi.fn(),
      linkMerchandiseTicket: vi.fn(),
    },
  };
});

import { api, ApiError, type MerchandiseRequestResult, type MerchandiseStatus } from "@/lib/api";
import { MerchandiseRequestView } from "@/components/services/MerchandiseRequestView";
import { MerchandiseRequestsSection } from "@/components/admin/MerchandiseRequestsSection";
import { ServicesHub } from "@/components/services/ServicesHub";

const ITEMS = [
  { key: "t_shirt", label: "T-Shirt", description: "A branded T-shirt." },
  { key: "gift_voucher", label: "Gift Voucher", description: "A voucher." },
  { key: "gift_hamper", label: "Gift Hamper", description: "A hamper." },
  { key: "wellness_pack", label: "Wellness Pack", description: "A pack." },
  { key: "other", label: "Other / Custom Request", description: "Anything else." },
];
const CATALOGUE = { items: ITEMS, eligible_clients: [{ id: "c-a", name: "Acme Corp" }], ticket_mode: "null" as const };

function result(
  status: MerchandiseStatus,
  message: string,
  extra: Partial<MerchandiseRequestResult> = {},
): MerchandiseRequestResult {
  return {
    id: "r1", reference: "MR-ABCD1234", status, client_id: "c-a", item_key: "gift_hamper", item_label: "Gift Hamper",
    submitted_at: null, created_at: "2026-11-18T00:00:00Z", hubspot_ticket_id: null, message, ...extra,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockServices = { merchandise: ["c-a"] };
  mockViewing = null;
  mockReadOnly = false;
  vi.mocked(api.getMerchandiseCatalogue).mockResolvedValue(CATALOGUE);
});

async function pickHamper() {
  await waitFor(() => expect(screen.getByRole("radio", { name: /Gift Hamper/ })).toBeInTheDocument());
  fireEvent.click(screen.getByRole("radio", { name: /Gift Hamper/ }));
}

describe("MerchandiseRequestView", () => {
  it("offers the four standard items plus Other / Custom Request and no client picker for a single client", async () => {
    render(<MerchandiseRequestView />);
    await waitFor(() => expect(screen.getAllByRole("radio")).toHaveLength(5));
    expect(screen.getByRole("radio", { name: /Other \/ Custom Request/ })).toBeInTheDocument();
    expect(screen.getByText(/most common requests/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Client")).not.toBeInTheDocument();
    expect(screen.getByText(/HubSpot submission is disabled in this environment/)).toBeInTheDocument();
  });

  it("requires an item before submitting", async () => {
    render(<MerchandiseRequestView />);
    await waitFor(() => expect(screen.getAllByRole("radio")).toHaveLength(5));
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose an item.");
    expect(api.submitMerchandiseRequest).not.toHaveBeenCalled();
  });

  it("shows the DEV recorded wording and never claims a ticket", async () => {
    vi.mocked(api.submitMerchandiseRequest).mockResolvedValue(
      result("RECORDED_ONLY", "Request recorded in DEV — HubSpot submission is disabled."),
    );
    render(<MerchandiseRequestView />);
    await pickHamper();
    fireEvent.change(screen.getByLabelText(/Additional details/), { target: { value: "For the offsite" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent("Request recorded");
    expect(status).toHaveTextContent("Request recorded in DEV — HubSpot submission is disabled.");
    expect(status).toHaveTextContent("MR-ABCD1234");
    expect(vi.mocked(api.submitMerchandiseRequest).mock.calls[0][1]).toMatchObject({
      client_id: "c-a", item_key: "gift_hamper", comment: "For the offsite", quantity: 1,
    });
    expect(vi.mocked(api.submitMerchandiseRequest).mock.calls[0][1].custom_item_name).toBeUndefined();
  });

  it("reuses the same idempotency key on retry and only rotates it for a new request", async () => {
    vi.mocked(api.submitMerchandiseRequest)
      .mockRejectedValueOnce(new ApiError(502, "Request MR-1 could not be submitted. Please try again."))
      .mockResolvedValueOnce(result("SUBMITTED", "Your request MR-ABCD1234 has been received by Dijital Team."))
      .mockResolvedValueOnce(result("SUBMITTED", "ok"));
    render(<MerchandiseRequestView />);
    await pickHamper();
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be submitted");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Request received");
    const calls = vi.mocked(api.submitMerchandiseRequest).mock.calls;
    expect(calls[1][1].idempotency_key).toBe(calls[0][1].idempotency_key);

    fireEvent.click(screen.getByRole("button", { name: "Submit another request" }));
    await pickHamper();
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    await waitFor(() => expect(calls).toHaveLength(3));
    expect(calls[2][1].idempotency_key).not.toBe(calls[0][1].idempotency_key);
  });

  it("changing the item after an error starts a new request (new key)", async () => {
    vi.mocked(api.submitMerchandiseRequest)
      .mockRejectedValueOnce(new ApiError(502, "could not be submitted"))
      .mockResolvedValueOnce(result("SUBMITTED", "ok"));
    render(<MerchandiseRequestView />);
    await pickHamper();
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("radio", { name: /T-Shirt/ }));
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    await waitFor(() => expect(vi.mocked(api.submitMerchandiseRequest).mock.calls).toHaveLength(2));
    const calls = vi.mocked(api.submitMerchandiseRequest).mock.calls;
    expect(calls[1][1].idempotency_key).not.toBe(calls[0][1].idempotency_key);
  });

  it("an uncertain outcome asks the user not to resubmit and checks status with the same key", async () => {
    vi.mocked(api.submitMerchandiseRequest)
      .mockResolvedValueOnce(result("UNCERTAIN", "We're confirming request MR-ABCD1234 with Dijital Team. Please don't submit it again — check its status shortly."))
      .mockResolvedValueOnce(result("SUBMITTED", "Your request MR-ABCD1234 has been received by Dijital Team.", { hubspot_ticket_id: "77" }));
    render(<MerchandiseRequestView />);
    await pickHamper();
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent("We're confirming your request");
    expect(screen.queryByRole("button", { name: "Submit another request" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Check status" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Request received"));
    const calls = vi.mocked(api.submitMerchandiseRequest).mock.calls;
    expect(calls[1][1].idempotency_key).toBe(calls[0][1].idempotency_key);
  });

  it("disables the submit button while a request is in flight (no double submit)", async () => {
    let resolve: (v: unknown) => void = () => {};
    vi.mocked(api.submitMerchandiseRequest).mockImplementation(() => new Promise((r) => { resolve = r as (v: unknown) => void; }));
    render(<MerchandiseRequestView />);
    await pickHamper();
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(screen.getByRole("button", { name: "Submitting…" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Submitting…" }));
    expect(api.submitMerchandiseRequest).toHaveBeenCalledTimes(1);
    resolve(result("SUBMITTED", "ok"));
    await screen.findByRole("status");
  });

  it("is shown read-only while viewing as someone else and never submits", async () => {
    mockViewing = { session_id: "s", target_display_name: "Carla Client" };
    mockReadOnly = true;
    vi.mocked(api.getMerchandiseCatalogue).mockResolvedValue({ ...CATALOGUE, read_only: true });
    render(<MerchandiseRequestView />);
    await waitFor(() => expect(screen.getAllByRole("radio")).toHaveLength(5));
    expect(screen.getByRole("note")).toHaveTextContent(/Preview only - you are viewing as Carla Client/);
    for (const radio of screen.getAllByRole("radio")) expect(radio).toBeDisabled();
    const submit = screen.getByRole("button", { name: "Submit request" });
    expect(submit).toBeDisabled();
    fireEvent.submit(screen.getByRole("form", { name: "Merchandise request" }));
    expect(api.submitMerchandiseRequest).not.toHaveBeenCalled();
  });

  it("sends the quantity with a standard item", async () => {
    vi.mocked(api.submitMerchandiseRequest).mockResolvedValue(result("RECORDED_ONLY", "ok", { quantity: 5 }));
    render(<MerchandiseRequestView />);
    await pickHamper();
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("status")).toHaveTextContent("5");
    expect(vi.mocked(api.submitMerchandiseRequest).mock.calls[0][1]).toMatchObject({ quantity: 5 });
  });

  it("rejects a quantity that is not a positive whole number", async () => {
    render(<MerchandiseRequestView />);
    await pickHamper();
    for (const bad of ["0", "1.5", ""]) {
      fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: bad } });
      fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("Enter a quantity between 1 and 1000.");
    }
    expect(api.submitMerchandiseRequest).not.toHaveBeenCalled();
  });

  it("requires a name and a meaningful description for a custom request, then sends both", async () => {
    vi.mocked(api.submitMerchandiseRequest).mockResolvedValue(
      result("RECORDED_ONLY", "ok", { item_key: "other", item_label: "Other / Custom Request", custom_item_name: "Umbrellas", quantity: 20 }),
    );
    render(<MerchandiseRequestView />);
    await waitFor(() => expect(screen.getAllByRole("radio")).toHaveLength(5));
    fireEvent.click(screen.getByRole("radio", { name: /Other \/ Custom Request/ }));
    const submit = () => fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    submit();
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter the name of the item you need.");
    fireEvent.change(screen.getByLabelText("Custom item name"), { target: { value: "Umbrellas" } });
    fireEvent.change(screen.getByLabelText("Request description"), { target: { value: "short" } });
    submit();
    expect(await screen.findByRole("alert")).toHaveTextContent("Describe your request (at least 10 characters).");
    expect(api.submitMerchandiseRequest).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Request description"), { target: { value: "Twenty navy umbrellas with logo" } });
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "20" } });
    submit();
    const status = await screen.findByRole("status");
    expect(status).toHaveTextContent("Other / Custom Request: Umbrellas");
    expect(vi.mocked(api.submitMerchandiseRequest).mock.calls[0][1]).toMatchObject({
      item_key: "other", custom_item_name: "Umbrellas", comment: "Twenty navy umbrellas with logo", quantity: 20,
    });
  });

  it("shows a client picker for multi-client users", async () => {
    vi.mocked(api.getMerchandiseCatalogue).mockResolvedValue({
      ...CATALOGUE,
      eligible_clients: [{ id: "c-a", name: "Acme Corp" }, { id: "c-b", name: "Beta Logistics" }],
    });
    render(<MerchandiseRequestView />);
    await pickHamper();
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose the client");
  });
});

describe("ServicesHub with merchandise", () => {
  it("shows the merchandise card only when eligible", () => {
    mockServices = { brochures: ["c-a"], merchandise: ["c-a"] };
    render(<ServicesHub />);
    expect(screen.getByRole("link", { name: /Merchandise Requests/ })).toHaveAttribute("href", "/services/merchandise");
  });
});

const ADMIN_ROW = {
  id: "r1", reference: "MR-ABCD1234", status: "UNCERTAIN" as const, client_id: "c-a", client_name: "Acme Corp",
  item_key: "gift_hamper", item_label: "Gift Hamper", requester_name: "Client User", requester_email: "cu@example.com",
  comment: "For the offsite", quantity: 3, custom_item_name: null, hubspot_ticket_id: null, attempt_count: 1, last_error_code: "timeout",
  last_error: "HubSpot did not respond in time.", environment: "azure-dev", created_at: "2026-11-18T00:00:00Z",
  submitted_at: null, last_attempt_at: null, reconciled_at: null,
};

describe("MerchandiseRequestsSection", () => {
  beforeEach(() => {
    vi.mocked(api.listAdminMerchandiseRequests).mockResolvedValue({ items: [ADMIN_ROW], total: 1, page: 1, page_size: 25 });
  });

  it("lists requests and filters by status", async () => {
    render(<MerchandiseRequestsSection headers={{ Authorization: "Bearer fake" }} active viewAsActive={false} />);
    await waitFor(() => expect(screen.getByText(/MR-ABCD1234/)).toBeInTheDocument());
    expect(screen.getByText("Needs confirmation", { selector: "span" })).toBeInTheDocument();
    expect(screen.getByText(/Qty 3/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Filter by status"), { target: { value: "UNCERTAIN" } });
    await waitFor(() =>
      expect(api.listAdminMerchandiseRequests).toHaveBeenLastCalledWith(
        { Authorization: "Bearer fake" }, { status: "UNCERTAIN", page: 1, pageSize: 25 },
      ),
    );
  });

  it("reconciles, and requires a note before releasing for retry", async () => {
    vi.mocked(api.reconcileMerchandiseRequest).mockResolvedValue({ ...ADMIN_ROW });
    vi.mocked(api.releaseMerchandiseRequest).mockResolvedValue({ ...ADMIN_ROW, status: "FAILED" });
    render(<MerchandiseRequestsSection headers={{ Authorization: "Bearer fake" }} active viewAsActive={false} />);
    await waitFor(() => expect(screen.getByText(/MR-ABCD1234/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Check HubSpot again" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/no ticket found yet/);

    fireEvent.click(screen.getByRole("button", { name: /allow retry/ }));
    const confirm = screen.getByRole("button", { name: "Confirm" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/How did you confirm/), { target: { value: "Checked the pipeline" } });
    fireEvent.click(confirm);
    await waitFor(() =>
      expect(api.releaseMerchandiseRequest).toHaveBeenCalledWith({ Authorization: "Bearer fake" }, "r1", "Checked the pipeline"),
    );
  });

  it("links a ticket found manually", async () => {
    vi.mocked(api.linkMerchandiseTicket).mockResolvedValue({ ...ADMIN_ROW, status: "SUBMITTED", hubspot_ticket_id: "4242" });
    render(<MerchandiseRequestsSection headers={{ Authorization: "Bearer fake" }} active viewAsActive={false} />);
    await waitFor(() => expect(screen.getByText(/MR-ABCD1234/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Link a ticket" }));
    fireEvent.change(screen.getByLabelText("HubSpot ticket id"), { target: { value: "42a42" } });
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: "Found in pipeline" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() =>
      expect(api.linkMerchandiseTicket).toHaveBeenCalledWith({ Authorization: "Bearer fake" }, "r1", "4242", "Found in pipeline"),
    );
  });

  it("disables resolution actions during View-As", async () => {
    render(<MerchandiseRequestsSection headers={{ Authorization: "Bearer fake" }} active viewAsActive />);
    await waitFor(() => expect(screen.getByText(/MR-ABCD1234/)).toBeInTheDocument());
    const row = screen.getByRole("list", { name: "Merchandise requests" });
    for (const name of ["Check HubSpot again", "Link a ticket"]) {
      expect(within(row).getByRole("button", { name })).toBeDisabled();
    }
  });
});
