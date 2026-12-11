import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";

// ---- shared mocks ---------------------------------------------------------
let mockServices: Record<string, string[]> | undefined = {};
let mockViewing: unknown = null;
let mockPermissions: string[] = [];
let mockPath = "/services";
let mockRoles: string[] = [];

vi.mock("@/lib/whatsNew/useWhatsNew", () => ({
  useWhatsNew: () => ({ data: undefined, unreadCount: 0, readOnly: false, acknowledge: vi.fn() }),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => mockPath,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => ({ headers: { Authorization: "Bearer fake" }, viewAsKey: null, loading: false }),
}));

vi.mock("@/lib/MeContext", () => ({
  useMe: () => ({
    me: {
      user_id: "u1",
      email: "client@example.com",
      display_name: "Client Person",
      is_portal_admin: false,
      client_relationships: [],
      visible_client_count: 1,
      represented_client_count: 1,
      visible_employee_count: 1,
      client_scope_kind: "client",
      is_business_partner: false,
      viewing_as: mockViewing,
      roles: mockRoles,
      permissions: mockPermissions,
      client_services: mockServices,
    },
    loading: false,
  }),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    apiFetchBlob: vi.fn(),
    api: {
      ...actual.api,
      listClientDocuments: vi.fn(),
      listClientDocumentFilters: vi.fn(),
      listAdminClientDocuments: vi.fn(),
      listDocumentClients: vi.fn(),
      uploadClientDocument: vi.fn(),
      updateClientDocument: vi.fn(),
      replaceClientDocumentFile: vi.fn(),
      deleteClientDocument: vi.fn(),
    },
  };
});

import { api, ApiError } from "@/lib/api";
import { clearResource } from "@/lib/useResource";
import { isNavItemActive, NAV_ITEMS } from "@/components/shell/navItems";
import { Sidebar } from "@/components/shell/Sidebar";
import { MobileDrawer } from "@/components/shell/MobileDrawer";
import { ServicesHub } from "@/components/services/ServicesHub";
import { BrochuresView } from "@/components/services/BrochuresView";
import { ClientDocumentsSection } from "@/components/admin/ClientDocumentsSection";
import { downloadName } from "@/components/services/servicesShared";

const GROUPS = [
  {
    client_id: "c-a",
    client_name: "Acme Corp",
    documents: [
      { id: "d1", title: "Acme brochure", description: "2027 range", audience: "client_specific" as const, resource_type: "uploaded_file" as const, external_url: null, uploaded_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", size_bytes: 2048 },
    ],
  },
  {
    client_id: "c-b",
    client_name: "Beta Logistics",
    documents: [
      { id: "d2", title: "Beta guide", description: null, audience: "client_specific" as const, resource_type: "uploaded_file" as const, external_url: null, uploaded_at: "2026-11-02T00:00:00Z", updated_at: "2026-11-02T00:00:00Z", size_bytes: 4096 },
    ],
  },
];

const ALL_CLIENTS_GROUP = {
  client_id: null,
  client_name: "All Clients",
  documents: [
    { id: "d3", title: "Global policy", description: "Visible to all", audience: "all_clients" as const, resource_type: "external_link" as const, external_url: "https://example.com/policy", uploaded_at: "2026-11-03T00:00:00Z", updated_at: "2026-11-03T00:00:00Z", size_bytes: null },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  // useResource is a module-level cache keyed by identity; isolate each test.
  clearResource("client-documents:u1:");
  clearResource("client-document-filters:u1:");
  for (const k of [":", "c-b:", "c-b:client_specific", ":all_clients"]) clearResource(`client-documents:u1::${k}`);
  mockServices = {};
  mockRoles = [];
  mockViewing = null;
  mockPermissions = [];
});

// ---- navigation -----------------------------------------------------------
describe("Client Services navigation", () => {
  it("sits after Calendar and before Management", () => {
    const hrefs = NAV_ITEMS.map((i) => i.href);
    expect(hrefs.indexOf("/services")).toBe(hrefs.indexOf("/calendar") + 1);
    // 2.23.0: What's New closes the main group, between Client Services and Management.
    expect(hrefs.indexOf("/whats-new")).toBe(hrefs.indexOf("/services") + 1);
    expect(hrefs.indexOf("/admin")).toBe(hrefs.indexOf("/whats-new") + 1);
  });

  it("is shown for all authenticated users regardless of eligible services", () => {
    mockServices = { brochures: ["c-a"] };
    const { unmount } = render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.getByRole("link", { name: /Client Services/ })).toHaveAttribute("href", "/services");
    unmount();

    mockServices = {};
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.getByRole("link", { name: /Client Services/ })).toHaveAttribute("href", "/services");
  });

  it("is shown even when API omits client_services", () => {
    mockServices = undefined;
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.getByRole("link", { name: /Client Services/ })).toHaveAttribute("href", "/services");
  });
});

