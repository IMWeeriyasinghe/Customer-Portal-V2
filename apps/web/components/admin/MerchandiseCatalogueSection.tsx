"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { isRequestable, ProductDetail, ProductImageView } from "@/components/services/merchandiseProducts";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { SkeletonTableRows } from "@/components/ui/Skeleton";
import {
  api,
  ApiError,
  type AdminProduct,
  type AdminProductSummary,
  type AuthHeaders,
  type CatalogueProduct,
  type ProductColour,
  type ProductFieldsInput,
  type ProductStatus,
  type VariantInput,
} from "@/lib/api";

const PAGE_SIZE = 20;
const border = { borderColor: "var(--dt-border-base)" };
const STATUS_LABEL: Record<ProductStatus, string> = {
  DRAFT: "Draft",
  PUBLISHED: "Published",
  UNPUBLISHED: "Unpublished",
  ARCHIVED: "Archived",
};
const STATUS_STYLE: Record<ProductStatus, string> = {
  DRAFT: "bg-slate-100 text-slate-700",
  PUBLISHED: "bg-green-100 text-green-900",
  UNPUBLISHED: "bg-amber-100 text-amber-900",
  ARCHIVED: "bg-slate-200 text-slate-600",
};
const IMAGE_ACCEPT = ".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp";

