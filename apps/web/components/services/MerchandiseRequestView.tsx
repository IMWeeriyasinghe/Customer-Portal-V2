"use client";

import { HelpLink } from "@/components/help/HelpLink";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { SkeletonCard } from "@/components/ui/Skeleton";
import { useAuthContext } from "@/lib/AuthContext";
import { MerchandiseItemImage } from "@/components/ui/MerchandiseItemImage";
import {
  api,
  ApiError,
  clientServiceClientIds,
  type MerchandiseCatalogue,
  type MerchandiseDetailField,
  type MerchandiseMyRequestOut,
  type MerchandiseRequestResult,
} from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { isRequestable, ProductCard, ProductDetail, resolveVariant } from "./merchandiseProducts";
import { formatDate, formatFileSize, ServicesPageHeader } from "./servicesShared";

const MAX_COMMENT = 2000;

// --- My Requests helpers ---

const STAGE_LABEL: Record<string, string> = {
  New: "Received",
  "In Progress": "In Progress",
  "Waiting on Client": "Waiting on You",
  Ordered: "Ordered",
  Completed: "Completed",
};

const STAGE_DOT: Record<string, string> = {
  New: "bg-blue-500",
  "In Progress": "bg-yellow-500",
  "Waiting on Client": "bg-orange-500",
  Ordered: "bg-teal-500",
  Completed: "bg-green-500",
};

function customerLabel(r: MerchandiseMyRequestOut): string {
  if (r.fulfilment_stage_name) return STAGE_LABEL[r.fulfilment_stage_name] ?? r.fulfilment_stage_name;
  return "Processing";
}

function stageDotClass(r: MerchandiseMyRequestOut): string {
  if (r.fulfilment_stage_name) return STAGE_DOT[r.fulfilment_stage_name] ?? "bg-grey-400";
  return "bg-gray-400";
}

function MyRequestCard({
  r,
  onView,
}: {
  r: MerchandiseMyRequestOut;
  onView: (id: string) => void;
}) {
  const border = { borderColor: "var(--dt-border-base)" };
  const label = customerLabel(r);
  const dot = stageDotClass(r);
  const title = [r.item_display_name, r.product_name, r.variant_description].filter(Boolean).join(" — ");
  return (
    <li className="flex gap-3 rounded-xl border bg-white p-4" style={border}>
      <MerchandiseItemImage
        itemKey={r.item_key}
        thumbnailUrl={r.product_thumbnail_url}
        className="h-10 w-10 shrink-0 rounded-md"
        iconSize="text-xl"
      />
      <div className="min-w-0 flex-1 text-sm">
        <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>{title}</p>
        <p className="text-slate-600">{r.client_name} · Qty {r.quantity}</p>
        <p className="text-slate-500">{r.reference} · {formatDate(r.created_at)}</p>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <span className="flex items-center gap-1.5 text-slate-700">
            <span className={`inline-block h-2 w-2 rounded-full ${dot}`} />
            {label}
          </span>
          {r.fulfilment_synced_label && (
            <span className="text-xs text-slate-400">{r.fulfilment_synced_label}</span>
          )}
          <button
            type="button"
            onClick={() => onView(r.id)}
            className="text-xs font-medium underline-offset-2 hover:underline"
            style={{ color: "var(--dt-brand-orange)" }}
          >
            View details →
          </button>
        </div>
      </div>
    </li>
  );
}

function MyRequestDetail({
  r,
  onBack,
}: {
  r: MerchandiseMyRequestOut;
  onBack: () => void;
}) {
  const border = { borderColor: "var(--dt-border-base)" };
  const label = customerLabel(r);
  const dot = stageDotClass(r);
  return (
    <div className="space-y-4">
      <button
        type="button"
        onClick={onBack}
        className="text-sm font-medium underline-offset-2 hover:underline"
        style={{ color: "var(--dt-brand-orange)" }}
      >
        ← Back to My Requests
      </button>
      <div className="rounded-xl border bg-white p-5" style={border}>
        <div className="flex gap-4">
          <MerchandiseItemImage
            itemKey={r.item_key}
            thumbnailUrl={r.product_thumbnail_url}
            className="h-20 w-20 shrink-0 rounded-lg"
            iconSize="text-3xl"
          />
          <div className="text-sm">
            <p className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
              {[r.item_display_name, r.product_name, r.variant_description].filter(Boolean).join(" — ")}
            </p>
            <p className="text-slate-600">{r.client_name} · Qty {r.quantity}</p>
            <p className="mt-1 font-mono text-slate-500">{r.reference}</p>
            <p className="text-xs text-slate-400">Submitted {formatDate(r.created_at)}</p>
          </div>
        </div>
        <div className="mt-4 flex items-center gap-2">
          <span className={`inline-block h-2.5 w-2.5 rounded-full ${dot}`} />
          <span className="text-sm font-medium">{label}</span>
          {r.fulfilment_synced_label && (
            <span className="text-xs text-slate-400">· {r.fulfilment_synced_label}</span>
          )}
        </div>
        {(r.comment || r.has_artwork || r.custom_item_name) && (
          <dl className="mt-3 grid grid-cols-[auto,1fr] gap-x-3 gap-y-1 text-sm">
            {r.custom_item_name && (
              <>
                <dt className="text-slate-500">Item name</dt>
                <dd>{r.custom_item_name}</dd>
              </>
            )}
            {r.comment && (
              <>
                <dt className="text-slate-500">Notes</dt>
                <dd className="text-slate-700">{r.comment}</dd>
              </>
            )}
            {r.has_artwork && (
              <>
                <dt className="text-slate-500">Artwork</dt>
                <dd>Attached</dd>
              </>
            )}
          </dl>
        )}
      </div>
    </div>
  );
}