// ---- hub ------------------------------------------------------------------
describe("ServicesHub", () => {
  it("shows both service cards to all authenticated users", () => {
    mockServices = { brochures: ["c-a"] };
    render(<ServicesHub />);
    const list = screen.getByRole("list", { name: "Available client services" });
    expect(within(list).getAllByRole("link")).toHaveLength(2);
    expect(within(list).getByRole("link", { name: /Brochures & Documents/ })).toHaveAttribute("href", "/services/brochures");
    expect(within(list).getByRole("link", { name: /Merchandise/ })).toHaveAttribute("href", "/services/merchandise");
  });

  it("links each card to its service page for a user eligible for both", () => {
    mockServices = { brochures: ["c-a"], merchandise: ["c-a"] };
    render(<ServicesHub />);
    const list = screen.getByRole("list", { name: "Available client services" });
    expect(within(list).getByRole("link", { name: /Brochures & Documents/ })).toHaveAttribute("href", "/services/brochures");
    expect(within(list).getByRole("link", { name: /Merchandise Requests/ })).toHaveAttribute("href", "/services/merchandise");
  });

  it("shows both cards even when user has no eligible services", () => {
    mockServices = {};
    render(<ServicesHub />);
    const list = screen.getByRole("list", { name: "Available client services" });
    expect(within(list).getAllByRole("link")).toHaveLength(2);
  });
});

// ---- brochures ------------------------------------------------------------
describe("BrochuresView - Portal Super Administrator (v2.30.0)", () => {
  it("shows server-side client and audience filters and passes them to the API", async () => {
    mockRoles = ["portal_super_administrator"];
    vi.mocked(api.listClientDocumentFilters).mockResolvedValue({
      global_view: true,
      clients: [{ id: "c-a", name: "Acme Corp" }, { id: "c-b", name: "Beta Logistics" }],
    });
    vi.mocked(api.listClientDocuments).mockResolvedValue([ALL_CLIENTS_GROUP, ...GROUPS]);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByTestId("brochure-global-filters")).toBeInTheDocument());
    const client = screen.getByLabelText("Client");
    // no client is pre-selected
    expect(client).toHaveValue("");
    expect(within(client).getByRole("option", { name: "Beta Logistics" })).toBeInTheDocument();
    fireEvent.change(client, { target: { value: "c-b" } });
    await waitFor(() =>
      expect(api.listClientDocuments).toHaveBeenLastCalledWith(expect.anything(), { clientId: "c-b", audience: undefined }),
    );
    fireEvent.change(screen.getByLabelText("Audience"), { target: { value: "client_specific" } });
    await waitFor(() =>
      expect(api.listClientDocuments).toHaveBeenLastCalledWith(expect.anything(), {
        clientId: "c-b",
        audience: "client_specific",
      }),
    );
  });

  it("falls back to the ordinary view when the server does not confirm the global view", async () => {
    mockRoles = ["portal_super_administrator"];
    vi.mocked(api.listClientDocumentFilters).mockResolvedValue({ global_view: false, clients: [] });
    vi.mocked(api.listClientDocuments).mockResolvedValue([GROUPS[0]]);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    expect(screen.queryByTestId("brochure-global-filters")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Audience")).not.toBeInTheDocument();
  });

  it("ordinary users and administrators never request the global filters", async () => {
    mockRoles = ["portal_administrator"];
    vi.mocked(api.listClientDocuments).mockResolvedValue([GROUPS[0]]);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    expect(api.listClientDocumentFilters).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Audience")).not.toBeInTheDocument();
  });
});