function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError && err.message ? err.message : fallback;
}

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function StatusBadge({ status }: { status: ProductStatus }) {
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[status]}`}>
      {STATUS_LABEL[status]}
    </span>
  );
}

type Notice = { kind: "ok" | "error"; text: string } | null;

/**
 * Management → Merchandise Catalogue (merchandise_catalogue.view / .manage).
 * Maintains the Branded Merchandise products customers can request. Separate
 * from Merchandise Requests (requests already submitted). Writes need .manage
 * and are disabled during View-As - the API enforces both.
 */
export function MerchandiseCatalogueSection({
  headers,
  active,
  canManage,
  viewAsActive,
}: {
  headers: AuthHeaders;
  active: boolean;
  canManage: boolean;
  viewAsActive: boolean;
}) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const writable = canManage && !viewAsActive;

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Merchandise Catalogue
        </h2>
        <p className="mt-1 text-sm text-slate-500">
          The Branded Merchandise products customers can request. New products start as drafts and are only shown to
          customers once published. Archiving keeps every past request intact.
        </p>
      </div>
      {viewAsActive && canManage && (
        <p role="note" className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Changes are disabled while View-As is active.
        </p>
      )}
      {notice && (
        <p
          role={notice.kind === "error" ? "alert" : "status"}
          className={`rounded-md border px-3 py-2 text-sm ${notice.kind === "error" ? "border-red-200 bg-red-50 text-red-800" : "border-green-200 bg-green-50 text-green-900"}`}
        >
          {notice.text}
        </p>
      )}
      {editingId ? (
        <ProductEditor
          headers={headers}
          productId={editingId}
          writable={writable}
          onClose={() => setEditingId(null)}
          onNotice={setNotice}
        />
      ) : (
        <ProductList
          headers={headers}
          active={active}
          writable={writable}
          onOpen={(id) => {
            setNotice(null);
            setEditingId(id);
          }}
          onNotice={setNotice}
        />
      )}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// List                                                                        //
// --------------------------------------------------------------------------- //
function ProductList({
  headers,
  active,
  writable,
  onOpen,
  onNotice,
}: {
  headers: AuthHeaders;
  active: boolean;
  writable: boolean;
  onOpen: (id: string) => void;
  onNotice: (n: Notice) => void;
}) {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<"" | ProductStatus>("");
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<AdminProductSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [newType, setNewType] = useState("");
  const [previewId, setPreviewId] = useState<string | null>(null);
  const generation = useRef(0);

  const load = useCallback(async () => {
    if (!headers) return;
    const mine = ++generation.current;
    setLoading(true);
    setLoadError(null);
    try {
      const res = await api.listCatalogueProducts(headers, {
        q: query || undefined,
        status: status || undefined,
        includeArchived: status === "ARCHIVED",
        page,
        pageSize: PAGE_SIZE,
      });
      if (mine !== generation.current) return;
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      if (mine === generation.current) setLoadError(errorText(err, "The catalogue could not be loaded."));
    } finally {
      if (mine === generation.current) setLoading(false);
    }
  }, [headers, query, status, page]);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  async function transition(p: AdminProductSummary, action: "publish" | "unpublish" | "archive" | "restore") {
    if (action === "archive" && !window.confirm(`Archive "${p.name}"? Customers will no longer see it. Past requests are kept.`))
      return;
    setBusyId(p.id);
    onNotice(null);
    try {
      const updated = await api.changeCatalogueProductStatus(headers, p.id, action);
      onNotice({ kind: "ok", text: `${updated.name} is now ${STATUS_LABEL[updated.status].toLowerCase()}.` });
      await load();
    } catch (err) {
      onNotice({ kind: "error", text: errorText(err, "The status could not be changed.") });
    } finally {
      setBusyId(null);
    }
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (newName.trim().length < 2 || newType.trim().length < 2) {
      onNotice({ kind: "error", text: "Enter a product name and a product type (at least 2 characters each)." });
      return;
    }
    setBusyId("new");
    try {
      const p = await api.createCatalogueProduct(headers, { name: newName.trim(), product_type: newType.trim() });
      setCreating(false);
      setNewName("");
      setNewType("");
      onNotice({ kind: "ok", text: `${p.name} created as a draft. Add photographs, options and variants, then publish.` });
      onOpen(p.id);
    } catch (err) {
      onNotice({ kind: "error", text: errorText(err, "The product could not be created.") });
    } finally {
      setBusyId(null);
    }
  }

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <form
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            setPage(1);
            setQuery(q.trim());
          }}
          className="flex gap-2"
        >
          <label htmlFor="mc-search" className="sr-only">
            Search products
          </label>
          <input
            id="mc-search"
            type="search"
            value={q}
            placeholder="Search name, type or SKU"
            onChange={(e) => setQ(e.target.value)}
            className="w-64 max-w-full rounded-md border bg-white px-3 py-2 text-sm"
            style={border}
          />
          <button type="submit" className="rounded-md border px-3 py-2 text-sm" style={border}>
            Search
          </button>
        </form>
        <select
          aria-label="Filter by status"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as "" | ProductStatus);
            setPage(1);
          }}
          className="rounded-md border bg-white px-3 py-2 text-sm"
          style={border}
        >
          <option value="">All except archived</option>
          <option value="DRAFT">Draft</option>
          <option value="PUBLISHED">Published</option>
          <option value="UNPUBLISHED">Unpublished</option>
          <option value="ARCHIVED">Archived</option>
        </select>
        {writable && (
          <button
            type="button"
            onClick={() => setCreating((v) => !v)}
            aria-expanded={creating}
            className="ml-auto rounded-md px-4 py-2 text-sm font-medium text-white"
            style={{ background: "var(--dt-brand-orange)" }}
          >
            New product
          </button>
        )}
      </div>

      {creating && writable && (
        <form onSubmit={create} className="grid gap-3 rounded-xl border bg-white p-4 sm:grid-cols-[1fr_1fr_auto]" style={border} aria-label="New product">
          <div>
            <label htmlFor="mc-new-name" className="mb-1 block text-sm font-medium">
              Product name
            </label>
            <input id="mc-new-name" value={newName} maxLength={120} onChange={(e) => setNewName(e.target.value)} className="w-full rounded-md border px-3 py-2 text-sm" style={border} />
          </div>
          <div>
            <label htmlFor="mc-new-type" className="mb-1 block text-sm font-medium">
              Product type
            </label>
            <input id="mc-new-type" value={newType} maxLength={60} placeholder="e.g. T-Shirt, Cap, Umbrella" onChange={(e) => setNewType(e.target.value)} className="w-full rounded-md border px-3 py-2 text-sm" style={border} />
          </div>
          <div className="flex items-end gap-2">
            <button type="submit" disabled={busyId === "new"} className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-60" style={{ background: "var(--dt-brand-orange)" }}>
              {busyId === "new" ? "Creating…" : "Create draft"}
            </button>
            <button type="button" onClick={() => setCreating(false)} className="rounded-md border px-3 py-2 text-sm" style={border}>
              Cancel
            </button>
          </div>
        </form>
      )}

      {loadError ? (
        <ErrorState message={loadError} onRetry={() => void load()} />
      ) : loading && items.length === 0 ? (
        <table className="w-full">
          <tbody>
            <SkeletonTableRows columns={5} rows={3} />
          </tbody>
        </table>
      ) : items.length === 0 ? (
        <EmptyState
          title={query || status ? "No products match these filters." : "No products yet."}
          subtitle={writable && !query && !status ? "Create the first Branded Merchandise product with “New product”." : undefined}
        />
      ) : (
        <ul className="space-y-2" aria-label="Catalogue products" aria-busy={loading}>
          {items.map((p) => {
            const busy = busyId === p.id;
            return (
              <li key={p.id} className="rounded-xl border bg-white p-3" style={border}>
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                  <ProductImageView image={p.primary_image} alt={p.name} className="h-16 w-16 shrink-0 rounded-lg" />
                  <div className="min-w-0 flex-1 text-sm">
                    <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                      {p.name} <StatusBadge status={p.status} />
                    </p>
                    <p className="text-slate-600">
                      {p.product_type} ·{" "}
                      {p.is_available
                        ? `${p.available_variant_count} of ${p.variant_count} option${p.variant_count === 1 ? "" : "s"} available`
                        : "Marked unavailable"}
                    </p>
                    <p className="text-xs text-slate-500">Updated {formatDateTime(p.updated_at)}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button type="button" onClick={() => onOpen(p.id)} className="rounded-md border px-3 py-1.5 text-sm" style={border}>
                      {writable && p.status !== "ARCHIVED" ? "Edit" : "View"}
                    </button>
                    <button
                      type="button"
                      aria-expanded={previewId === p.id}
                      onClick={() => setPreviewId((id) => (id === p.id ? null : p.id))}
                      className="rounded-md border px-3 py-1.5 text-sm"
                      style={border}
                    >
                      Preview
                    </button>
                    {writable && (p.status === "DRAFT" || p.status === "UNPUBLISHED") && (
                      <button type="button" disabled={busy} onClick={() => void transition(p, "publish")} className="rounded-md border border-green-300 px-3 py-1.5 text-sm text-green-900 disabled:opacity-60">
                        Publish
                      </button>
                    )}
                    {writable && p.status === "PUBLISHED" && (
                      <button type="button" disabled={busy} onClick={() => void transition(p, "unpublish")} className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60" style={border}>
                        Unpublish
                      </button>
                    )}
                    {writable && p.status !== "ARCHIVED" && (
                      <button type="button" disabled={busy} onClick={() => void transition(p, "archive")} className="rounded-md border border-red-200 px-3 py-1.5 text-sm text-red-800 disabled:opacity-60">
                        Archive
                      </button>
                    )}
                    {writable && p.status === "ARCHIVED" && (
                      <button type="button" disabled={busy} onClick={() => void transition(p, "restore")} className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60" style={border}>
                        Restore
                      </button>
                    )}
                  </div>
                </div>
                {previewId === p.id && <ProductPreview headers={headers} productId={p.id} />}
              </li>
            );
          })}
        </ul>
      )}

      {pages > 1 && (
        <nav aria-label="Pagination" className="flex items-center justify-between text-sm">
          <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="rounded-md border px-3 py-1.5 disabled:opacity-50" style={border}>
            Previous
          </button>
          <span>
            Page {page} of {pages} · {total} products
          </span>
          <button type="button" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} className="rounded-md border px-3 py-1.5 disabled:opacity-50" style={border}>
            Next
          </button>
        </nav>
      )}
    </div>
  );
}

/** Exactly what a customer sees for this product (drafts included); never creates anything. */
function ProductPreview({ headers, productId }: { headers: AuthHeaders; productId: string }) {
  const [product, setProduct] = useState<CatalogueProduct | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [option, setOption] = useState({ size: "", colour: "" });
  useEffect(() => {
    let cancelled = false;
    api
      .previewCatalogueProduct(headers, productId)
      .then((list) => !cancelled && setProduct(list[0] ?? null))
      .catch((err) => !cancelled && setError(errorText(err, "The preview could not be loaded.")));
    return () => {
      cancelled = true;
    };
  }, [headers, productId]);
  return (
    <div className="mt-3 rounded-xl border bg-slate-50 p-4" style={border} aria-label="Customer preview">
      <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
        Customer preview{product && product.status !== "PUBLISHED" ? " - not visible to customers until published" : ""}
      </p>
      {error ? (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      ) : !product ? (
        <p className="text-sm text-slate-500">Loading…</p>
      ) : (
        <>
          <ProductDetail product={product} size={option.size} colour={option.colour} onChange={setOption} />
          {!isRequestable(product) && (
            <p className="mt-3 text-sm text-slate-600">Customers will see this product as unavailable.</p>
          )}
        </>
      )}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// Editor                                                                      //
// --------------------------------------------------------------------------- //
interface Draft {
  name: string;
  product_type: string;
  description: string;
  sku: string;
  display_order: string;
  is_available: boolean;
  size_note: string;
  sizes: string[];
  colours: ProductColour[];
  measurement_fields: string[];
  measurements: Record<string, Record<string, string>>;
}

function toDraft(p: AdminProduct): Draft {
  const measurements: Record<string, Record<string, string>> = {};
  for (const [row, vals] of Object.entries(p.measurements)) {
    measurements[row] = Object.fromEntries(Object.entries(vals).map(([k, v]) => [k, String(v)]));
  }
  return {
    name: p.name,
    product_type: p.product_type,
    description: p.description ?? "",
    sku: p.sku ?? "",
    display_order: String(p.display_order),
    is_available: p.is_available,
    size_note: p.size_note ?? "",
    sizes: [...p.sizes],
    colours: p.colours.map((c) => ({ name: c.name, hex: c.hex ?? null })),
    measurement_fields: [...p.measurement_fields],
    measurements,
  };
}

function draftToInput(d: Draft): ProductFieldsInput | string {
  const rows = d.sizes.length ? d.sizes : [""];
  const measurements: Record<string, Record<string, number>> = {};
  for (const row of rows) {
    for (const field of d.measurement_fields) {
      const raw = d.measurements[row]?.[field]?.trim();
      if (!raw) continue;
      const n = Number(raw);
      if (!Number.isFinite(n) || n < 0.1 || n > 1000)
        return `${field}${row ? ` (${row})` : ""} must be a number of centimetres between 0.1 and 1000.`;
      (measurements[row] ??= {})[field] = n;
    }
  }
  const order = Number(d.display_order || "0");
  if (!Number.isInteger(order) || order < 0) return "Display order must be a whole number (0 or more).";
  if (d.name.trim().length < 2) return "Enter a product name (at least 2 characters).";
  if (d.product_type.trim().length < 2) return "Enter a product type (at least 2 characters).";
  return {
    name: d.name.trim(),
    product_type: d.product_type.trim(),
    description: d.description.trim() || null,
    sku: d.sku.trim() || null,
    display_order: order,
    is_available: d.is_available,
    size_note: d.size_note.trim() || null,
    sizes: d.sizes,
    colours: d.colours.map((c) => ({ name: c.name, hex: c.hex || null })),
    measurement_fields: d.measurement_fields,
    measurements,
  };
}

interface VariantRow {
  key: string;
  id?: string;
  size: string;
  colour: string;
  offered: boolean;
  is_available: boolean;
  sku: string;
  in_use: boolean;
}

function variantRows(p: AdminProduct): VariantRow[] {
  const sizes = p.sizes.length ? p.sizes : [""];
  const colours = p.colours.length ? p.colours.map((c) => c.name) : [""];
  const rows: VariantRow[] = [];
  for (const size of sizes) {
    for (const colour of colours) {
      const v = p.variants.find((x) => x.size === size && x.colour === colour);
      rows.push({
        key: `${size}|${colour}`,
        id: v?.id,
        size,
        colour,
        offered: Boolean(v),
        is_available: v ? v.is_available : true,
        sku: v?.sku ?? "",
        in_use: Boolean(v?.in_use),
      });
    }
  }
  return rows;
}

function ProductEditor({
  headers,
  productId,
  writable,
  onClose,
  onNotice,
}: {
  headers: AuthHeaders;
  productId: string;
  writable: boolean;
  onClose: () => void;
  onNotice: (n: Notice) => void;
}) {
  const [product, setProduct] = useState<AdminProduct | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [rows, setRows] = useState<VariantRow[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [showPreview, setShowPreview] = useState(false);

  const apply = useCallback((p: AdminProduct) => {
    setProduct(p);
    setDraft(toDraft(p));
    setRows(variantRows(p));
  }, []);

  const load = useCallback(() => {
    setLoadError(null);
    api
      .getCatalogueProduct(headers, productId)
      .then(apply)
      .catch((err) => setLoadError(errorText(err, "The product could not be loaded.")));
  }, [headers, productId, apply]);

  useEffect(() => {
    load();
  }, [load]);

  const fieldsDirty = useMemo(
    () => Boolean(product && draft && JSON.stringify(toDraft(product)) !== JSON.stringify(draft)),
    [product, draft],
  );
  const variantsDirty = useMemo(
    () => Boolean(product && JSON.stringify(variantRows(product)) !== JSON.stringify(rows)),
    [product, rows],
  );
  const dirty = fieldsDirty || variantsDirty;

  // Unsaved-change protection: browser navigation/close.
  useEffect(() => {
    if (!dirty) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  function close() {
    if (dirty && !window.confirm("You have unsaved changes. Leave without saving?")) return;
    onClose();
  }

  async function run(label: string, action: () => Promise<AdminProduct>, success: string) {
    setBusy(label);
    onNotice(null);
    try {
      const p = await action();
      apply(p);
      onNotice({ kind: "ok", text: success });
    } catch (err) {
      // Nothing is applied locally on failure - the editor keeps the user's input.
      onNotice({ kind: "error", text: errorText(err, "The change could not be saved.") });
    } finally {
      setBusy(null);
    }
  }

  if (loadError) return <ErrorState message={loadError} onRetry={load} />;
  if (!product || !draft) {
    return (
      <table className="w-full">
        <tbody>
          <SkeletonTableRows columns={3} rows={4} />
        </tbody>
      </table>
    );
  }

  const editable = writable && product.status !== "ARCHIVED";
  const set = (patch: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const photos = product.images;
  const optionsDirty =
    JSON.stringify([draft.sizes, draft.colours.map((c) => c.name)]) !==
    JSON.stringify([product.sizes, product.colours.map((c) => c.name)]);

  async function saveFields() {
    const input = draftToInput(draft!);
    if (typeof input === "string") {
      onNotice({ kind: "error", text: input });
      return;
    }
    await run("fields", () => api.updateCatalogueProduct(headers, productId, input), "Product details saved.");
  }

  async function saveVariants() {
    const variants: VariantInput[] = rows
      .filter((r) => r.offered)
      .map((r) => ({ id: r.id, size: r.size, colour: r.colour, is_available: r.is_available, sku: r.sku.trim() || null }));
    await run("variants", () => api.saveCatalogueVariants(headers, productId, variants), "Variants saved.");
  }

  async function uploadImage(file: File | undefined, kind: "photo" | "size_guide") {
    if (!file) return;
    await run(
      `upload-${kind}`,
      () => api.uploadCatalogueImage(headers, productId, file, kind),
      kind === "photo" ? "Photograph added." : "Size guide saved.",
    );
  }

  function movePhoto(index: number, delta: number) {
    const ids = photos.map((p) => p.id);
    const target = index + delta;
    if (target < 0 || target >= ids.length) return;
    [ids[index], ids[target]] = [ids[target], ids[index]];
    void run("order", () => api.reorderCatalogueImages(headers, productId, ids), "Photograph order saved.");
  }

  function makePrimary(index: number) {
    const ids = photos.map((p) => p.id);
    const [id] = ids.splice(index, 1);
    void run("order", () => api.reorderCatalogueImages(headers, productId, [id, ...ids]), "Primary photograph changed.");
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={close} className="rounded-md border px-3 py-1.5 text-sm" style={border}>
          ← Back to catalogue
        </button>
        <h3 className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          {product.name}
        </h3>
        <StatusBadge status={product.status} />
        {dirty && <span className="text-sm text-amber-800">Unsaved changes</span>}
        <span className="text-xs text-slate-500">
          {product.request_count} request{product.request_count === 1 ? "" : "s"} · updated {formatDateTime(product.updated_at)}
        </span>
      </div>

      {/* ---- lifecycle ---- */}
      <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-white p-3" style={border}>
        {product.publish_blockers.length > 0 && product.status !== "PUBLISHED" && product.status !== "ARCHIVED" && (
          <ul className="w-full list-disc pl-5 text-sm text-amber-900" aria-label="Before publishing">
            {product.publish_blockers.map((b) => (
              <li key={b}>{b}</li>
            ))}
          </ul>
        )}
        {writable && (product.status === "DRAFT" || product.status === "UNPUBLISHED") && (
          <button
            type="button"
            disabled={busy !== null || dirty || product.publish_blockers.length > 0}
            title={dirty ? "Save your changes first" : undefined}
            onClick={() => void run("status", () => api.changeCatalogueProductStatus(headers, productId, "publish"), "Published - customers can now see this product.")}
            className="rounded-md px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
            style={{ background: "var(--dt-brand-orange)" }}
          >
            Publish
          </button>
        )}
        {writable && product.status === "PUBLISHED" && (
          <button type="button" disabled={busy !== null} onClick={() => void run("status", () => api.changeCatalogueProductStatus(headers, productId, "unpublish"), "Unpublished - hidden from customers.")} className="rounded-md border px-3 py-1.5 text-sm" style={border}>
            Unpublish
          </button>
        )}
        {writable && product.status !== "ARCHIVED" && (
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => {
              if (window.confirm(`Archive "${product.name}"? Customers will no longer see it. Past requests are kept.`))
                void run("status", () => api.changeCatalogueProductStatus(headers, productId, "archive"), "Archived.");
            }}
            className="rounded-md border border-red-200 px-3 py-1.5 text-sm text-red-800"
          >
            Archive
          </button>
        )}
        {writable && product.status === "ARCHIVED" && (
          <button type="button" disabled={busy !== null} onClick={() => void run("status", () => api.changeCatalogueProductStatus(headers, productId, "restore"), "Restored as unpublished.")} className="rounded-md border px-3 py-1.5 text-sm" style={border}>
            Restore
          </button>
        )}
        <button type="button" aria-expanded={showPreview} onClick={() => setShowPreview((v) => !v)} className="ml-auto rounded-md border px-3 py-1.5 text-sm" style={border}>
          {showPreview ? "Hide preview" : "Preview as customer"}
        </button>
      </div>
      {showPreview && <ProductPreview key={product.updated_at} headers={headers} productId={productId} />}

      <fieldset disabled={!editable} className="space-y-5">
        {/* ---- details ---- */}
        <section className="space-y-3 rounded-xl border bg-white p-4" style={border} aria-labelledby="mc-details">
          <h4 id="mc-details" className="font-medium">
            Details
          </h4>
          <div className="grid gap-3 sm:grid-cols-2">
            <TextField id="mc-name" label="Product name" value={draft.name} max={120} onChange={(v) => set({ name: v })} />
            <TextField id="mc-type" label="Product type" value={draft.product_type} max={60} onChange={(v) => set({ product_type: v })} />
            <TextField id="mc-sku" label="Internal reference / SKU (optional)" value={draft.sku} max={64} onChange={(v) => set({ sku: v })} />
            <TextField id="mc-order" label="Display order" value={draft.display_order} inputMode="numeric" onChange={(v) => set({ display_order: v.replace(/[^\d]/g, "") })} />
          </div>
          <div>
            <label htmlFor="mc-description" className="mb-1 block text-sm font-medium">
              Description
            </label>
            <textarea id="mc-description" value={draft.description} maxLength={2000} rows={3} onChange={(e) => set({ description: e.target.value })} className="w-full rounded-md border px-3 py-2 text-sm" style={border} />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={draft.is_available} onChange={(e) => set({ is_available: e.target.checked })} />
            Available to request (untick to show the product as currently unavailable)
          </label>
        </section>

        {/* ---- options + measurements ---- */}
        <section className="space-y-4 rounded-xl border bg-white p-4" style={border} aria-labelledby="mc-options">
          <h4 id="mc-options" className="font-medium">
            Options and measurements
          </h4>
          <p className="text-sm text-slate-500">
            Leave sizes or colours empty when the product has none (e.g. an umbrella). All measurements are in
            centimetres; only enter values you have - nothing is filled in for you.
          </p>
          <ChipListEditor id="mc-sizes" label="Sizes" placeholder="e.g. M" values={draft.sizes} max={40} onChange={(sizes) => set({ sizes })} />
          <ColourEditor colours={draft.colours} onChange={(colours) => set({ colours })} />
          <ChipListEditor
            id="mc-fields"
            label="Measurements (cm)"
            placeholder="e.g. Chest width (garment, flat)"
            values={draft.measurement_fields}
            max={60}
            onChange={(measurement_fields) => set({ measurement_fields })}
          />
          {draft.measurement_fields.length > 0 && (
            <div className="overflow-x-auto">
              <table className="min-w-full text-sm">
                <caption className="mb-1 text-left text-sm font-medium">Measurement values (cm)</caption>
                <thead>
                  <tr className="text-left">
                    <th scope="col" className="py-1 pr-3">{draft.sizes.length ? "Size" : ""}</th>
                    {draft.measurement_fields.map((f) => (
                      <th key={f} scope="col" className="py-1 pr-3 font-medium">
                        {f}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(draft.sizes.length ? draft.sizes : [""]).map((row) => (
                    <tr key={row || "standard"}>
                      <th scope="row" className="py-1 pr-3 text-left font-medium">
                        {row || "Product"}
                      </th>
                      {draft.measurement_fields.map((f) => (
                        <td key={f} className="py-1 pr-3">
                          <input
                            aria-label={`${f}${row ? ` for size ${row}` : ""} in centimetres`}
                            inputMode="decimal"
                            value={draft.measurements[row]?.[f] ?? ""}
                            onChange={(e) =>
                              set({
                                measurements: {
                                  ...draft.measurements,
                                  [row]: { ...(draft.measurements[row] ?? {}), [f]: e.target.value.replace(/[^\d.]/g, "") },
                                },
                              })
                            }
                            className="w-24 rounded-md border px-2 py-1 text-sm"
                            style={border}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <TextField id="mc-size-note" label="Sizing note (optional)" value={draft.size_note} max={300} onChange={(v) => set({ size_note: v })} />
          {editable && (
            <button
              type="button"
              disabled={!fieldsDirty || busy !== null}
              onClick={() => void saveFields()}
              className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
              style={{ background: "var(--dt-brand-orange)" }}
            >
              {busy === "fields" ? "Saving…" : "Save details and options"}
            </button>
          )}
        </section>

        {/* ---- variants ---- */}
        <section className="space-y-3 rounded-xl border bg-white p-4" style={border} aria-labelledby="mc-variants">
          <h4 id="mc-variants" className="font-medium">
            Variants customers can request
          </h4>
          <p className="text-sm text-slate-500">
            Tick each combination you actually offer. Not every size has to come in every colour. A variant that has
            been requested can be marked unavailable, but not removed.
          </p>
          {optionsDirty && (
            <p className="text-sm text-amber-800">Save the options above first - the variant list follows the saved sizes and colours.</p>
          )}
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm" aria-label="Variants">
              <thead>
                <tr className="text-left">
                  <th scope="col" className="py-1 pr-3">Variant</th>
                  <th scope="col" className="py-1 pr-3">Offered</th>
                  <th scope="col" className="py-1 pr-3">Available</th>
                  <th scope="col" className="py-1 pr-3">SKU (optional)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const label = [r.size, r.colour].filter(Boolean).join(" / ") || "Standard";
                  const update = (patch: Partial<VariantRow>) => setRows((all) => all.map((x, j) => (j === i ? { ...x, ...patch } : x)));
                  return (
                    <tr key={r.key} className="border-t border-slate-100">
                      <th scope="row" className="py-1 pr-3 text-left font-medium">
                        {label}
                        {r.in_use && <span className="ml-2 text-xs font-normal text-slate-500">(requested)</span>}
                      </th>
                      <td className="py-1 pr-3">
                        <input type="checkbox" aria-label={`Offer ${label}`} checked={r.offered} disabled={r.in_use || optionsDirty} onChange={(e) => update({ offered: e.target.checked })} />
                      </td>
                      <td className="py-1 pr-3">
                        <input type="checkbox" aria-label={`${label} available`} checked={r.offered && r.is_available} disabled={!r.offered || optionsDirty} onChange={(e) => update({ is_available: e.target.checked })} />
                      </td>
                      <td className="py-1 pr-3">
                        <input aria-label={`SKU for ${label}`} value={r.sku} maxLength={64} disabled={!r.offered || optionsDirty} onChange={(e) => update({ sku: e.target.value })} className="w-36 rounded-md border px-2 py-1 text-sm" style={border} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {editable && (
            <button
              type="button"
              disabled={!variantsDirty || optionsDirty || busy !== null}
              onClick={() => void saveVariants()}
              className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
              style={{ background: "var(--dt-brand-orange)" }}
            >
              {busy === "variants" ? "Saving…" : "Save variants"}
            </button>
          )}
        </section>

        {/* ---- images ---- */}
        <section className="space-y-3 rounded-xl border bg-white p-4" style={border} aria-labelledby="mc-images">
          <h4 id="mc-images" className="font-medium">
            Photographs
          </h4>
          <p className="text-sm text-slate-500">JPEG, PNG or WebP, up to 5 MB. The first photograph is the primary image.</p>
          {photos.length === 0 ? (
            <p className="text-sm text-slate-600">No photographs yet - customers will see a neutral placeholder.</p>
          ) : (
            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4" aria-label="Product photographs">
              {photos.map((img, i) => (
                <li key={img.id} className="rounded-lg border p-2 text-xs" style={border}>
                  <ProductImageView image={img} alt={`${product.name} photograph ${i + 1}`} className="aspect-square w-full rounded-md" />
                  <p className="mt-1 font-medium">{i === 0 ? "Primary" : `Photo ${i + 1}`}</p>
                  {editable && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {i > 0 && (
                        <button type="button" onClick={() => makePrimary(i)} className="rounded border px-1.5 py-0.5" style={border}>
                          Make primary
                        </button>
                      )}
                      <button type="button" aria-label="Move earlier" disabled={i === 0} onClick={() => movePhoto(i, -1)} className="rounded border px-1.5 py-0.5 disabled:opacity-40" style={border}>
                        ←
                      </button>
                      <button type="button" aria-label="Move later" disabled={i === photos.length - 1} onClick={() => movePhoto(i, 1)} className="rounded border px-1.5 py-0.5 disabled:opacity-40" style={border}>
                        →
                      </button>
                      <FileButton label="Replace" accept={IMAGE_ACCEPT} onFile={(f) => void run("replace", () => api.replaceCatalogueImage(headers, productId, img.id, f), "Photograph replaced.")} />
                      <button
                        type="button"
                        onClick={() => {
                          if (window.confirm("Remove this photograph?"))
                            void run("remove", () => api.removeCatalogueImage(headers, productId, img.id), "Photograph removed.");
                        }}
                        className="rounded border border-red-200 px-1.5 py-0.5 text-red-800"
                      >
                        Remove
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
          {editable && (
            <FileButton
              label={busy === "upload-photo" ? "Uploading…" : "Add photograph"}
              accept={IMAGE_ACCEPT}
              primary
              onFile={(f) => void uploadImage(f, "photo")}
            />
          )}

          <h4 className="pt-2 font-medium">Size guide (optional)</h4>
          {product.size_guide ? (
            <div className="flex flex-wrap items-start gap-3">
              <ProductImageView image={product.size_guide} alt={`${product.name} size guide`} className="h-32 w-48 rounded-md border !object-contain" />
              {editable && (
                <div className="flex gap-2 text-sm">
                  <FileButton label="Replace" accept={IMAGE_ACCEPT} onFile={(f) => void uploadImage(f, "size_guide")} />
                  <button
                    type="button"
                    onClick={() => {
                      if (window.confirm("Remove the size guide?"))
                        void run("remove", () => api.removeCatalogueImage(headers, productId, product.size_guide!.id), "Size guide removed.");
                    }}
                    className="rounded-md border border-red-200 px-3 py-1.5 text-red-800"
                  >
                    Remove
                  </button>
                </div>
              )}
            </div>
          ) : editable ? (
            <FileButton label={busy === "upload-size_guide" ? "Uploading…" : "Upload size guide"} accept={IMAGE_ACCEPT} onFile={(f) => void uploadImage(f, "size_guide")} />
          ) : (
            <p className="text-sm text-slate-600">No size guide.</p>
          )}
        </section>
      </fieldset>
    </div>
  );
}

// --------------------------------------------------------------------------- //
// Small inputs                                                                //
// --------------------------------------------------------------------------- //
function TextField({
  id,
  label,
  value,
  onChange,
  max,
  inputMode,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (v: string) => void;
  max?: number;
  inputMode?: "numeric" | "decimal";
}) {
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-sm font-medium">
        {label}
      </label>
      <input id={id} value={value} maxLength={max} inputMode={inputMode} onChange={(e) => onChange(e.target.value)} className="w-full rounded-md border px-3 py-2 text-sm" style={border} />
    </div>
  );
}

function FileButton({
  label,
  accept,
  onFile,
  primary = false,
}: {
  label: string;
  accept: string;
  onFile: (f: File) => void;
  primary?: boolean;
}) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <>
      <button
        type="button"
        onClick={() => ref.current?.click()}
        className={primary ? "rounded-md px-3 py-1.5 text-sm font-medium text-white" : "rounded border px-1.5 py-0.5"}
        style={primary ? { background: "var(--dt-brand-orange)" } : border}
      >
        {label}
      </button>
      <input
        ref={ref}
        type="file"
        accept={accept}
        aria-label={label}
        className="sr-only"
        tabIndex={-1}
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) onFile(f);
        }}
      />
    </>
  );
}

function ChipListEditor({
  id,
  label,
  placeholder,
  values,
  max,
  onChange,
}: {
  id: string;
  label: string;
  placeholder: string;
  values: string[];
  max: number;
  onChange: (v: string[]) => void;
}) {
  const [text, setText] = useState("");
  const add = () => {
    const v = text.trim().replace(/\s+/g, " ");
    if (!v || values.some((x) => x.toLowerCase() === v.toLowerCase())) return;
    onChange([...values, v]);
    setText("");
  };
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-sm font-medium">
        {label}
      </label>
      <ul className="mb-2 flex flex-wrap gap-2" aria-label={label}>
        {values.map((v, i) => (
          <li key={v} className="flex items-center gap-1 rounded-full border bg-slate-50 px-2 py-0.5 text-sm" style={border}>
            {v}
            <button type="button" aria-label={`Move ${v} earlier`} disabled={i === 0} onClick={() => onChange(values.map((x, j) => (j === i - 1 ? v : j === i ? values[i - 1] : x)))} className="px-1 disabled:opacity-30">
              ‹
            </button>
            <button type="button" aria-label={`Remove ${v}`} onClick={() => onChange(values.filter((x) => x !== v))} className="px-1 text-red-700">
              ×
            </button>
          </li>
        ))}
      </ul>
      <div className="flex gap-2">
        <input
          id={id}
          value={text}
          maxLength={max}
          placeholder={placeholder}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }}
          className="w-64 max-w-full rounded-md border px-3 py-1.5 text-sm"
          style={border}
        />
        <button type="button" onClick={add} className="rounded-md border px-3 py-1.5 text-sm" style={border}>
          Add
        </button>
      </div>
    </div>
  );
}

function ColourEditor({ colours, onChange }: { colours: ProductColour[]; onChange: (c: ProductColour[]) => void }) {
  const [name, setName] = useState("");
  const [hex, setHex] = useState("#1f2a44");
  const [withSwatch, setWithSwatch] = useState(false);
  const add = () => {
    const v = name.trim().replace(/\s+/g, " ");
    if (!v || colours.some((c) => c.name.toLowerCase() === v.toLowerCase())) return;
    onChange([...colours, { name: v, hex: withSwatch ? hex.toUpperCase() : null }]);
    setName("");
  };
  return (
    <div>
      <label htmlFor="mc-colour" className="mb-1 block text-sm font-medium">
        Colours
      </label>
      <ul className="mb-2 flex flex-wrap gap-2" aria-label="Colours">
        {colours.map((c) => (
          <li key={c.name} className="flex items-center gap-1 rounded-full border bg-slate-50 px-2 py-0.5 text-sm" style={border}>
            {c.hex && <span aria-hidden="true" className="inline-block h-3 w-3 rounded-full border border-slate-300" style={{ background: c.hex }} />}
            {c.name}
            <button type="button" aria-label={`Remove ${c.name}`} onClick={() => onChange(colours.filter((x) => x.name !== c.name))} className="px-1 text-red-700">
              ×
            </button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        <input
          id="mc-colour"
          value={name}
          maxLength={60}
          placeholder="e.g. Navy"
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add();
            }
          }}
          className="w-48 rounded-md border px-3 py-1.5 text-sm"
          style={border}
        />
        <label className="flex items-center gap-1 text-sm">
          <input type="checkbox" checked={withSwatch} onChange={(e) => setWithSwatch(e.target.checked)} />
          Swatch
        </label>
        {withSwatch && (
          <input type="color" aria-label="Swatch colour" value={hex} onChange={(e) => setHex(e.target.value)} className="h-8 w-10 rounded border" style={border} />
        )}
        <button type="button" onClick={add} className="rounded-md border px-3 py-1.5 text-sm" style={border}>
          Add colour
        </button>
      </div>
    </div>
  );
}
