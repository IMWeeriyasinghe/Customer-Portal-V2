import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";

// ---- shared mocks ---------------------------------------------------------
let mockServices: Record<string, string[]> | undefined = {};
let mockViewing: unknown = null;
let mockPermissions: string[] = [];

vi.mock("next/navigation", () => ({
  usePathname: () => "/services",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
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
      roles: [],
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
      listAdminClientDocuments: vi.fn(),
      listDocumentClients: vi.fn(),
      uploadClientDocument: vi.fn(),
      updateClientDocument: vi.fn(),
      replaceClientDocumentFile: vi.fn(),
      deleteClientDocument: vi.fn(),
    },
  };
});

import { api } from "@/lib/api";
import { clearResource } from "@/lib/useResource";
import { NAV_ITEMS } from "@/components/shell/navItems";
import { Sidebar } from "@/components/shell/Sidebar";
import { ServicesHub } from "@/components/services/ServicesHub";
import { BrochuresView } from "@/components/services/BrochuresView";
import { ClientDocumentsSection } from "@/components/admin/ClientDocumentsSection";
import { downloadName } from "@/components/services/servicesShared";

const GROUPS = [
  {
    client_id: "c-a",
    client_name: "Acme Corp",
    documents: [
      { id: "d1", title: "Acme brochure", description: "2027 range", uploaded_at: "2026-11-01T00:00:00Z", updated_at: "2026-11-01T00:00:00Z", size_bytes: 2048 },
    ],
  },
  {
    client_id: "c-b",
    client_name: "Beta Logistics",
    documents: [
      { id: "d2", title: "Beta guide", description: null, uploaded_at: "2026-11-02T00:00:00Z", updated_at: "2026-11-02T00:00:00Z", size_bytes: 4096 },
    ],
  },
];

beforeEach(() => {
  vi.clearAllMocks();
  // useResource is a module-level cache keyed by identity; isolate each test.
  clearResource("client-documents:u1:");
  mockServices = {};
  mockViewing = null;
  mockPermissions = [];
});

// ---- navigation -----------------------------------------------------------
describe("Client Services navigation", () => {
  it("sits after Calendar and before Management", () => {
    const hrefs = NAV_ITEMS.map((i) => i.href);
    expect(hrefs.indexOf("/services")).toBe(hrefs.indexOf("/calendar") + 1);
    expect(hrefs.indexOf("/admin")).toBe(hrefs.indexOf("/services") + 1);
  });

  it("is shown only when /me reports an eligible service", () => {
    mockServices = { brochures: ["c-a"] };
    const { unmount } = render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.getByRole("link", { name: /Client Services/ })).toHaveAttribute("href", "/services");
    unmount();

    mockServices = {};
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.queryByRole("link", { name: /Client Services/ })).not.toBeInTheDocument();
  });

  it("stays hidden for an older API that omits client_services", () => {
    mockServices = undefined;
    render(<Sidebar collapsed={false} onToggleCollapse={() => {}} />);
    expect(screen.queryByRole("link", { name: /Client Services/ })).not.toBeInTheDocument();
  });
});

// ---- hub ------------------------------------------------------------------
describe("ServicesHub", () => {
  it("lists only eligible services and never a merchandise card", () => {
    mockServices = { brochures: ["c-a"] };
    render(<ServicesHub />);
    const list = screen.getByRole("list", { name: "Available client services" });
    expect(within(list).getAllByRole("link")).toHaveLength(1);
    expect(within(list).getByRole("link", { name: /Brochures & Documents/ })).toHaveAttribute("href", "/services/brochures");
    expect(screen.queryByText(/Merchandise/)).not.toBeInTheDocument();
  });

  it("shows an empty state when nothing is available", () => {
    render(<ServicesHub />);
    expect(screen.getByText(/No client services are available/)).toBeInTheDocument();
  });
});

// ---- brochures ------------------------------------------------------------
describe("BrochuresView", () => {
  it("does not call the API for an ineligible user", () => {
    render(<BrochuresView />);
    expect(screen.getByText(/not available for your account/)).toBeInTheDocument();
    expect(api.listClientDocuments).not.toHaveBeenCalled();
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
  original_filename: "acme.pdf", size_bytes: 2048, sha256: "x", uploaded_at: "2026-11-01T00:00:00Z",
  updated_at: "2026-11-01T00:00:00Z", uploaded_by_label: "Admin", updated_by_label: null, file_replaced_at: null,
};

function pdfFile(name = "brochure.pdf", size = 10) {
  return new File([new Uint8Array(size)], name, { type: "application/pdf" });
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
    const uploadForm = screen.getByRole("form", { name: "Upload a client document" });
    await waitFor(() => expect(within(uploadForm).getByRole("option", { name: "Beta Logistics" })).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("Client"), { target: { value: "c-b" } });
    fireEvent.change(screen.getByLabelText("Document name"), { target: { value: "New guide" } });
    fireEvent.change(screen.getByLabelText(/PDF file/), { target: { files: [pdfFile()] } });
    fireEvent.click(screen.getByRole("button", { name: "Upload document" }));

    await waitFor(() =>
      expect(api.uploadClientDocument).toHaveBeenCalledWith(
        { Authorization: "Bearer fake" },
        expect.objectContaining({ clientId: "c-b", title: "New guide" }),
      ),
    );
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(/Uploaded “New guide”/));
    expect(api.listAdminClientDocuments).toHaveBeenCalledTimes(2);
  });

  it("pre-checks the file type and size before uploading", async () => {
    renderSection();
    await waitFor(() => expect(screen.getByText("Acme brochure")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText("Client"), { target: { value: "c-a" } });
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
    fireEvent.change(screen.getByLabelText("Client"), { target: { value: "c-a" } });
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
      expect(api.updateClientDocument).toHaveBeenCalledWith({ Authorization: "Bearer fake" }, "d1", { title: "Renamed", description: "2027 range" }),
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

  it("ignores a stale list response that resolves after a newer one", async () => {
    let resolveFirst: (v: unknown) => void = () => {};
    vi.mocked(api.listAdminClientDocuments)
      .mockImplementationOnce(() => new Promise((r) => { resolveFirst = r as (v: unknown) => void; }))
      .mockResolvedValue({ items: [{ ...ADMIN_DOC, title: "Fresh" }], total: 1, page: 1, page_size: 25 });
    renderSection();
    await waitFor(() => expect(api.listAdminClientDocuments).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText("Filter by client"), { target: { value: "c-a" } });
    await waitFor(() => expect(screen.getByText("Fresh")).toBeInTheDocument());
    resolveFirst({ items: [{ ...ADMIN_DOC, title: "Stale" }], total: 1, page: 1, page_size: 25 });
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText("Stale")).not.toBeInTheDocument();
    expect(screen.getByText("Fresh")).toBeInTheDocument();
  });
});