describe("BrochuresView", () => {
  it("fetches documents for all authenticated users (all_clients docs visible to anyone)", async () => {
    // With audience support, all authenticated users may see all_clients docs
    // so we always fetch; a user with no eligible clients gets an empty list.
    mockServices = {};
    vi.mocked(api.listClientDocuments).mockResolvedValue([]);
    render(<BrochuresView />);
    await waitFor(() => expect(api.listClientDocuments).toHaveBeenCalled());
  });

  it("groups documents by client with a client filter for multi-client users", async () => {
    mockServices = { brochures: ["c-a", "c-b"] };
    vi.mocked(api.listClientDocuments).mockResolvedValue(GROUPS);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    expect(screen.getByRole("heading", { name: "Acme Corp" })).toBeInTheDocument();
    expect(screen.getByText("Beta guide")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Client"), { target: { value: "c-b" } });
    expect(screen.queryByText("Acme brochure")).not.toBeInTheDocument();
    expect(screen.getByText("Beta guide")).toBeInTheDocument();
    // View + Download actions per document
    expect(screen.getByRole("button", { name: "View Beta guide" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download Beta guide" })).toBeInTheDocument();
  });

  it("single-client users see no client filter", async () => {
    mockServices = { brochures: ["c-a"] };
    vi.mocked(api.listClientDocuments).mockResolvedValue([GROUPS[0]]);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    expect(screen.queryByLabelText("Client")).not.toBeInTheDocument();
  });

  it("shows an empty state when no documents exist", async () => {
    mockServices = { brochures: ["c-a"] };
    vi.mocked(api.listClientDocuments).mockResolvedValue([{ ...GROUPS[0], documents: [] }]);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText(/No documents have been shared yet/)).toBeInTheDocument());
  });

  it("downloads through the authenticated blob path, never a raw link", async () => {
    mockServices = { brochures: ["c-a"] };
    vi.mocked(api.listClientDocuments).mockResolvedValue([GROUPS[0]]);
    const { apiFetchBlob } = await import("@/lib/api");
    vi.mocked(apiFetchBlob).mockResolvedValue(new Blob(["%PDF-1.4"], { type: "application/pdf" }));
    const createUrl = vi.fn(() => "blob:fake");
    const revoke = vi.fn();
    Object.assign(URL, { createObjectURL: createUrl, revokeObjectURL: revoke });
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    expect(screen.queryByRole("link", { name: /Acme brochure/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Download Acme brochure" }));
    await waitFor(() =>
      expect(apiFetchBlob).toHaveBeenCalledWith(
        "/api/v1/client-documents/d1/content?disposition=attachment",
        { Authorization: "Bearer fake" },
      ),
    );
    expect(createUrl).toHaveBeenCalled();
  });

  it("explains a document that disappeared (404) instead of failing silently", async () => {
    mockServices = { brochures: ["c-a"] };
    vi.mocked(api.listClientDocuments).mockResolvedValue([GROUPS[0]]);
    const { apiFetchBlob, ApiError } = await import("@/lib/api");
    vi.mocked(apiFetchBlob).mockRejectedValue(new ApiError(404, "Document not found"));
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Download Acme brochure" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/no longer available/));
  });

  it("renders an all_clients group with 'All Clients' heading and 'All Users' badge", async () => {
    mockServices = { brochures: ["c-a"] };
    vi.mocked(api.listClientDocuments).mockResolvedValue([ALL_CLIENTS_GROUP, GROUPS[0]]);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Global policy")).toBeInTheDocument());
    expect(screen.getByRole("heading", { name: "All Clients" })).toBeInTheDocument();
    expect(screen.getByText("All Users")).toBeInTheDocument();
    expect(screen.getByText("Acme brochure")).toBeInTheDocument();
  });

  it("renders an external_link document with 'Open Link' instead of View/Download buttons", async () => {
    mockServices = {};
    vi.mocked(api.listClientDocuments).mockResolvedValue([ALL_CLIENTS_GROUP]);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Global policy")).toBeInTheDocument());
    const link = screen.getByRole("link", { name: /Open Link/i });
    expect(link).toHaveAttribute("href", "https://example.com/policy");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(link).toHaveAttribute("rel", expect.stringContaining("noreferrer"));
    expect(screen.queryByRole("button", { name: /View|Download/ })).not.toBeInTheDocument();
  });

  it("shows the client filter only for multi-client named groups (all_clients group excluded from count)", async () => {
    // Only one named-client group → no filter even with the all_clients group present
    mockServices = { brochures: ["c-a"] };
    vi.mocked(api.listClientDocuments).mockResolvedValue([ALL_CLIENTS_GROUP, GROUPS[0]]);
    render(<BrochuresView />);
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    expect(screen.queryByLabelText("Client")).not.toBeInTheDocument();
  });
});

describe("downloadName", () => {
  it("strips path and control characters and ends in .pdf", () => {
    expect(downloadName('a/b\\c:"x"')).toBe("a b c x.pdf");
    expect(downloadName("Guide.PDF")).toBe("Guide.PDF");
    expect(downloadName("   ")).toBe("document.pdf");
  });
});

// ---- management -----------------------------------------------------------
const ADMIN_DOC = {
  id: "d1", client_id: "c-a", client_name: "Acme Corp", title: "Acme brochure", description: "2027 range",
  audience: "client_specific" as const, resource_type: "uploaded_file" as const, external_url: null,
  original_filename: "acme.pdf", size_bytes: 2048, sha256: "x", uploaded_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z", uploaded_by_label: "Admin", updated_by_label: null, file_replaced_at: null,
};

const ADMIN_LINK_DOC = {
  id: "d9", client_id: null, client_name: null, title: "Global policy link", description: null,
  audience: "all_clients" as const, resource_type: "external_link" as const, external_url: "https://policy.example.com",
  original_filename: null, size_bytes: null, sha256: null, uploaded_at: "2026-11-03T00:00:00Z",
  updated_at: "2026-11-03T00:00:00Z", uploaded_by_label: "Admin", updated_by_label: null, file_replaced_at: null,
};

function pdfFile(name = "brochure.pdf", size = 10) {
  return new File([new Uint8Array(size)], name, { type: "application/pdf" });
}

/** Choose an option in a Combobox (opens on focus; options select on mousedown). */
async function pickCombo(name: string, option: string) {
  const input = await screen.findByRole("combobox", { name });
  fireEvent.focus(input);
  fireEvent.click(input);
  const listbox = await screen.findByRole("listbox", { name });
  fireEvent.mouseDown(within(listbox).getByRole("option", { name: option }));
}

describe("ClientDocumentsSection", () => {
  beforeEach(() => {
    vi.mocked(api.listDocumentClients).mockResolvedValue([
      { id: "c-a", name: "Acme Corp" },
      { id: "c-b", name: "Beta Logistics" },
    ]);
    vi.mocked(api.listAdminClientDocuments).mockResolvedValue({ items: [ADMIN_DOC], total: 1, page: 1, page_size: 25 });
  });

  const renderSection = (overrides: Partial<{ canManage: boolean; viewAsActive: boolean }> = {}) =>
    render(
      <ClientDocumentsSection headers={{ Authorization: "Bearer fake" }} active canManage viewAsActive={false} {...overrides} />,
    );

  it("lists documents and uploads a new one, then re-reads the list", async () => {
    vi.mocked(api.uploadClientDocument).mockResolvedValue({ ...ADMIN_DOC, id: "d9", title: "New guide" });
    renderSection();
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Upload for client" })).not.toBeDisabled());
    await pickCombo("Upload for client", "Beta Logistics");
    fireEvent.change(screen.getByLabelText("Document name"), { target: { value: "New guide" } });
    fireEvent.change(screen.getByLabelText(/PDF file/), { target: { files: [pdfFile()] } });
    fireEvent.click(screen.getByRole("button", { name: "Upload document" }));

    await waitFor(() =>
      expect(api.uploadClientDocument).toHaveBeenCalledWith(
        { Authorization: "Bearer fake" },
        expect.objectContaining({ clientId: "c-b", title: "New guide" }),
      ),
    );
    expect(await screen.findByText(/Added .New guide./)).toHaveAttribute("role", "status");
    expect(api.listAdminClientDocuments).toHaveBeenCalledTimes(2);
  });

  it("pre-checks the file type and size before uploading", async () => {
    renderSection();
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Upload for client" })).not.toBeDisabled());
    await pickCombo("Upload for client", "Acme Corp");
    fireEvent.change(screen.getByLabelText("Document name"), { target: { value: "X" } });
    fireEvent.change(screen.getByLabelText(/PDF file/), { target: { files: [new File(["x"], "evil.exe", { type: "application/x-msdownload" })] } });
    fireEvent.click(screen.getByRole("button", { name: "Upload document" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only PDF files are accepted.");
    fireEvent.change(screen.getByLabelText(/PDF file/), { target: { files: [pdfFile("big.pdf", 20 * 1024 * 1024 + 1)] } });
    fireEvent.click(screen.getByRole("button", { name: "Upload document" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("20 MB");
    expect(api.uploadClientDocument).not.toHaveBeenCalled();
  });

  it("surfaces the server's rejection message", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.uploadClientDocument).mockRejectedValue(new ApiError(400, "Only complete PDF files are accepted."));
    renderSection();
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Upload for client" })).not.toBeDisabled());
    await pickCombo("Upload for client", "Acme Corp");
    fireEvent.change(screen.getByLabelText("Document name"), { target: { value: "X" } });
    fireEvent.change(screen.getByLabelText(/PDF file/), { target: { files: [pdfFile()] } });
    fireEvent.click(screen.getByRole("button", { name: "Upload document" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only complete PDF files are accepted.");
  });

  it("edits, replaces and removes (with confirmation)", async () => {
    vi.mocked(api.updateClientDocument).mockResolvedValue({ ...ADMIN_DOC, title: "Renamed" });
    vi.mocked(api.replaceClientDocumentFile).mockResolvedValue(ADMIN_DOC);
    vi.mocked(api.deleteClientDocument).mockResolvedValue(undefined);
    renderSection();
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "Edit Acme brochure" }));
    fireEvent.change(screen.getByLabelText("Document name", { selector: "#edit-title-d1" }), { target: { value: "Renamed" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(api.updateClientDocument).toHaveBeenCalledWith(
        { Authorization: "Bearer fake" },
        "d1",
        expect.objectContaining({ title: "Renamed", description: "2027 range" }),
      ),
    );

    await waitFor(() => expect(screen.getByLabelText("Replace file for Acme brochure")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText("Replace file for Acme brochure"), { target: { files: [pdfFile("v2.pdf")] } });
    await waitFor(() => expect(api.replaceClientDocumentFile).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button", { name: "Remove Acme brochure" }));
    expect(api.deleteClientDocument).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(api.deleteClientDocument).toHaveBeenCalledWith({ Authorization: "Bearer fake" }, "d1"));
  });

  it("disables every write while View-As is active", async () => {
    renderSection({ viewAsActive: true });
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    expect(screen.getByText(/Changes are disabled while View-As is active/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload document" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Edit Acme brochure" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Remove Acme brochure" })).toBeDisabled();
  });

  it("adds an external link when resource type is 'external_link'", async () => {
    vi.mocked(api.uploadClientDocument).mockResolvedValue({ ...ADMIN_LINK_DOC, id: "d10" });
    renderSection();
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());

    // Switch audience to All Clients
    fireEvent.change(screen.getByLabelText("Audience"), { target: { value: "all_clients" } });
    // Switch resource type to External link
    fireEvent.change(screen.getByLabelText("Content type"), { target: { value: "external_link" } });

    // Client picker should NOT appear for all_clients
    expect(screen.queryByRole("combobox", { name: "Upload for client" })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Document name"), { target: { value: "Global policy link" } });
    const urlInput = screen.getByLabelText(/URL/i);
    fireEvent.change(urlInput, { target: { value: "https://policy.example.com" } });

    fireEvent.click(screen.getByRole("button", { name: "Add link" }));
    await waitFor(() =>
      expect(api.uploadClientDocument).toHaveBeenCalledWith(
        { Authorization: "Bearer fake" },
        expect.objectContaining({ audience: "all_clients", resourceType: "external_link", externalUrl: "https://policy.example.com" }),
      ),
    );
  });

  it("shows an 'Open ↗' link for external_link docs in the admin list", async () => {
    vi.mocked(api.listAdminClientDocuments).mockResolvedValue({ items: [ADMIN_LINK_DOC], total: 1, page: 1, page_size: 25 });
    renderSection();
    await waitFor(() => expect(screen.getByText("Global policy link")).toBeInTheDocument());
    const openLink = screen.getByRole("link", { name: /Open/i });
    expect(openLink).toHaveAttribute("href", "https://policy.example.com");
    expect(openLink).toHaveAttribute("target", "_blank");
    expect(openLink).toHaveAttribute("rel", expect.stringContaining("noopener"));
    // Replace file button should NOT appear for external_link
    expect(screen.queryByLabelText(/Replace file/)).not.toBeInTheDocument();
  });

  it("filters admin list by audience", async () => {
    vi.mocked(api.listAdminClientDocuments).mockResolvedValue({ items: [ADMIN_DOC], total: 1, page: 1, page_size: 25 });
    renderSection();
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());

    const audienceFilter = screen.getByRole("combobox", { name: "Filter by audience" });
    fireEvent.change(audienceFilter, { target: { value: "all_clients" } });
    await waitFor(() =>
      expect(api.listAdminClientDocuments).toHaveBeenLastCalledWith(
        { Authorization: "Bearer fake" },
        expect.objectContaining({ audience: "all_clients" }),
      ),
    );
  });

  it("ignores a stale list response that resolves after a newer one", async () => {
    let resolveFirst: (v: unknown) => void = () => {};
    vi.mocked(api.listAdminClientDocuments)
      .mockImplementationOnce(() => new Promise((r) => { resolveFirst = r as (v: unknown) => void; }))
      .mockResolvedValue({ items: [{ ...ADMIN_DOC, title: "Fresh" }], total: 1, page: 1, page_size: 25 });
    renderSection();
    await waitFor(() => expect(api.listAdminClientDocuments).toHaveBeenCalledTimes(1));
    await pickCombo("Filter by client", "Acme Corp");
    await waitFor(() => expect(screen.getByText("Fresh")).toBeInTheDocument());
    resolveFirst({ items: [{ ...ADMIN_DOC, title: "Stale" }], total: 1, page: 1, page_size: 25 });
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText("Stale")).not.toBeInTheDocument();
    expect(screen.getByText("Fresh")).toBeInTheDocument();
  });
});

// ---- v2.17.1: client picker states (a 500 used to render as an empty picker) ----
describe("ClientDocumentsSection client picker", () => {
  beforeEach(() => {
    vi.mocked(api.listAdminClientDocuments).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25 });
  });
  const renderSection = () =>
    render(<ClientDocumentsSection headers={{ Authorization: "Bearer fake" }} active canManage viewAsActive={false} />);

  it("loads the eligible clients into a searchable picker", async () => {
    vi.mocked(api.listDocumentClients).mockResolvedValue([
      { id: "c-a", name: "Acme Corp" },
      { id: "c-b", name: "Beta Logistics" },
    ]);
    renderSection();
    const input = await screen.findByRole("combobox", { name: "Upload for client" });
    await waitFor(() => expect(input).not.toBeDisabled());
    expect(input).toHaveAttribute("placeholder", "Search for a client…");
    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "beta" } });
    const listbox = await screen.findByRole("listbox", { name: "Upload for client" });
    expect(within(listbox).getAllByRole("option").map((o) => o.textContent)).toEqual(["Beta Logistics"]);
  });

  it("shows a loading state while the clients are fetched", async () => {
    vi.mocked(api.listDocumentClients).mockImplementation(() => new Promise(() => {}));
    renderSection();
    const input = await screen.findByRole("combobox", { name: "Upload for client" });
    expect(input).toBeDisabled();
    expect(input).toHaveAttribute("placeholder", "Loading clients…");
  });

  it("explains a legitimately empty client list", async () => {
    vi.mocked(api.listDocumentClients).mockResolvedValue([]);
    renderSection();
    expect(await screen.findByText("There are no active external clients.")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Upload for client" })).toHaveAttribute("placeholder", "No eligible clients");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("reports access denial instead of an empty picker", async () => {
    vi.mocked(api.listDocumentClients).mockRejectedValue(new ApiError(403, "Forbidden"));
    renderSection();
    expect(await screen.findByRole("alert")).toHaveTextContent("You do not have permission to choose clients for documents.");
    expect(screen.getByRole("combobox", { name: "Upload for client" })).toBeDisabled();
  });

  it("reports a server failure with a working retry", async () => {
    vi.mocked(api.listDocumentClients)
      .mockRejectedValueOnce(new ApiError(500, "Internal Server Error"))
      .mockResolvedValue([{ id: "c-a", name: "Acme Corp" }]);
    renderSection();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Internal Server Error");
    expect(screen.getByRole("combobox", { name: "Upload for client" })).toHaveAttribute("placeholder", "Unable to load clients");
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(api.listDocumentClients).toHaveBeenCalledTimes(2);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Upload for client" })).not.toBeDisabled());
  });
});

// ---- v2.19.1: Client Services is a single primary link -------------------
describe("Client Services single navigation link", () => {
  beforeEach(() => {
    mockPath = "/services";
    mockServices = { brochures: ["c-a"], merchandise: ["c-a"] };
  });
  const primary = () => screen.getByRole("navigation", { name: "Primary" });
  const link = () => within(primary()).getByRole("link", { name: /Client Services/ });
  const shells = [
    ["expanded sidebar", () => render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />)],
    ["collapsed sidebar", () => render(<Sidebar collapsed onToggleCollapse={() => {}} />)],
    ["mobile drawer", () => render(<MobileDrawer open onClose={() => {}} returnFocusRef={{ current: null }} />)],
  ] as const;

  it("follows Dashboard, Assigned Team, Leave, Calendar and has no sub-entries", () => {
    expect(NAV_ITEMS.slice(0, 5).map((i) => i.label)).toEqual([
      "Dashboard",
      "Assigned Team",
      "Leave",
      "Calendar",
      "Client Services",
    ]);
    expect(Object.keys(NAV_ITEMS[4]).sort()).toEqual(["href", "icon", "label"]);
  });

  it.each(shells)("%s: one plain link to /services, no toggle and no submenu", (_name, renderShell) => {
    renderShell();
    expect(within(primary()).getAllByRole("link", { name: /Client Services/ })).toHaveLength(1);
    expect(link()).toHaveAttribute("href", "/services");
    expect(link()).not.toHaveAttribute("aria-expanded");
    expect(link()).not.toHaveAttribute("aria-controls");
    expect(screen.queryByRole("button", { name: /Client Services/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Client Services pages" })).not.toBeInTheDocument();
    for (const name of [/^Overview$/, /Brochures & Documents/, /Merchandise Requests/]) {
      expect(within(primary()).queryByRole("link", { name })).not.toBeInTheDocument();
    }
    expect(primary().textContent).not.toContain("▶");
    const labels = within(primary()).getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(labels.indexOf("/services")).toBe(labels.indexOf("/calendar") + 1);
  });

  it.each(shells.flatMap(([name, renderShell]) =>
    ["/services", "/services/brochures", "/services/merchandise"].map((path) => [name, path, renderShell] as const),
  ))("%s: highlighted on %s", (_name, path, renderShell) => {
    mockPath = path;
    renderShell();
    expect(link()).toHaveAttribute("aria-current", "page");
    expect(within(primary()).getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page")).toHaveLength(1);
  });

  it.each(shells)("%s: not highlighted outside Client Services", (_name, renderShell) => {
    mockPath = "/calendar";
    renderShell();
    expect(link()).not.toHaveAttribute("aria-current");
  });

  it("matches /services and its child routes only, never look-alike paths", () => {
    for (const p of ["/services", "/services/", "/services/brochures", "/services/merchandise"]) {
      expect(isNavItemActive(p, "/services")).toBe(true);
    }
    for (const p of ["/servicesx", "/services-old", "/admin/services", "/", "/calendar", null]) {
      expect(isNavItemActive(p, "/services")).toBe(false);
    }
  });

  it("clicking the link navigates to /services", () => {
    mockPath = "/calendar";
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    const a = link();
    // Record the navigation target and stop jsdom's (unimplemented) document navigation.
    const targets: string[] = [];
    const capture = (e: MouseEvent) => {
      const anchor = (e.target as HTMLElement).closest("a");
      if (anchor) targets.push(new URL(anchor.href).pathname);
      e.preventDefault();
    };
    window.addEventListener("click", capture, true);
    fireEvent.click(a);
    window.removeEventListener("click", capture, true);
    expect(targets).toEqual(["/services"]);
  });

  it.each([
    ["brochures only", { brochures: ["c-a"] }],
    ["merchandise only", { merchandise: ["c-a"] }],
  ])("is shown for a user eligible for %s", (_n, services) => {
    mockServices = services;
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(link()).toHaveAttribute("href", "/services");
  });

  it.each(shells)("%s: visible for an admin with no eligible services", (_name, renderShell) => {
    mockServices = {};
    mockPermissions = ["client_documents.manage", "merchandise_requests.view"];
    renderShell();
    expect(within(primary()).getByRole("link", { name: /Client Services/ })).toHaveAttribute("href", "/services");
    expect(within(primary()).getByRole("link", { name: /Management/ })).toBeInTheDocument();
  });
});