function MyRequestsTab({
  headers,
  initialRef,
}: {
  headers: NonNullable<ReturnType<typeof useAuthContext>["headers"]>;
  initialRef?: string;
}) {
  const border = { borderColor: "var(--dt-border-base)" };
  const [items, setItems] = useState<MerchandiseMyRequestOut[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadMore, setLoadMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "in_progress" | "completed">("all");
  const [detailId, setDetailId] = useState<string | null>(null);
  const [detailItem, setDetailItem] = useState<MerchandiseMyRequestOut | null>(null);
  const deepLinked = useRef(false);

  const fetchPage = useCallback(
    async (cursor?: string | null) => {
      try {
        const res = await api.getMyMerchandiseRequests(headers, { cursor: cursor ?? undefined, limit: 20 });
        setItems((prev) => (cursor ? [...prev, ...res.items] : res.items));
        setNextCursor(res.next_cursor);
        return res.items;
      } catch {
        setError("Your requests could not be loaded.");
        return [];
      } finally {
        setLoading(false);
        setLoadMore(false);
      }
    },
    [headers],
  );

  useEffect(() => {
    setLoading(true);
    void fetchPage(null).then((loaded) => {
      if (!initialRef || deepLinked.current) return;
      const match = loaded.find((r) => r.reference.toUpperCase() === initialRef.toUpperCase());
      if (match) {
        deepLinked.current = true;
        setDetailItem(match);
        setDetailId(match.id);
      } else {
        // Not on first page — fetch by reference via ID lookup fallback
        api.getMyMerchandiseRequests(headers, { limit: 200 }).then((all) => {
          const found = all.items.find((r) => r.reference.toUpperCase() === initialRef.toUpperCase());
          if (found && !deepLinked.current) {
            deepLinked.current = true;
            setDetailItem(found);
            setDetailId(found.id);
          }
        }).catch(() => { /* silent */ });
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fetchPage]);

  async function handleLoadMore() {
    if (!nextCursor) return;
    setLoadMore(true);
    await fetchPage(nextCursor);
  }

  async function openDetail(id: string) {
    const local = items.find((i) => i.id === id);
    if (local) {
      setDetailItem(local);
      setDetailId(id);
      return;
    }
    try {
      const r = await api.getMyMerchandiseRequest(headers, id);
      setDetailItem(r);
      setDetailId(id);
    } catch {
      // fall back: show from list
    }
  }

  if (detailId && detailItem) {
    return <MyRequestDetail r={detailItem} onBack={() => { setDetailId(null); setDetailItem(null); }} />;
  }

  const filtered = items.filter((r) => {
    if (search && !r.reference.toLowerCase().includes(search.toLowerCase()) && !r.item_display_name.toLowerCase().includes(search.toLowerCase())) return false;
    if (statusFilter === "in_progress") {
      const label = customerLabel(r);
      return label !== "Completed" && label !== "Processing";
    }
    if (statusFilter === "completed") return customerLabel(r) === "Completed";
    return true;
  });

  return (
    <div className="space-y-4">
      <HelpLink article="merchandise-track" about="Request statuses" />
      <div className="flex flex-wrap gap-2">
        <input
          type="search"
          placeholder="Search by reference or item…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="rounded-md border bg-white px-3 py-1.5 text-sm"
          style={border}
        />
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
          className="rounded-md border bg-white px-3 py-1.5 text-sm"
          style={border}
        >
          <option value="all">All</option>
          <option value="in_progress">In Progress</option>
          <option value="completed">Completed</option>
        </select>
      </div>
      {error ? (
        <ErrorState message={error} onRetry={() => { setLoading(true); void fetchPage(null); }} />
      ) : loading ? (
        <SkeletonCard className="h-32" />
      ) : filtered.length === 0 ? (
        <EmptyState
          title={search || statusFilter !== "all" ? "No matching requests." : "You haven't submitted any merchandise requests yet."}
        />
      ) : (
        <ul className="space-y-2" aria-label="My merchandise requests">
          {filtered.map((r) => (
            <MyRequestCard key={r.id} r={r} onView={(id) => void openDetail(id)} />
          ))}
        </ul>
      )}
      {nextCursor && !search && statusFilter === "all" && (
        <div className="flex justify-center">
          <button
            type="button"
            onClick={() => void handleLoadMore()}
            disabled={loadMore}
            className="rounded-md border px-4 py-2 text-sm disabled:opacity-60"
            style={border}
          >
            {loadMore ? "Loading…" : "Load more"}
          </button>
        </div>
      )}
    </div>
  );
}
const MAX_QUANTITY = 1000;
const MAX_CUSTOM_NAME = 120;
const CUSTOM_KEY = "other";
const BRANDED_KEY = "branded_merchandise";
const CUSTOM_MIN_DETAILS = 10;
const TSHIRT_SIZES = ["XS", "S", "M", "L", "XL", "2XL", "3XL", "Mixed"];

/** Labels/inputs for the optional category-specific fields the API lists per item. */
const DETAIL_META: Record<MerchandiseDetailField, { label: string; hint?: string; max?: number }> = {
  size: { label: "Size" },
  colour: { label: "Colour", max: 60 },
  design: { label: "Design or design description", hint: "Describe the design or where the logo goes.", max: 500 },
  value: { label: "Value (AUD)", hint: "For example 50 or 75.50" },
  message: { label: "Message", hint: "A message to include with the gift.", max: 500 },
  delivery_date: { label: "Delivery date" },
};

function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function newKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`;
}

type Outcome =
  | { kind: "done"; result: MerchandiseRequestResult }
  | { kind: "confirming"; result: MerchandiseRequestResult }
  | { kind: "error"; message: string; retryable: boolean };

/**
 * One merchandise item type per request, with a quantity and free-text
 * details. "Other / Custom Request" additionally needs a name and a
 * meaningful description. During View-As the form is shown read-only and
 * never submits (the API refuses it too).
 *
 * One merchandise item per request. The idempotency key is generated once per
 * form instance and REUSED on "Try again" / "Check status", so a retry or a
 * double-click can never create a second HubSpot ticket; only "Submit another
 * request" (after a settled outcome) starts a new key.
 */
export function MerchandiseRequestView({ preview = false }: { preview?: boolean } = {}) {
  const { headers } = useAuthContext();
  const { me, loading: meLoading } = useMe();
  const searchParams = useSearchParams();
  const router = useRouter();
  const activeTab = (searchParams.get("tab") ?? "submit") as "submit" | "requests";
  // `preview` = Management's read-only form preview (no customer relationship needed).
  const eligible = preview || clientServiceClientIds(me, "merchandise").length > 0;

  const [catalogue, setCatalogue] = useState<MerchandiseCatalogue | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [clientId, setClientId] = useState("");
  const [itemKey, setItemKey] = useState("");
  const [comment, setComment] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [customName, setCustomName] = useState("");
  const [details, setDetails] = useState<Partial<Record<MerchandiseDetailField, string>>>({});
  const [productId, setProductId] = useState("");
  const [option, setOption] = useState({ size: "", colour: "" });
  const [artwork, setArtwork] = useState<{ id: string; name: string; size: number } | null>(null);
  const [artworkBusy, setArtworkBusy] = useState(false);
  const [artworkError, setArtworkError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const keyRef = useRef<string>(newKey());
  const outcomeRef = useRef<HTMLDivElement>(null);

  const loadCatalogue = useCallback(
    (isCancelled: () => boolean = () => false) => {
      if (!eligible || !headers) return;
      setLoadError(null);
      (preview ? api.previewMerchandiseForm(headers) : api.getMerchandiseCatalogue(headers))
        .then((c) => {
          if (isCancelled()) return;
          setCatalogue(c);
          // A Super Administrator always chooses the client (v2.29.0).
          if (c.eligible_clients.length === 1 && !c.client_selection_required) setClientId(c.eligible_clients[0].id);
        })
        .catch(() => {
          if (!isCancelled()) setLoadError("The merchandise catalogue could not be loaded.");
        });
    },
    [eligible, headers, preview],
  );

  useEffect(() => {
    let cancelled = false;
    loadCatalogue(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [loadCatalogue]);

  useEffect(() => {
    if (outcome) outcomeRef.current?.focus();
  }, [outcome]);

  async function submit(e?: React.FormEvent) {
    e?.preventDefault();
    if (submitting || !headers || readOnly) return;
    if (!clientId) return setFormError("Choose the client this request is for.");
    if (!itemKey) return setFormError("Choose an item.");
    const qty = Number(quantity);
    if (!/^\d+$/.test(quantity.trim()) || qty < 1 || qty > MAX_QUANTITY)
      return setFormError(`Enter a quantity between 1 and ${MAX_QUANTITY}.`);
    const v = details.value?.trim();
    if (detailFields.includes("value") && v && !(/^\d+(\.\d{1,2})?$/.test(v) && Number(v) > 0 && Number(v) <= 100000))
      return setFormError("Enter a value between 0.01 and 100000, with at most two decimal places.");
    const dd = details.delivery_date?.trim();
    if (detailFields.includes("delivery_date") && dd && dd < today())
      return setFormError("The delivery date cannot be in the past.");
    if (itemKey === BRANDED_KEY) {
      if (!selectedProduct) return setFormError("Choose a product.");
      if (!isRequestable(selectedProduct))
        return setFormError("This product is currently unavailable. Choose another product, or use Other / Custom Request.");
      if (!selectedVariant) return setFormError("Choose an available option for this product.");
      if (artworkBusy) return setFormError("Wait for the artwork upload to finish.");
    }
    if (itemKey === CUSTOM_KEY) {
      if (customName.trim().length < 2) return setFormError("Enter the name of the item you need.");
      if (comment.trim().length < CUSTOM_MIN_DETAILS)
        return setFormError(`Describe your request (at least ${CUSTOM_MIN_DETAILS} characters).`);
    }
    setFormError(null);
    setSubmitting(true);
    try {
      const result = await api.submitMerchandiseRequest(headers, {
        client_id: clientId,
        item_key: itemKey,
        comment: comment.trim() || undefined,
        quantity: qty,
        custom_item_name: itemKey === CUSTOM_KEY ? customName.trim() : undefined,
        details: selectedDetails(),
        product_id: itemKey === BRANDED_KEY ? selectedProduct?.id : undefined,
        variant_id: itemKey === BRANDED_KEY ? selectedVariant?.id : undefined,
        artwork_id: itemKey === BRANDED_KEY ? artwork?.id : undefined,
        idempotency_key: keyRef.current,
      });
      setOutcome({ kind: result.status === "UNCERTAIN" ? "confirming" : "done", result });
    } catch (err) {
      if (err instanceof ApiError) {
        // 502: HubSpot definitely did not create a ticket -> same key may retry.
        // 409: still in progress (or the key was reused) -> check again.
        // 429: hourly limit. 0: network - outcome unknown, retry is safe (same key).
        const retryable = err.status === 502 || err.status === 409 || err.status === 0;
        // The catalogue may have changed (a product/option became unavailable):
        // refresh it so the page shows what can be requested now.
        if (err.status === 409 && itemKey === BRANDED_KEY) loadCatalogue();
        setOutcome({
          kind: "error",
          message:
            err.status === 0
              ? "We couldn't reach the portal. Check your connection and try again - your request won't be duplicated."
              : err.message || "The request could not be submitted.",
          retryable,
        });
      } else {
        setOutcome({ kind: "error", message: "The request could not be submitted.", retryable: true });
      }
    } finally {
      setSubmitting(false);
    }
  }

  // Changing WHAT is requested makes it a different request (new key); a plain
  // retry of the same selection keeps the key, so it can never duplicate.
  function changeSelection(next: {
    clientId?: string;
    itemKey?: string;
    quantity?: string;
    customName?: string;
    productId?: string;
    option?: { size: string; colour: string };
  }) {
    if (outcome?.kind === "error") {
      keyRef.current = newKey();
      setOutcome(null);
    }
    if (next.clientId !== undefined) setClientId(next.clientId);
    if (next.itemKey !== undefined) {
      setItemKey(next.itemKey);
      setDetails({}); // never carry one category's details into another
    }
    if (next.productId !== undefined) {
      setProductId(next.productId);
      setOption({ size: "", colour: "" });
    }
    if (next.option !== undefined) setOption(next.option);
    if (next.quantity !== undefined) setQuantity(next.quantity);
    if (next.customName !== undefined) setCustomName(next.customName);
  }

  function startAnother() {
    keyRef.current = newKey();
    setOutcome(null);
    setItemKey("");
    setComment("");
    setQuantity("1");
    setCustomName("");
    setDetails({});
    setProductId("");
    setOption({ size: "", colour: "" });
    setArtwork(null);
  }

  async function uploadArtwork(file: File | undefined) {
    if (!file || !headers || readOnly) return;
    setArtworkError(null);
    if (!clientId) return setArtworkError("Choose the client first.");
    const maxBytes = catalogue?.artwork_max_bytes ?? 0;
    if (maxBytes && file.size > maxBytes) return setArtworkError(`The file exceeds the ${formatFileSize(maxBytes)} limit.`);
    setArtworkBusy(true);
    try {
      const uploaded = await api.uploadMerchandiseArtwork(headers, clientId, file);
      if (outcome?.kind === "error") {
        keyRef.current = newKey();
        setOutcome(null);
      }
      setArtwork({ id: uploaded.id, name: uploaded.original_filename, size: uploaded.size_bytes });
    } catch (err) {
      setArtworkError(err instanceof ApiError && err.message ? err.message : "The file could not be uploaded.");
    } finally {
      setArtworkBusy(false);
    }
  }

  function removeArtwork() {
    if (artwork && headers) void api.deleteMerchandiseArtwork(headers, artwork.id).catch(() => undefined);
    if (outcome?.kind === "error") {
      keyRef.current = newKey();
      setOutcome(null);
    }
    setArtwork(null);
  }

  const readOnly = preview || Boolean(me?.client_services_read_only || catalogue?.read_only);
  const isCustom = itemKey === CUSTOM_KEY;
  const items = catalogue?.items ?? [];
  const detailFields = items.find((i) => i.key === itemKey)?.detail_fields ?? [];
  const products = catalogue?.products ?? [];
  const selectedProduct = products.find((p) => p.id === productId);
  const selectedVariant = resolveVariant(selectedProduct, option.size, option.colour);
  const isBranded = itemKey === BRANDED_KEY;

  /** Only the selected category's non-empty fields are sent. */
  function selectedDetails() {
    const out: Partial<Record<MerchandiseDetailField, string>> = {};
    for (const f of detailFields) {
      const v = details[f]?.trim();
      if (v) out[f] = v;
    }
    return Object.keys(out).length ? out : undefined;
  }
  const clients = catalogue?.eligible_clients ?? [];
  const selectionRequired = !!catalogue?.client_selection_required;
  const selectedClientName = clients.find((c) => c.id === clientId)?.name;
  const border = { borderColor: "var(--dt-border-base)" };

  function setTab(tab: "submit" | "requests") {
    const params = new URLSearchParams(searchParams.toString());
    if (tab === "submit") params.delete("tab");
    else params.set("tab", tab);
    router.replace(`?${params.toString()}`);
  }

  return (
    <div className="mx-auto max-w-[1100px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <ServicesPageHeader
        title="Merchandise Requests"
        intro="Request merchandise for your team: choose from our branded products, gifts and wellness packs - or Other / Custom Request for anything else. Dijital Team will be in touch to arrange the details."
        breadcrumb={{ href: "/services", label: "Client Services" }}
      />

      {!preview && (
        <div className="mb-5 flex gap-1 border-b" style={border}>
          {(["submit", "requests"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setTab(tab)}
              className={`px-4 py-2 text-sm font-medium transition-colors ${activeTab === tab ? "border-b-2 border-orange-500 text-orange-600" : "text-slate-600 hover:text-slate-900"}`}
            >
              {tab === "submit" ? "New Request" : "My Requests"}
            </button>
          ))}
        </div>
      )}

      {!preview && activeTab === "requests" && headers ? (
        <MyRequestsTab headers={headers} initialRef={searchParams.get("ref") ?? undefined} />
      ) : meLoading && !me ? (
        <SkeletonCard className="h-48" />
      ) : !eligible ? (
        <EmptyState
          title="Merchandise Requests is not available for your account."
          subtitle="Requests can be made by Client Users and Client Managers of a client organisation."
        />
      ) : loadError ? (
        <ErrorState message={loadError} onRetry={() => window.location.reload()} />
      ) : !catalogue ? (
        <SkeletonCard className="h-48" />
      ) : outcome && outcome.kind !== "error" ? (
        <div
          ref={outcomeRef}
          tabIndex={-1}
          role="status"
          aria-live="polite"
          className={`rounded-2xl border p-6 ${outcome.kind === "confirming" ? "border-amber-200 bg-amber-50" : "border-green-200 bg-green-50"}`}
        >
          <p className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {outcome.kind === "confirming"
              ? "We're confirming your request"
              : outcome.result.status === "RECORDED_ONLY"
                ? "Request recorded"
                : outcome.result.status === "UNCERTAIN"
                  ? "Request recorded — processing may take longer than usual"
                  : "Request received"}
          </p>
          <p className="mt-1 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            {outcome.result.message}
          </p>
          <dl className="mt-3 grid grid-cols-[auto,1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-slate-500">Reference</dt>
            <dd className="flex items-center gap-2">
              <span className="font-mono font-semibold">{outcome.result.reference}</span>
              <button
                type="button"
                onClick={() => void navigator.clipboard.writeText(outcome.result.reference)}
                className="text-xs text-slate-500 underline-offset-2 hover:underline"
                title="Copy reference"
              >
                Copy
              </button>
            </dd>
            <dt className="text-slate-500">Item</dt>
            <dd>
              {outcome.result.item_label}
              {outcome.result.custom_item_name ? `: ${outcome.result.custom_item_name}` : ""}
            </dd>
            {outcome.result.product_snapshot && (
              <>
                <dt className="text-slate-500">Product</dt>
                <dd>{outcome.result.product_snapshot.product_name}</dd>
                <dt className="text-slate-500">Option</dt>
                <dd>{outcome.result.product_snapshot.variant_label}</dd>
              </>
            )}
            {outcome.result.artwork && (
              <>
                <dt className="text-slate-500">Artwork</dt>
                <dd>{outcome.result.artwork.original_filename}</dd>
              </>
            )}
            <dt className="text-slate-500">Quantity</dt>
            <dd>{outcome.result.quantity ?? 1}</dd>
            {Object.entries(outcome.result.details ?? {}).map(([k, v]) => (
              <Fragment key={k}>
                <dt className="text-slate-500">{DETAIL_META[k as MerchandiseDetailField]?.label ?? k}</dt>
                <dd>{v}</dd>
              </Fragment>
            ))}
            {selectedClientName && (
              <>
                <dt className="text-slate-500">Client</dt>
                <dd>{selectedClientName}</dd>
              </>
            )}
          </dl>
          <div className="mt-4 flex flex-wrap gap-2">
            {outcome.kind === "confirming" ? (
              <button
                type="button"
                onClick={() => void submit()}
                disabled={submitting}
                className="rounded-md border bg-white px-4 py-2 text-sm font-medium disabled:opacity-60"
                style={border}
              >
                {submitting ? "Checking…" : "Check status"}
              </button>
            ) : (
              <button
                type="button"
                onClick={startAnother}
                className="rounded-md px-4 py-2 text-sm font-medium text-white"
                style={{ background: "var(--dt-brand-orange)" }}
              >
                Submit another request
              </button>
            )}
            <button
              type="button"
              onClick={() => setTab("requests")}
              className="rounded-md border bg-white px-4 py-2 text-sm font-medium"
              style={border}
            >
              View in My Requests
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-5" aria-label="Merchandise request">
          {readOnly && (
            <p
              role="note"
              className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm font-medium text-amber-900"
            >
              {preview
                ? "Preview only - this is the form customers see. You can try the fields, but nothing can be submitted from here."
                : `Preview only - you are viewing as ${me?.viewing_as?.target_display_name || "another user"}. You can try the form, but requests can only be submitted by the person themselves.`}
            </p>
          )}
          {readOnly && clients.length === 1 && (
            <p className="text-sm">
              <span className="font-medium">Client:</span> {clients[0].name}
            </p>
          )}
          {preview && (
            <p className="text-sm text-slate-600">
              Customers choose from the clients they hold a Client User or Client Manager relationship with.
            </p>
          )}
          {(clients.length > 1 || (selectionRequired && !readOnly && clients.length > 0)) && (
            <div>
              <label htmlFor="mr-client" className="mb-1 block text-sm font-medium">
                Client
              </label>
              {selectionRequired && (
                <p id="mr-client-hint" className="mb-1 text-xs text-slate-600">
                  As a Portal Super Administrator, choose the client this request is for. It is recorded against
                  that client and under your own name.
                </p>
              )}
              <select
                id="mr-client"
                aria-describedby={selectionRequired ? "mr-client-hint" : undefined}
                value={clientId}
                onChange={(e) => changeSelection({ clientId: e.target.value })}
                className="w-full max-w-sm rounded-md border bg-white px-3 py-2 text-sm"
                style={border}
              >
                <option value="">Select a client…</option>
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
          )}

          <fieldset>
            <legend className="mb-2 text-sm font-medium">Item type</legend>
            <div role="radiogroup" className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {items.map((item) => {
                const selected = itemKey === item.key;
                return (
                  <label
                    key={item.key}
                    className={`flex cursor-pointer gap-3 rounded-xl border bg-white p-4 transition focus-within:outline-2 ${selected ? "border-orange-400 ring-2 ring-orange-200" : "hover:border-orange-200"}`}
                    style={selected ? undefined : border}
                  >
                    <input
                      type="radio"
                      name="merchandise-item"
                      value={item.key}
                      checked={selected}
                      onChange={() => changeSelection({ itemKey: item.key })}
                      className="mt-1"
                    />
                    <span>
                      <span className="block font-medium" style={{ color: "var(--dt-text-primary)" }}>
                        {item.label}
                      </span>
                      <span className="block text-sm" style={{ color: "var(--dt-text-muted)" }}>
                        {item.description}
                      </span>
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>

          {isCustom && (
            <div>
              <label htmlFor="mr-custom-name" className="mb-1 block text-sm font-medium">
                Custom item name
              </label>
              <input
                id="mr-custom-name"
                value={customName}
                maxLength={MAX_CUSTOM_NAME}
                required
                onChange={(e) => changeSelection({ customName: e.target.value })}
                className="w-full max-w-sm rounded-md border bg-white px-3 py-2 text-sm"
                style={border}
              />
            </div>
          )}

          {isBranded && (
            <section aria-labelledby="mr-products-heading" className="space-y-4">
              <h2 id="mr-products-heading" className="text-sm font-medium">
                Choose a product
              </h2>
              {products.length === 0 ? (
                <div className="rounded-xl border border-dashed p-5 text-sm" style={border}>
                  <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                    No branded products are available at the moment.
                  </p>
                  <p className="mt-1 text-slate-600">You can still ask for something specific as a custom request.</p>
                  <button
                    type="button"
                    onClick={() => changeSelection({ itemKey: CUSTOM_KEY })}
                    className="mt-3 rounded-md border bg-white px-3 py-1.5 text-sm font-medium"
                    style={border}
                  >
                    Use Other / Custom Request
                  </button>
                </div>
              ) : (
                <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-label="Branded products">
                  {products.map((p) => (
                    <li key={p.id}>
                      <ProductCard
                        product={p}
                        selected={p.id === productId}
                        onSelect={() => changeSelection({ productId: p.id })}
                      />
                    </li>
                  ))}
                </ul>
              )}
              {selectedProduct && (
                <div className="rounded-xl border bg-white p-4" style={border}>
                  <ProductDetail
                    product={selectedProduct}
                    size={option.size}
                    colour={option.colour}
                    onChange={(next) => changeSelection({ option: next })}
                  />
                  {!isRequestable(selectedProduct) && (
                    <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
                      <span className="text-slate-700">Need something like this? Describe it as a custom request.</span>
                      <button
                        type="button"
                        onClick={() => changeSelection({ itemKey: CUSTOM_KEY })}
                        className="rounded-md border bg-white px-3 py-1.5 font-medium"
                        style={border}
                      >
                        Use Other / Custom Request
                      </button>
                    </div>
                  )}
                </div>
              )}
              {selectedProduct && isRequestable(selectedProduct) && (
                <div>
                  <label htmlFor="mr-artwork" className="mb-1 block text-sm font-medium">
                    Branding artwork (optional)
                  </label>
                  <p id="mr-artwork-hint" className="mb-1 text-xs text-slate-500">
                    Your logo or design as PNG, JPEG or PDF
                    {catalogue.artwork_max_bytes ? `, up to ${formatFileSize(catalogue.artwork_max_bytes)}` : ""}. Only
                    Dijital Team can see it.
                  </p>
                  {artwork ? (
                    <p className="flex flex-wrap items-center gap-3 text-sm">
                      <span>
                        {artwork.name} ({formatFileSize(artwork.size)})
                      </span>
                      <button type="button" onClick={removeArtwork} className="text-red-700 underline-offset-2 hover:underline">
                        Remove
                      </button>
                    </p>
                  ) : (
                    <input
                      id="mr-artwork"
                      type="file"
                      accept=".png,.jpg,.jpeg,.pdf,image/png,image/jpeg,application/pdf"
                      disabled={readOnly || artworkBusy}
                      aria-describedby="mr-artwork-hint"
                      onChange={(e) => {
                        void uploadArtwork(e.target.files?.[0]);
                        e.target.value = "";
                      }}
                      className="block text-sm"
                    />
                  )}
                  {artworkBusy && <p className="mt-1 text-xs text-slate-500">Uploading…</p>}
                  {readOnly && <p className="mt-1 text-xs text-slate-500">Artwork can&apos;t be uploaded in preview.</p>}
                  {artworkError && (
                    <p role="alert" className="mt-1 text-sm text-red-700">
                      {artworkError}
                    </p>
                  )}
                </div>
              )}
            </section>
          )}

          {detailFields.length > 0 && (
            <fieldset className="space-y-3 rounded-xl border p-4" style={border}>
              <legend className="px-1 text-sm font-medium">
                {items.find((i) => i.key === itemKey)?.label} details (optional)
              </legend>
              {detailFields.map((f) => {
                const meta = DETAIL_META[f];
                const id = `mr-detail-${f}`;
                const value = details[f] ?? "";
                const set = (v: string) => setDetails((d) => ({ ...d, [f]: v }));
                return (
                  <div key={f}>
                    <label htmlFor={id} className="mb-1 block text-sm font-medium">
                      {meta.label}
                    </label>
                    {meta.hint && <p className="mb-1 text-xs text-slate-500">{meta.hint}</p>}
                    {f === "size" ? (
                      <select id={id} value={value} onChange={(e) => set(e.target.value)} className="rounded-md border bg-white px-3 py-2 text-sm" style={border}>
                        <option value="">Not specified</option>
                        {TSHIRT_SIZES.map((s) => (
                          <option key={s} value={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                    ) : f === "message" || f === "design" ? (
                      <textarea id={id} value={value} maxLength={meta.max} rows={2} onChange={(e) => set(e.target.value)} className="w-full rounded-md border bg-white px-3 py-2 text-sm" style={border} />
                    ) : f === "delivery_date" ? (
                      <input id={id} type="date" min={today()} value={value} onChange={(e) => set(e.target.value)} className="rounded-md border bg-white px-3 py-2 text-sm" style={border} />
                    ) : f === "value" ? (
                      <input id={id} type="number" inputMode="decimal" min={0.01} step={0.01} value={value} onChange={(e) => set(e.target.value)} className="w-40 rounded-md border bg-white px-3 py-2 text-sm" style={border} />
                    ) : (
                      <input id={id} value={value} maxLength={meta.max} onChange={(e) => set(e.target.value)} className="w-full max-w-sm rounded-md border bg-white px-3 py-2 text-sm" style={border} />
                    )}
                  </div>
                );
              })}
            </fieldset>
          )}

          <div>
            <label htmlFor="mr-quantity" className="mb-1 block text-sm font-medium">
              Quantity
            </label>
            <input
              id="mr-quantity"
              type="number"
              inputMode="numeric"
              min={1}
              max={MAX_QUANTITY}
              step={1}
              value={quantity}
              onChange={(e) => changeSelection({ quantity: e.target.value })}
              className="w-32 rounded-md border bg-white px-3 py-2 text-sm"
              style={border}
            />
          </div>

          <div>
            <label htmlFor="mr-comment" className="mb-1 block text-sm font-medium">
              {isCustom ? "Request description" : "Special requirements (optional)"}
            </label>
            <p id="mr-comment-hint" className="mb-1 text-xs text-slate-500">
              {isCustom
                ? "Describe what you need - for example quantity breakdown, sizes, colours, logo or delivery date."
                : "Anything else Dijital Team should know - for example a size breakdown or delivery instructions."}
            </p>
            <textarea
              id="mr-comment"
              value={comment}
              maxLength={MAX_COMMENT}
              rows={3}
              onChange={(e) => setComment(e.target.value)}
              className="w-full rounded-md border bg-white px-3 py-2 text-sm"
              style={border}
              required={isCustom}
              aria-describedby="mr-comment-hint mr-comment-count"
            />
            <p id="mr-comment-count" className="mt-1 text-xs text-slate-500">
              {comment.length}/{MAX_COMMENT}
            </p>
          </div>

          {isBranded && selectedProduct && (
            <section aria-label="Request summary" className="rounded-xl border bg-slate-50 p-4 text-sm" style={border}>
              <h2 className="mb-2 font-medium">Review your request</h2>
              <dl className="grid grid-cols-[auto,1fr] gap-x-4 gap-y-1">
                <dt className="text-slate-500">Product</dt>
                <dd>{selectedProduct.name}</dd>
                <dt className="text-slate-500">Option</dt>
                <dd>
                  {selectedVariant
                    ? [selectedVariant.size, selectedVariant.colour].filter(Boolean).join(" / ") || "Standard"
                    : "Not chosen yet"}
                </dd>
                <dt className="text-slate-500">Quantity</dt>
                <dd>{quantity || "-"}</dd>
                {selectedClientName && (
                  <>
                    <dt className="text-slate-500">Client</dt>
                    <dd>{selectedClientName}</dd>
                  </>
                )}
                <dt className="text-slate-500">Artwork</dt>
                <dd>{artwork ? artwork.name : "None"}</dd>
              </dl>
            </section>
          )}

          {catalogue.ticket_mode === "null" && (
            <p className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700">
              HubSpot submission is disabled in this environment. Requests are recorded but no ticket is created.
            </p>
          )}

          {(formError || outcome?.kind === "error") && (
            <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
              <p>{formError ?? (outcome?.kind === "error" ? outcome.message : "")}</p>
            </div>
          )}

          <button
            type="submit"
            disabled={submitting || readOnly}
            className="rounded-md px-5 py-2 text-sm font-medium text-white disabled:opacity-60"
            style={{ background: "var(--dt-brand-orange)" }}
          >
            {submitting ? "Submitting…" : outcome?.kind === "error" && outcome.retryable ? "Try again" : "Submit request"}
          </button>
        </form>
      )}
    </div>
  );
}
