import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";

let mockServices: Record<string, string[]> = {};
let mockViewing: unknown = null;
let mockReadOnly = false;

vi.mock("next/navigation", () => ({
  usePathname: () => "/services/merchandise",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));
// Stable identity, like the memoized headers lib/useAuth.ts provides in the app.
const AUTH = { headers: { Authorization: "Bearer fake" }, viewAsKey: null, loading: false };
vi.mock("@/lib/AuthContext", () => ({
  useAuthContext: () => AUTH,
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
      previewMerchandiseForm: vi.fn(),
      submitMerchandiseRequest: vi.fn(),
      uploadMerchandiseArtwork: vi.fn(),
      deleteMerchandiseArtwork: vi.fn(),
      downloadMerchandiseArtwork: vi.fn(),
      listAdminMerchandiseRequests: vi.fn(),
      listCatalogueProducts: vi.fn(),
      getCatalogueProduct: vi.fn(),
      previewCatalogueProduct: vi.fn(),
      createCatalogueProduct: vi.fn(),
      updateCatalogueProduct: vi.fn(),
      saveCatalogueVariants: vi.fn(),
      changeCatalogueProductStatus: vi.fn(),
      uploadCatalogueImage: vi.fn(),
      replaceCatalogueImage: vi.fn(),
      reorderCatalogueImages: vi.fn(),
      removeCatalogueImage: vi.fn(),
    },
  };
});

import {
  api,
  ApiError,
  type AdminMerchandiseRequest,
  type AdminProduct,
  type CatalogueProduct,
  type MerchandiseCatalogue,
} from "@/lib/api";
import { MerchandiseRequestView } from "@/components/services/MerchandiseRequestView";
import { MerchandiseCatalogueSection } from "@/components/admin/MerchandiseCatalogueSection";
import { MerchandiseRequestsSection } from "@/components/admin/MerchandiseRequestsSection";
import { ServicesHub } from "@/components/services/ServicesHub";

const ITEMS = [
  { key: "branded_merchandise", label: "Branded Merchandise", description: "Branded products.", detail_fields: [] },
  { key: "gift_voucher", label: "Gift Voucher", description: "A voucher.", detail_fields: ["value", "message", "delivery_date"] },
  { key: "gift_hamper", label: "Gift Hamper", description: "A hamper.", detail_fields: ["value", "message", "delivery_date"] },
  { key: "wellness_pack", label: "Wellness Pack", description: "A pack.", detail_fields: [] },
  { key: "other", label: "Other / Custom Request", description: "Anything else.", detail_fields: [] },
] as MerchandiseCatalogue["items"];

const POLO: CatalogueProduct = {
  id: "p-polo",
  name: "Dijital Polo",
  product_type: "T-Shirt",
  description: "Breathable cotton polo.",
  status: "PUBLISHED",
  is_available: true,
  sizes: ["S", "M", "L", "XL"],
  colours: [{ name: "Navy", hex: "#1F2A44" }, { name: "Black", hex: null }],
  measurement_fields: ["Chest width", "Garment length"],
  measurements: { S: { "Chest width": 48, "Garment length": 68 }, M: { "Chest width": 51, "Garment length": 70 } },
  size_note: "Measured flat.",
  images: [
    { id: "i1", kind: "photo", url: "/api/v1/merchandise/catalogue/images/i1?v=a", alt_text: null, width: 8, height: 8, size_bytes: 10, display_order: 0 },
  ],
  size_guide: { id: "g1", kind: "size_guide", url: "/api/v1/merchandise/catalogue/images/g1?v=b", alt_text: null, width: 8, height: 8, size_bytes: 10, display_order: 0 },
  variants: [
    { id: "v-s-navy", size: "S", colour: "Navy", is_available: true },
    { id: "v-m-navy", size: "M", colour: "Navy", is_available: true },
    { id: "v-m-black", size: "M", colour: "Black", is_available: true },
    { id: "v-xl-black", size: "XL", colour: "Black", is_available: false },
  ],
};
const UMBRELLA: CatalogueProduct = {
  ...POLO,
  id: "p-umb",
  name: "Golf umbrella",
  product_type: "Umbrella",
  is_available: false,
  sizes: [],
  colours: [],
  measurement_fields: ["Open diameter"],
  measurements: { "": { "Open diameter": 130 } },
  size_note: null,
  images: [],
  size_guide: null,
  variants: [{ id: "v-umb", size: "", colour: "", is_available: true }],
};

function catalogue(products: CatalogueProduct[] = [POLO, UMBRELLA], extra: Partial<MerchandiseCatalogue> = {}): MerchandiseCatalogue {
  return {
    items: ITEMS,
    eligible_clients: [{ id: "c-a", name: "Acme Corp" }],
    ticket_mode: "null",
    products,
    artwork_max_bytes: 10 * 1024 * 1024,
    artwork_types: ["image/png", "image/jpeg", "application/pdf"],
    ...extra,
  };
}

function adminProduct(over: Partial<AdminProduct> = {}): AdminProduct {
  return {
    ...POLO,
    status: "DRAFT",
    sku: null,
    display_order: 0,
    created_at: "2026-11-19T00:00:00Z",
    updated_at: "2026-11-19T00:00:00Z",
    published_at: null,
    archived_at: null,
    request_count: 0,
    publish_blockers: [],
    variants: POLO.variants.map((v) => ({ ...v, sku: null, in_use: false })),
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockServices = { merchandise: ["c-a"] };
  mockViewing = null;
  mockReadOnly = false;
  // Protected images: no network in tests -> the neutral placeholder is shown.
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("no network")));
  vi.mocked(api.getMerchandiseCatalogue).mockResolvedValue(catalogue());
});

async function openBranded() {
  render(<MerchandiseRequestView />);
  await waitFor(() => expect(screen.getByRole("radio", { name: /Branded Merchandise/ })).toBeInTheDocument());
  fireEvent.click(screen.getByRole("radio", { name: /Branded Merchandise/ }));
}

// --------------------------------------------------------------------------- //
// Customer                                                                    //
// --------------------------------------------------------------------------- //
describe("Branded Merchandise - customer", () => {
  it("lists published products with availability and a neutral image placeholder", async () => {
    await openBranded();
    const list = screen.getByRole("list", { name: "Branded products" });
    const cards = within(list).getAllByRole("button");
    expect(cards.map((c) => c.textContent)).toEqual([
      expect.stringContaining("Dijital Polo"),
      expect.stringContaining("Golf umbrella"),
    ]);
    expect(cards[0]).toHaveTextContent("Available");
    expect(cards[1]).toHaveTextContent("Currently unavailable");
    expect(within(cards[1]).getByRole("img", { name: /no photograph yet/ })).toBeInTheDocument();
    expect(document.querySelector("img[src='']")).toBeNull(); // never a broken image
  });

  it("shows an empty state with an explicit custom-request option when nothing is published", async () => {
    vi.mocked(api.getMerchandiseCatalogue).mockResolvedValue(catalogue([]));
    await openBranded();
    expect(screen.getByText("No branded products are available at the moment.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use Other / Custom Request" }));
    expect(screen.getByRole("radio", { name: /Other \/ Custom Request/ })).toBeChecked();
    expect(screen.getByLabelText("Custom item name")).toBeInTheDocument();
  });

  it("offers only configured sizes/colours, disables unavailable ones and shows cm measurements", async () => {
    await openBranded();
    fireEvent.click(screen.getByRole("button", { name: /Dijital Polo/ }));
    const sizes = within(screen.getByRole("group", { name: "Size" }));
    expect(sizes.getAllByRole("radio").map((r) => r.getAttribute("value"))).toEqual(["S", "M", "L", "XL"]);
    expect(sizes.getByRole("radio", { name: /^L/ })).toBeDisabled(); // no variant offered
    expect(sizes.getByRole("radio", { name: /XL/ })).toBeDisabled(); // only an unavailable variant
    const colours = within(screen.getByRole("group", { name: "Colour" }));
    expect(colours.getByRole("radio", { name: /Navy/ })).toBeEnabled();
    const table = screen.getByRole("table", { name: "Measurements (cm)" });
    expect(within(table).getAllByRole("rowheader").map((r) => r.textContent)).toEqual(["S", "M"]); // nothing invented
    expect(table).toHaveTextContent("51 cm");
    fireEvent.click(screen.getByRole("button", { name: "View size guide" }));
    expect(screen.getByRole("img", { name: /size guide/ })).toBeInTheDocument();
    expect(screen.getByText("Measured flat.")).toBeInTheDocument();
  });

  it("submits the chosen product, variant, quantity and requirements after a review summary", async () => {
    vi.mocked(api.submitMerchandiseRequest).mockResolvedValue({
      id: "r1", reference: "MR-ABCD1234", status: "RECORDED_ONLY", client_id: "c-a", item_key: "branded_merchandise",
      item_label: "Branded Merchandise", quantity: 4, submitted_at: null, created_at: "2026-11-19T00:00:00Z",
      hubspot_ticket_id: null, message: "Request recorded in DEV — HubSpot submission is disabled.",
      product_snapshot: { product_name: "Dijital Polo", product_type: "T-Shirt", variant_label: "M / Navy", size: "M", colour: "Navy", measurements_cm: {} },
    });
    await openBranded();
    fireEvent.click(screen.getByRole("button", { name: /Dijital Polo/ }));
    fireEvent.click(screen.getByRole("radio", { name: /^M/ }));
    fireEvent.click(screen.getByRole("radio", { name: /Navy/ }));
    expect(screen.getByText("Selected: M / Navy")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText(/Special requirements/), { target: { value: "Embroider logo" } });
    const summary = screen.getByRole("region", { name: "Request summary" });
    expect(summary).toHaveTextContent("Dijital Polo");
    expect(summary).toHaveTextContent("M / Navy");
    expect(summary).toHaveTextContent("4");
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    await waitFor(() => expect(screen.getByText("Request recorded")).toBeInTheDocument());
    expect(screen.getByText(/HubSpot submission is disabled/)).toBeInTheDocument();
    expect(vi.mocked(api.submitMerchandiseRequest).mock.calls[0][1]).toMatchObject({
      item_key: "branded_merchandise",
      product_id: "p-polo",
      variant_id: "v-m-navy",
      quantity: 4,
      comment: "Embroider logo",
      client_id: "c-a",
    });
  });

  it("requires a product and an available option before submitting", async () => {
    await openBranded();
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a product.");
    fireEvent.click(screen.getByRole("button", { name: /Dijital Polo/ }));
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose an available option");
    expect(api.submitMerchandiseRequest).not.toHaveBeenCalled();
  });

  it("an unavailable product cannot be requested, with an explicit custom-request alternative", async () => {
    await openBranded();
    fireEvent.click(screen.getByRole("button", { name: /Golf umbrella/ }));
    expect(screen.getByText(/currently unavailable and cannot be requested/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("currently unavailable");
    expect(api.submitMerchandiseRequest).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByRole("button", { name: "Use Other / Custom Request" })[0]);
    expect(screen.getByRole("radio", { name: /Other \/ Custom Request/ })).toBeChecked();
  });

  it("an availability change at submission shows the server message and refreshes the catalogue", async () => {
    vi.mocked(api.submitMerchandiseRequest).mockRejectedValue(
      new ApiError(409, "Dijital Polo (M / Navy) is currently unavailable. Choose another option."),
    );
    await openBranded();
    fireEvent.click(screen.getByRole("button", { name: /Dijital Polo/ }));
    fireEvent.click(screen.getByRole("radio", { name: /^M/ }));
    fireEvent.click(screen.getByRole("radio", { name: /Navy/ }));
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("currently unavailable. Choose another option.");
    await waitFor(() => expect(api.getMerchandiseCatalogue).toHaveBeenCalledTimes(2));
  });

  it("uploads optional artwork and sends its id with the request", async () => {
    vi.mocked(api.uploadMerchandiseArtwork).mockResolvedValue({ id: "art-1", original_filename: "logo.png", content_type: "image/png", size_bytes: 2048 });
    vi.mocked(api.submitMerchandiseRequest).mockResolvedValue({
      id: "r1", reference: "MR-1", status: "RECORDED_ONLY", client_id: "c-a", item_key: "branded_merchandise", item_label: "Branded Merchandise",
      submitted_at: null, created_at: "2026-11-19T00:00:00Z", hubspot_ticket_id: null, message: "ok",
      artwork: { id: "art-1", original_filename: "logo.png", content_type: "image/png", size_bytes: 2048 },
    });
    await openBranded();
    fireEvent.click(screen.getByRole("button", { name: /Dijital Polo/ }));
    fireEvent.click(screen.getByRole("radio", { name: /^S/ }));
    fireEvent.click(screen.getByRole("radio", { name: /Navy/ }));
    const file = new File([new Uint8Array([137, 80, 78, 71])], "logo.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("Branding artwork (optional)"), { target: { files: [file] } });
    await waitFor(() => expect(screen.getByText(/logo.png \(2 KB\)/)).toBeInTheDocument());
    expect(api.uploadMerchandiseArtwork).toHaveBeenCalledWith(expect.anything(), "c-a", file);
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    await waitFor(() => expect(api.submitMerchandiseRequest).toHaveBeenCalled());
    expect(vi.mocked(api.submitMerchandiseRequest).mock.calls[0][1]).toMatchObject({ artwork_id: "art-1", variant_id: "v-s-navy" });
  });

  it("View-As: products and options are interactive locally, but nothing can be submitted or uploaded", async () => {
    mockViewing = { session_id: "s", target_display_name: "Sanjeeva" };
    mockReadOnly = true;
    vi.mocked(api.getMerchandiseCatalogue).mockResolvedValue(catalogue([POLO], { read_only: true }));
    await openBranded();
    fireEvent.click(screen.getByRole("button", { name: /Dijital Polo/ }));
    fireEvent.click(screen.getByRole("radio", { name: /^M/ }));
    fireEvent.click(screen.getByRole("radio", { name: /Black/ }));
    expect(screen.getByText("Selected: M / Black")).toBeInTheDocument();
    expect(screen.getByLabelText("Branding artwork (optional)")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Submit request" })).toBeDisabled();
    fireEvent.submit(screen.getByRole("form", { name: "Merchandise request" }));
    expect(api.submitMerchandiseRequest).not.toHaveBeenCalled();
    expect(api.uploadMerchandiseArtwork).not.toHaveBeenCalled();
  });

  it("the other categories still work when no product is published", async () => {
    vi.mocked(api.getMerchandiseCatalogue).mockResolvedValue(catalogue([]));
    vi.mocked(api.submitMerchandiseRequest).mockResolvedValue({
      id: "r1", reference: "MR-1", status: "RECORDED_ONLY", client_id: "c-a", item_key: "wellness_pack", item_label: "Wellness Pack",
      submitted_at: null, created_at: "2026-11-19T00:00:00Z", hubspot_ticket_id: null, message: "ok",
    });
    render(<MerchandiseRequestView />);
    await waitFor(() => expect(screen.getByRole("radio", { name: /Wellness Pack/ })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("radio", { name: /Wellness Pack/ }));
    fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
    await waitFor(() => expect(api.submitMerchandiseRequest).toHaveBeenCalled());
    const body = vi.mocked(api.submitMerchandiseRequest).mock.calls[0][1];
    expect(body.item_key).toBe("wellness_pack");
    expect(body.product_id).toBeUndefined();
    expect(body.variant_id).toBeUndefined();
  });
});

describe("Client Services hub", () => {
  it("uses a colourful Brochures icon and no T-shirt wording", () => {
    mockServices = { brochures: ["c-a"], merchandise: ["c-a"] };
    render(<ServicesHub />);
    expect(screen.getByRole("link", { name: /Brochures & Documents/ })).toHaveTextContent("📚");
    expect(screen.getByRole("link", { name: /Merchandise Requests/ })).toHaveTextContent(/branded merchandise/);
  });
});

// --------------------------------------------------------------------------- //
// Management                                                                  //
// --------------------------------------------------------------------------- //
const HEADERS = { Authorization: "Bearer fake" };

describe("Management → Merchandise Catalogue", () => {
  beforeEach(() => {
    vi.mocked(api.listCatalogueProducts).mockResolvedValue({
      items: [
        { id: "p-polo", name: "Dijital Polo", product_type: "T-Shirt", status: "PUBLISHED", is_available: true, primary_image: null, variant_count: 4, available_variant_count: 3, display_order: 0, updated_at: "2026-11-19T01:00:00Z" },
        { id: "p-cap", name: "Cap", product_type: "Cap", status: "DRAFT", is_available: true, primary_image: null, variant_count: 0, available_variant_count: 0, display_order: 1, updated_at: "2026-11-19T02:00:00Z" },
      ],
      total: 2,
      page: 1,
      page_size: 20,
    });
  });

  it("lists products with status, availability and lifecycle actions", async () => {
    render(<MerchandiseCatalogueSection headers={HEADERS} active canManage viewAsActive={false} />);
    const list = await screen.findByRole("list", { name: "Catalogue products" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("Dijital Polo");
    expect(rows[0]).toHaveTextContent("Published");
    expect(rows[0]).toHaveTextContent("3 of 4 options available");
    expect(within(rows[0]).getByRole("button", { name: "Unpublish" })).toBeInTheDocument();
    expect(within(rows[1]).getByRole("button", { name: "Publish" })).toBeInTheDocument();
    expect(within(rows[1]).getByRole("img", { name: /no photograph yet/ })).toBeInTheDocument();
  });

  it("searches and filters through the API", async () => {
    render(<MerchandiseCatalogueSection headers={HEADERS} active canManage viewAsActive={false} />);
    await screen.findByRole("list", { name: "Catalogue products" });
    fireEvent.change(screen.getByLabelText("Search products"), { target: { value: "umbrella" } });
    fireEvent.submit(screen.getByRole("search"));
    await waitFor(() => expect(api.listCatalogueProducts).toHaveBeenLastCalledWith(HEADERS, expect.objectContaining({ q: "umbrella", page: 1 })));
    fireEvent.change(screen.getByLabelText("Filter by status"), { target: { value: "ARCHIVED" } });
    await waitFor(() =>
      expect(api.listCatalogueProducts).toHaveBeenLastCalledWith(HEADERS, expect.objectContaining({ status: "ARCHIVED", includeArchived: true })),
    );
  });

  it("publishes from the list and reports the result", async () => {
    vi.mocked(api.changeCatalogueProductStatus).mockResolvedValue(adminProduct({ id: "p-cap", name: "Cap", status: "PUBLISHED" }));
    render(<MerchandiseCatalogueSection headers={HEADERS} active canManage viewAsActive={false} />);
    const list = await screen.findByRole("list", { name: "Catalogue products" });
    fireEvent.click(within(within(list).getAllByRole("listitem")[1]).getByRole("button", { name: "Publish" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Cap is now published.");
    expect(api.changeCatalogueProductStatus).toHaveBeenCalledWith(HEADERS, "p-cap", "publish");
  });

  it("creates a draft and opens the editor", async () => {
    vi.mocked(api.createCatalogueProduct).mockResolvedValue(adminProduct({ id: "p-new", name: "Branded pen", product_type: "Pen" }));
    vi.mocked(api.getCatalogueProduct).mockResolvedValue(adminProduct({ id: "p-new", name: "Branded pen", product_type: "Pen" }));
    render(<MerchandiseCatalogueSection headers={HEADERS} active canManage viewAsActive={false} />);
    fireEvent.click(await screen.findByRole("button", { name: "New product" }));
    fireEvent.change(screen.getByLabelText("Product name"), { target: { value: "Branded pen" } });
    fireEvent.change(screen.getByLabelText("Product type"), { target: { value: "Pen" } });
    fireEvent.click(screen.getByRole("button", { name: "Create draft" }));
    await waitFor(() => expect(api.createCatalogueProduct).toHaveBeenCalledWith(HEADERS, { name: "Branded pen", product_type: "Pen" }));
    expect(await screen.findByRole("button", { name: "← Back to catalogue" })).toBeInTheDocument();
    expect(api.getCatalogueProduct).toHaveBeenCalledWith(HEADERS, "p-new");
  });

  it("is read-only without the manage permission or during View-As", async () => {
    const { unmount } = render(<MerchandiseCatalogueSection headers={HEADERS} active canManage={false} viewAsActive={false} />);
    const list = await screen.findByRole("list", { name: "Catalogue products" });
    expect(screen.queryByRole("button", { name: "New product" })).not.toBeInTheDocument();
    expect(within(list).queryByRole("button", { name: /Publish|Archive/ })).not.toBeInTheDocument();
    expect(within(list).getAllByRole("button", { name: "View" })).toHaveLength(2);
    unmount();
    render(<MerchandiseCatalogueSection headers={HEADERS} active canManage viewAsActive />);
    expect(await screen.findByRole("note")).toHaveTextContent("disabled while View-As is active");
    expect(screen.queryByRole("button", { name: "New product" })).not.toBeInTheDocument();
  });

  async function openEditor(product: AdminProduct) {
    vi.mocked(api.getCatalogueProduct).mockResolvedValue(product);
    render(<MerchandiseCatalogueSection headers={HEADERS} active canManage viewAsActive={false} />);
    const list = await screen.findByRole("list", { name: "Catalogue products" });
    fireEvent.click(within(within(list).getAllByRole("listitem")[0]).getByRole("button", { name: "Edit" }));
    await screen.findByRole("button", { name: "← Back to catalogue" });
  }

  it("edits details and measurements in centimetres", async () => {
    const product = adminProduct();
    vi.mocked(api.updateCatalogueProduct).mockResolvedValue({ ...product, name: "Polo Shirt" });
    await openEditor(product);
    const save = screen.getByRole("button", { name: "Save details and options" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Product name"), { target: { value: "Polo Shirt" } });
    fireEvent.change(screen.getByLabelText("Garment length for size L in centimetres"), { target: { value: "72" } });
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
    fireEvent.click(save);
    await waitFor(() => expect(api.updateCatalogueProduct).toHaveBeenCalled());
    const input = vi.mocked(api.updateCatalogueProduct).mock.calls[0][2];
    expect(input.name).toBe("Polo Shirt");
    expect(input.measurements).toEqual({
      S: { "Chest width": 48, "Garment length": 68 },
      M: { "Chest width": 51, "Garment length": 70 },
      L: { "Garment length": 72 },
    });
    expect(await screen.findByRole("status")).toHaveTextContent("Product details saved.");
  });

  it("rejects an out-of-range measurement before saving", async () => {
    await openEditor(adminProduct());
    fireEvent.change(screen.getByLabelText("Chest width for size S in centimetres"), { target: { value: "5000" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details and options" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("between 0.1 and 1000");
    expect(api.updateCatalogueProduct).not.toHaveBeenCalled();
  });

  it("configures the allowed variants and their availability", async () => {
    const product = adminProduct();
    vi.mocked(api.saveCatalogueVariants).mockResolvedValue(product);
    await openEditor(product);
    const table = screen.getByRole("table", { name: "Variants" });
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 8); // 4 sizes x 2 colours
    fireEvent.click(screen.getByLabelText("Offer L / Navy"));
    fireEvent.click(screen.getByLabelText("M / Black available"));
    fireEvent.click(screen.getByRole("button", { name: "Save variants" }));
    await waitFor(() => expect(api.saveCatalogueVariants).toHaveBeenCalled());
    const sent = vi.mocked(api.saveCatalogueVariants).mock.calls[0][2];
    expect(sent.map((v) => `${v.size}/${v.colour}/${v.is_available}`)).toEqual([
      "S/Navy/true",
      "M/Navy/true",
      "M/Black/false",
      "L/Navy/true",
      "XL/Black/false",
    ]);
    expect(sent.find((v) => v.size === "M" && v.colour === "Navy")?.id).toBe("v-m-navy");
  });

  it("a requested variant cannot be un-offered", async () => {
    const product = adminProduct({ variants: POLO.variants.map((v) => ({ ...v, in_use: v.id === "v-m-navy" })) });
    await openEditor(product);
    expect(screen.getByLabelText("Offer M / Navy")).toBeDisabled();
    expect(screen.getByLabelText("M / Navy available")).toBeEnabled();
  });

  it("uploads a photograph and a size guide", async () => {
    const product = adminProduct({ images: [], size_guide: null });
    vi.mocked(api.uploadCatalogueImage).mockResolvedValue(product);
    await openEditor(product);
    expect(screen.getByText(/No photographs yet/)).toBeInTheDocument();
    const photo = new File([new Uint8Array([1])], "front.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("Add photograph"), { target: { files: [photo] } });
    await waitFor(() => expect(api.uploadCatalogueImage).toHaveBeenCalledWith(HEADERS, "p-polo", photo, "photo"));
    const guide = new File([new Uint8Array([1])], "guide.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("Upload size guide"), { target: { files: [guide] } });
    await waitFor(() => expect(api.uploadCatalogueImage).toHaveBeenCalledWith(HEADERS, "p-polo", guide, "size_guide"));
  });

  it("changes the primary photograph by reordering", async () => {
    const second = { ...POLO.images[0], id: "i2", display_order: 1 };
    const product = adminProduct({ images: [POLO.images[0], second] });
    vi.mocked(api.reorderCatalogueImages).mockResolvedValue(product);
    await openEditor(product);
    fireEvent.click(screen.getByRole("button", { name: "Make primary" }));
    await waitFor(() => expect(api.reorderCatalogueImages).toHaveBeenCalledWith(HEADERS, "p-polo", ["i2", "i1"]));
  });

  it("shows publish blockers and keeps Publish disabled until they are resolved", async () => {
    await openEditor(adminProduct({ publish_blockers: ["Add at least one variant."] }));
    expect(screen.getByRole("list", { name: "Before publishing" })).toHaveTextContent("Add at least one variant.");
    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();
  });

  it("previews the product exactly as customers see it", async () => {
    vi.mocked(api.previewCatalogueProduct).mockResolvedValue([{ ...POLO, status: "DRAFT" }]);
    await openEditor(adminProduct());
    fireEvent.click(screen.getByRole("button", { name: "Preview as customer" }));
    const preview = await screen.findByLabelText("Customer preview");
    await waitFor(() => expect(preview).toHaveTextContent("Dijital Polo"));
    expect(preview).toHaveTextContent("not visible to customers until published");
    expect(within(preview).getByRole("table", { name: "Measurements (cm)" })).toBeInTheDocument();
  });

  it("keeps the user's input when a save fails", async () => {
    vi.mocked(api.updateCatalogueProduct).mockRejectedValue(new ApiError(409, "Colour 'Black' is still used by a variant."));
    await openEditor(adminProduct());
    fireEvent.change(screen.getByLabelText("Product name"), { target: { value: "Edited name" } });
    fireEvent.click(screen.getByRole("button", { name: "Save details and options" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("still used by a variant");
    expect(screen.getByLabelText("Product name")).toHaveValue("Edited name");
    expect(screen.getByText("Unsaved changes")).toBeInTheDocument();
  });

  it("asks before leaving the editor with unsaved changes", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    await openEditor(adminProduct());
    fireEvent.change(screen.getByLabelText("Product name"), { target: { value: "Changed" } });
    fireEvent.click(screen.getByRole("button", { name: "← Back to catalogue" }));
    expect(confirm).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "← Back to catalogue" })).toBeInTheDocument();
    confirm.mockRestore();
  });
});

describe("Management → Merchandise Requests (branded details)", () => {
  it("shows the product specification and lets staff download the artwork", async () => {
    const row: AdminMerchandiseRequest = {
      id: "r1", reference: "MR-ABCD1234", status: "RECORDED_ONLY", client_id: "c-a", client_name: "Acme Corp",
      item_key: "branded_merchandise", item_label: "Branded Merchandise", requester_name: "Client User",
      requester_email: "cu@example.com", comment: "Embroider logo", quantity: 4, details: {},
      product_id: "p-polo", variant_id: "v-m-navy",
      product_snapshot: { product_name: "Dijital Polo", product_type: "T-Shirt", product_sku: "POLO-01", variant_label: "M / Navy", size: "M", colour: "Navy", variant_sku: null, measurements_cm: { "Chest width": 51 } },
      artwork: { id: "a1", original_filename: "logo.png", content_type: "image/png", size_bytes: 2048 },
      hubspot_ticket_id: null, attempt_count: 1, last_error_code: null, last_error: null, environment: "azure-dev",
      created_at: "2026-11-19T03:04:00Z", submitted_at: "2026-11-19T03:04:00Z", last_attempt_at: null, reconciled_at: null,
    };
    vi.mocked(api.listAdminMerchandiseRequests).mockResolvedValue({ items: [row], total: 1, page: 1, page_size: 25 });
    vi.mocked(api.downloadMerchandiseArtwork).mockResolvedValue(new Blob(["x"]));
    const createObjectURL = vi.fn(() => "blob:x");
    Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() });
    render(<MerchandiseRequestsSection headers={HEADERS} active viewAsActive={false} />);
    const dl = await screen.findByLabelText("Product specification");
    for (const text of ["Dijital Polo", "M / Navy", "Navy", "POLO-01", "51 cm"]) expect(dl).toHaveTextContent(text);
    expect(screen.getByText(/MR-ABCD1234/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Download artwork" }));
    await waitFor(() => expect(api.downloadMerchandiseArtwork).toHaveBeenCalledWith(HEADERS, "r1"));
  });

  it("historic T-Shirt requests still show their recorded details", async () => {
    const row = {
      id: "r0", reference: "MR-OLD00001", status: "SUBMITTED", client_id: "c-a", client_name: "Acme Corp",
      item_key: "t_shirt", item_label: "T-Shirt", requester_name: "Client User", requester_email: "cu@example.com",
      comment: null, quantity: 2, details: { size: "M", colour: "Navy" }, product_snapshot: null, artwork: null,
      hubspot_ticket_id: "123", attempt_count: 1, last_error_code: null, last_error: null, environment: "azure-dev",
      created_at: "2026-11-18T03:04:00Z", submitted_at: "2026-11-18T03:04:00Z", last_attempt_at: null, reconciled_at: null,
    } as AdminMerchandiseRequest;
    vi.mocked(api.listAdminMerchandiseRequests).mockResolvedValue({ items: [row], total: 1, page: 1, page_size: 25 });
    render(<MerchandiseRequestsSection headers={HEADERS} active viewAsActive={false} />);
    expect(await screen.findByText(/T-Shirt/)).toBeInTheDocument();
    expect(screen.getByLabelText("Request details")).toHaveTextContent("Navy");
    expect(screen.queryByLabelText("Product specification")).not.toBeInTheDocument();
  });
});
