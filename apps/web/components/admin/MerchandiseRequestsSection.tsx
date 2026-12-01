"use client";

import { HelpLink } from "@/components/help/HelpLink";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { MerchandiseRequestView } from "@/components/services/MerchandiseRequestView";
import { formatDate } from "@/components/services/servicesShared";
import { MerchandiseItemImage } from "@/components/ui/MerchandiseItemImage";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { SkeletonTableRows } from "@/components/ui/Skeleton";
import {
  api,
  ApiError,
  type AdminMerchandiseRequest,
  type AdminMerchandiseRequestDetailOut,
  type AdminMerchandiseRequestListItem,
  type AuthHeaders,
  type DirectoryOwnerMatch,
  type HubSpotCheck,
  type HubSpotCheckItem,
  type MerchandiseStatus,
  type NotificationEventSummaryOut,
  type StageTransitionOut,
} from "@/lib/api";
import { DirectoryOwnerCombobox, DirectoryRecipientCombobox } from "@/components/admin/DirectoryCombobox";
import type { DirectoryRecipient } from "@/lib/api";
import { useUrlSubtab } from "@/lib/useUrlSubtab";

const MERCHANDISE_SUBTABS = ["requests", "settings"] as const;

const PAGE_SIZE = 25;
const STATUSES: { value: "" | MerchandiseStatus; label: string }[] = [
  { value: "", label: "All statuses" },
  { value: "UNCERTAIN", label: "Needs confirmation" },
  { value: "SUBMITTED", label: "Submitted to HubSpot" },
  { value: "RECORDED_ONLY", label: "Recorded only (HubSpot off)" },
  { value: "FAILED", label: "Failed" },
  { value: "PENDING", label: "In progress" },
];
const STATUS_STYLE: Record<MerchandiseStatus, string> = {
  SUBMITTED: "bg-green-100 text-green-900",
  RECORDED_ONLY: "bg-slate-100 text-slate-700",
  UNCERTAIN: "bg-amber-100 text-amber-900",
  FAILED: "bg-red-100 text-red-800",
  PENDING: "bg-blue-100 text-blue-900",
};

const STAGE_STYLE: Record<string, string> = {
  New: "bg-blue-100 text-blue-800",
  "In Progress": "bg-yellow-100 text-yellow-900",
  "Waiting on Client": "bg-orange-100 text-orange-900",
  Ordered: "bg-teal-100 text-teal-800",
  Completed: "bg-green-100 text-green-800",
};

function MerchandiseRequestCard({
  r,
  viewAsActive,
  busyId,
  onAction,
  onViewDetail,
  border,
  highlighted = false,
}: {
  r: AdminMerchandiseRequestListItem;
  viewAsActive: boolean;
  busyId: string | null;
  onAction: (action: "reconcile" | "resolve", id: string, mode?: "link" | "release") => void;
  onViewDetail: (id: string) => void;
  border: { borderColor: string };
  highlighted?: boolean;
}) {
  const busy = busyId === r.id;
  const statusLabel = STATUSES.find((s) => s.value === r.status)?.label ?? r.status;
  const stageLabel = r.fulfilment_stage_name;
  const productTitle = r.product_snapshot?.product_name
    ? `${r.product_snapshot.product_name}${r.product_snapshot.variant_label ? ` — ${r.product_snapshot.variant_label}` : ""}`
    : r.item_label + (r.custom_item_name ? `: ${r.custom_item_name}` : "");

  return (
    <li
      id={`merch-req-${r.id}`}
      className={`rounded-xl border bg-white overflow-hidden${highlighted ? " ring-2 ring-orange-400" : ""}`}
      style={border}
    >
      <div className="flex gap-3 p-3">
        {/* Thumbnail — image endpoint requires auth; use AuthenticatedImage not <img> */}
        <div className="shrink-0">
          <MerchandiseItemImage
            itemKey={r.item_key}
            thumbnailUrl={r.thumbnail_url}
            className="h-14 w-14 rounded-lg"
          />
        </div>

        {/* Main info */}
        <div className="min-w-0 flex-1 text-sm">
          <p className="font-semibold truncate" style={{ color: "var(--dt-text-primary)" }}>
            {productTitle}
          </p>
          <p className="text-slate-600 truncate">
            {r.client_name} · Qty {r.quantity ?? 1}
          </p>
          <p className="text-slate-500 text-xs mt-0.5">
            <span className="font-mono">{r.reference}</span>
          </p>
          <p className="text-slate-400 text-xs">
            {r.requester_name} · {formatDate(r.created_at)}
          </p>
        </div>

        {/* Status / actions */}
        <div className="shrink-0 flex flex-col items-end gap-1.5 text-xs">
          {stageLabel ? (
            <span className={`rounded-full px-2 py-0.5 font-medium ${STAGE_STYLE[stageLabel] ?? "bg-slate-100 text-slate-700"}`}>
              {stageLabel}
            </span>
          ) : (
            <span className={`rounded-full px-2 py-0.5 font-medium ${STATUS_STYLE[r.status as MerchandiseStatus] ?? "bg-slate-100 text-slate-600"}`}>
              {statusLabel}
            </span>
          )}
          {stageLabel && (
            <span className={`rounded-full px-2 py-0.5 ${STATUS_STYLE[r.status as MerchandiseStatus] ?? "bg-slate-100 text-slate-500"} opacity-75`}>
              {statusLabel}
            </span>
          )}
          {r.hubspot_ticket_url && (
            <a
              href={r.hubspot_ticket_url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-xs text-blue-600 underline-offset-2 hover:underline"
            >
              HubSpot ↗
            </a>
          )}
          <button
            type="button"
            onClick={() => onViewDetail(r.id)}
            className="text-xs text-slate-500 hover:text-slate-800 underline-offset-2 hover:underline"
          >
            Details →
          </button>
        </div>
      </div>

      {/* UNCERTAIN resolution panel */}
      {r.status === "UNCERTAIN" && (
        <div className="border-t px-3 pb-3 pt-2.5 flex flex-wrap gap-2" style={border}>
          <button
            type="button"
            disabled={viewAsActive || busy}
            onClick={() => onAction("reconcile", r.id)}
            className="rounded-md border px-2.5 py-1 text-xs disabled:opacity-60"
            style={border}
          >
            {busy ? "Checking…" : "Check HubSpot again"}
          </button>
          <button
            type="button"
            disabled={viewAsActive || busy}
            onClick={() => onAction("resolve", r.id, "link")}
            className="rounded-md border px-2.5 py-1 text-xs disabled:opacity-60"
            style={border}
          >
            Link a ticket
          </button>
          <button
            type="button"
            disabled={viewAsActive || busy}
            onClick={() => onAction("resolve", r.id, "release")}
            className="rounded-md border border-red-200 px-2.5 py-1 text-xs text-red-800 disabled:opacity-60"
          >
            No ticket — allow retry
          </button>
        </div>
      )}
    </li>
  );
}

function ResolutionPanel({
  resolvingItem: r,
  mode,
  busy,
  note,
  ticketId,
  onNoteChange,
  onTicketIdChange,
  onConfirm,
  onCancel,
  border,
}: {
  resolvingItem: AdminMerchandiseRequestListItem;
  mode: "release" | "link";
  busy: boolean;
  note: string;
  ticketId: string;
  onNoteChange: (v: string) => void;
  onTicketIdChange: (v: string) => void;
  onConfirm: (id: string, mode: "release" | "link", ticketId: string, note: string) => void;
  onCancel: () => void;
  border: { borderColor: string };
}) {
  return (
    <div className="rounded-xl border p-4" style={border}>
      <p className="text-sm font-medium mb-3" style={{ color: "var(--dt-text-primary)" }}>
        {mode === "release" ? `Release ${r.reference} for retry` : `Link a HubSpot ticket to ${r.reference}`}
      </p>
      <div className="grid gap-2 sm:max-w-lg">
        {mode === "link" && (
          <>
            <label htmlFor={`ticket-${r.id}`} className="text-sm font-medium">HubSpot ticket id</label>
            <input
              id={`ticket-${r.id}`}
              inputMode="numeric"
              value={ticketId}
              onChange={(e) => onTicketIdChange(e.target.value.replace(/\D/g, ""))}
              className="rounded-md border px-3 py-1.5 text-sm"
              style={border}
            />
          </>
        )}
        <label htmlFor={`note-${r.id}`} className="text-sm font-medium">
          {mode === "release" ? "How did you confirm no ticket exists?" : "Note"}
        </label>
        <input
          id={`note-${r.id}`}
          value={note}
          maxLength={300}
          onChange={(e) => onNoteChange(e.target.value)}
          className="rounded-md border px-3 py-1.5 text-sm"
          style={border}
        />
        <div className="flex gap-2">
          <button
            type="button"
            disabled={busy || note.trim().length < 3 || (mode === "link" && !ticketId)}
            onClick={() => onConfirm(r.id, mode, ticketId, note)}
            className="rounded-md px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
            style={{ background: "var(--dt-brand-orange)" }}
          >
            Confirm
          </button>
          <button type="button" onClick={onCancel} className="rounded-md border px-3 py-1.5 text-sm" style={border}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}

const NOTIF_STATUS_STYLE: Record<string, string> = {
  sent: "bg-green-100 text-green-900",
  simulated: "bg-slate-100 text-slate-700",
  skipped: "bg-yellow-100 text-yellow-900",
  failed: "bg-red-100 text-red-800",
  retry: "bg-orange-100 text-orange-900",
  processing: "bg-blue-100 text-blue-900",
  pending: "bg-gray-100 text-gray-700",
  uncertain: "bg-purple-100 text-purple-800",
};

function MerchandiseDetailDrawer({
  id,
  headers,
  onClose,
  border,
}: {
  id: string;
  headers: AuthHeaders;
  onClose: () => void;
  border: { borderColor: string };
}) {
  const [detail, setDetail] = useState<AdminMerchandiseRequestDetailOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    api
      .getAdminMerchandiseRequestDetail(headers, id)
      .then((d) => {
        setDetail(d);
        setLoading(false);
      })
      .catch((e) => {
        setError(e instanceof ApiError ? e.message : "Could not load request details.");
        setLoading(false);
      });
  }, [id, headers]);

  const snap = detail?.product_snapshot;
  const transitions: StageTransitionOut[] = detail?.stage_transitions ?? [];
  const notifEvents: NotificationEventSummaryOut[] = detail?.notification_events ?? [];

  return (
    <div className="rounded-xl border bg-white mt-2" style={border}>
      <div className="flex items-center justify-between px-4 py-3 border-b" style={border}>
        <h3 className="font-semibold text-sm" style={{ color: "var(--dt-text-primary)" }}>
          Request Details{detail ? ` — ${detail.reference}` : ""}
        </h3>
        <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-700 text-lg leading-none px-1">
          ✕
        </button>
      </div>

      {loading ? (
        <div className="p-4 text-sm text-slate-500">Loading…</div>
      ) : error ? (
        <div className="p-4 text-sm text-red-700">{error}</div>
      ) : detail ? (
        <div className="p-4 space-y-4 text-sm">
          {/* Product info */}
          <section>
            <h4 className="font-medium text-xs uppercase text-slate-500 mb-2">Product</h4>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
              <dt className="text-slate-500">Item type</dt>
              <dd className="font-medium">{detail.item_label}{detail.custom_item_name ? `: ${detail.custom_item_name}` : ""}</dd>
              {snap?.product_name && (
                <>
                  <dt className="text-slate-500">Product</dt>
                  <dd>{snap.product_name}</dd>
                </>
              )}
              {snap?.variant_label && (
                <>
                  <dt className="text-slate-500">Variant</dt>
                  <dd>{snap.variant_label}</dd>
                </>
              )}
              {snap?.size && (
                <>
                  <dt className="text-slate-500">Size</dt>
                  <dd>{snap.size}</dd>
                </>
              )}
              {snap?.colour && (
                <>
                  <dt className="text-slate-500">Colour</dt>
                  <dd>{snap.colour}</dd>
                </>
              )}
              {(snap?.product_sku || snap?.variant_sku) && (
                <>
                  <dt className="text-slate-500">SKU</dt>
                  <dd className="font-mono text-xs">{snap.variant_sku ?? snap.product_sku}</dd>
                </>
              )}
              {snap?.measurements_cm && Object.keys(snap.measurements_cm).length > 0 && (
                <>
                  <dt className="text-slate-500">Measurements</dt>
                  <dd>{Object.entries(snap.measurements_cm).map(([k, v]) => `${k}: ${v}cm`).join(", ")}</dd>
                </>
              )}
              <dt className="text-slate-500">Quantity</dt>
              <dd>{detail.quantity ?? 1}</dd>
              {detail.comment && (
                <>
                  <dt className="text-slate-500">Special req.</dt>
                  <dd className="whitespace-pre-wrap">{detail.comment}</dd>
                </>
              )}
            </dl>
          </section>

          {/* Artwork */}
          {detail.artwork && (
            <section>
              <h4 className="font-medium text-xs uppercase text-slate-500 mb-2">Artwork</h4>
              <div className="flex items-center gap-3">
                <span className="text-slate-700 text-xs font-mono">{detail.artwork.original_filename}</span>
                <span className="text-slate-400 text-xs">({(detail.artwork.size_bytes / 1024).toFixed(0)} KB)</span>
              </div>
            </section>
          )}

          {/* Requester */}
          <section>
            <h4 className="font-medium text-xs uppercase text-slate-500 mb-2">Requester</h4>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
              <dt className="text-slate-500">Name</dt>
              <dd>{detail.requester_name}</dd>
              <dt className="text-slate-500">Email</dt>
              <dd>{detail.requester_email}</dd>
              <dt className="text-slate-500">Client</dt>
              <dd>{detail.client_name}</dd>
              <dt className="text-slate-500">Submitted</dt>
              <dd>{formatDate(detail.submitted_at ?? detail.created_at)}</dd>
            </dl>
          </section>

          {/* Fulfilment stage history */}
          <section>
            <h4 className="font-medium text-xs uppercase text-slate-500 mb-2">
              Stage History {transitions.length > 0 ? `(${transitions.length})` : ""}
            </h4>
            {transitions.length === 0 ? (
              <p className="text-slate-400 text-xs">No stage transitions recorded yet.</p>
            ) : (
              <ol className="space-y-1.5">
                {transitions.map((t) => (
                  <li key={t.id} className="flex items-start gap-2 text-xs">
                    <span className="mt-0.5 h-2 w-2 rounded-full bg-orange-400 shrink-0" />
                    <div>
                      <span className="font-medium">{t.to_stage_name ?? t.to_stage}</span>
                      {t.from_stage && (
                        <span className="text-slate-400"> from {t.from_stage}</span>
                      )}
                      <span className="text-slate-400 ml-1">· {formatDate(t.observed_at)}</span>
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </section>

          {/* Notification history */}
          <section>
            <h4 className="font-medium text-xs uppercase text-slate-500 mb-2">
              Notifications {notifEvents.length > 0 ? `(${notifEvents.length})` : ""}
            </h4>
            {notifEvents.length === 0 ? (
              <p className="text-slate-400 text-xs">No notification events.</p>
            ) : (
              <ol className="space-y-1.5">
                {notifEvents.map((n) => (
                  <li key={n.id} className="flex items-center gap-2 text-xs flex-wrap">
                    <span
                      className={`rounded-full px-2 py-0.5 font-medium ${NOTIF_STATUS_STYLE[n.status] ?? "bg-slate-100 text-slate-600"}`}
                    >
                      {n.status}
                    </span>
                    <span className="text-slate-600">{n.event_type.replace(/_/g, " ")}</span>
                    {n.sent_at && <span className="text-slate-400">· {formatDate(n.sent_at)}</span>}
                    {n.recipient_count != null && (
                      <span className="text-slate-400">· {n.recipient_count} recipient{n.recipient_count !== 1 ? "s" : ""}</span>
                    )}
                    {n.attempts > 1 && (
                      <span className="text-slate-400">· {n.attempts} attempts</span>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      ) : null}
    </div>
  );
}

/**
 * Management → Merchandise Requests (merchandise_requests.view). A read-only
 * log plus the reconciliation tools for requests whose HubSpot outcome is
 * unknown (UNCERTAIN): search HubSpot again, link a ticket found manually, or -
 * after confirming in HubSpot that none exists - release it for the requester
 * to retry. Writes are disabled during View-As (the API refuses them too).
 */
export function MerchandiseRequestsSection({
  headers,
  active,
  viewAsActive,
  initialOpenRequestId,
}: {
  headers: AuthHeaders;
  active: boolean;
  viewAsActive: boolean;
  initialOpenRequestId?: string;
}) {
  const [adminTab, setAdminTab] = useUrlSubtab("merchtab", MERCHANDISE_SUBTABS, "requests");
  const [statusFilter, setStatusFilter] = useState<"" | MerchandiseStatus>("");
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<AdminMerchandiseRequestListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [resolving, setResolving] = useState<{ id: string; mode: "release" | "link" } | null>(null);
  const [note, setNote] = useState("");
  const [ticketId, setTicketId] = useState("");
  const [selectedDetailId, setSelectedDetailId] = useState<string | null>(null);
  const [showPreview, setShowPreview] = useState(false);
  const generation = useRef(0);

  const load = useCallback(async () => {
    if (!headers) return;
    const mine = ++generation.current;
    setLoading(true);
    setLoadError(null);
    try {
      const res = await api.listAdminMerchandiseRequestsEnriched(headers, {
        status: statusFilter || undefined,
        page,
        pageSize: PAGE_SIZE,
      });
      if (mine !== generation.current) return;
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      if (mine === generation.current) {
        setLoadError(err instanceof ApiError ? err.message : "The request log could not be loaded.");
      }
    } finally {
      if (mine === generation.current) setLoading(false);
    }
  }, [headers, statusFilter, page]);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  useEffect(() => {
    if (!initialOpenRequestId || loading) return;
    setSelectedDetailId(initialOpenRequestId);
    if (items.length === 0) return;
    const el = document.getElementById(`merch-req-${initialOpenRequestId}`);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [initialOpenRequestId, loading, items]);

  async function run(id: string, action: () => Promise<AdminMerchandiseRequest>, done: (r: AdminMerchandiseRequest) => string) {
    setBusyId(id);
    setNotice(null);
    try {
      const r = await action();
      setNotice({ kind: "ok", text: done(r) });
      setResolving(null);
      setNote("");
      setTicketId("");
      await load();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof ApiError ? err.message : "The action failed." });
    } finally {
      setBusyId(null);
    }
  }

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const border = { borderColor: "var(--dt-border-base)" };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Merchandise Requests
        </h2>
      </div>

      <div className="flex gap-1 border-b" style={{ borderColor: "var(--dt-border-base)" }}>
        {(["requests", "settings"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setAdminTab(t)}
            className={`px-4 py-2 text-sm font-medium capitalize -mb-px border-b-2 transition-colors ${
              adminTab === t
                ? "border-orange-500 text-orange-700"
                : "border-transparent text-slate-500 hover:text-slate-700"
            }`}
          >
            {t === "requests" ? "Requests" : "Settings"}
          </button>
        ))}
      </div>

      {adminTab === "settings" && (
        <MerchandiseSettingsTab headers={headers} viewAsActive={viewAsActive} />
      )}

      {adminTab === "requests" && (
      <>
      <HubSpotCheckPanel headers={headers} />

      <div>
        <button
          type="button"
          aria-expanded={showPreview}
          onClick={() => setShowPreview((v) => !v)}
          className="rounded-md border px-3 py-1.5 text-sm"
          style={border}
        >
          {showPreview ? "Hide customer form preview" : "Preview customer form"}
        </button>
        {showPreview && (
          <div className="mt-3 rounded-xl border bg-slate-50" style={border}>
            <MerchandiseRequestView preview />
          </div>
        )}
      </div>

      {notice && (
        <p
          role={notice.kind === "error" ? "alert" : "status"}
          className={`rounded-md border px-3 py-2 text-sm ${notice.kind === "error" ? "border-red-200 bg-red-50 text-red-800" : "border-green-200 bg-green-50 text-green-900"}`}
        >
          {notice.text}
        </p>
      )}

      <select
        aria-label="Filter by status"
        value={statusFilter}
        onChange={(e) => {
          setStatusFilter(e.target.value as "" | MerchandiseStatus);
          setPage(1);
        }}
        className="rounded-md border bg-white px-3 py-2 text-sm"
        style={border}
      >
        {STATUSES.map((s) => (
          <option key={s.value} value={s.value}>
            {s.label}
          </option>
        ))}
      </select>

      {loadError ? (
        <ErrorState message={loadError} onRetry={() => void load()} />
      ) : loading && items.length === 0 ? (
        <table className="w-full"><tbody><SkeletonTableRows columns={5} rows={3} /></tbody></table>
      ) : items.length === 0 ? (
        <EmptyState title="No merchandise requests found." />
      ) : (
        <>
          <ul className="space-y-2" aria-label="Merchandise requests" aria-busy={loading}>
            {items.map((r) => (
              <Fragment key={r.id}>
                <MerchandiseRequestCard
                  r={r}
                  viewAsActive={viewAsActive}
                  busyId={busyId}
                  highlighted={r.id === initialOpenRequestId}
                  onViewDetail={(id) => setSelectedDetailId((prev) => (prev === id ? null : id))}
                  onAction={(action, id, mode) => {
                    if (action === "reconcile") {
                      void run(
                        id,
                        () => api.reconcileMerchandiseRequest(headers, id),
                        (x) => x.status === "SUBMITTED"
                          ? `${x.reference}: ticket ${x.hubspot_ticket_id} found.`
                          : `${x.reference}: no ticket found yet - HubSpot search can lag; check HubSpot directly before releasing.`,
                      );
                    } else {
                      setResolving({ id, mode: mode! });
                    }
                  }}
                  border={border}
                />
                {selectedDetailId === r.id && (
                  <MerchandiseDetailDrawer
                    id={r.id}
                    headers={headers}
                    onClose={() => setSelectedDetailId(null)}
                    border={border}
                  />
                )}
              </Fragment>
            ))}
          </ul>

          {resolving && items.some((x) => x.id === resolving.id) && (
            <ResolutionPanel
              resolvingItem={items.find((x) => x.id === resolving.id)!}
              mode={resolving.mode}
              busy={busyId === resolving.id}
              note={note}
              ticketId={ticketId}
              onNoteChange={setNote}
              onTicketIdChange={setTicketId}
              onConfirm={(rid, mode, tid, n) =>
                void run(
                  rid,
                  () => mode === "release"
                    ? api.releaseMerchandiseRequest(headers, rid, n)
                    : api.linkMerchandiseTicket(headers, rid, tid, n),
                  (x) => mode === "release"
                    ? `${x.reference} released - the requester can submit again.`
                    : `${x.reference} linked to ticket ${x.hubspot_ticket_id}.`,
                )
              }
              onCancel={() => setResolving(null)}
              border={border}
            />
          )}
        </>
      )}

      {pages > 1 && (
        <nav aria-label="Pagination" className="flex items-center justify-between text-sm">
          <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="rounded-md border px-3 py-1.5 disabled:opacity-50" style={border}>Previous</button>
          <span>Page {page} of {pages} · {total} requests</span>
          <button type="button" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} className="rounded-md border px-3 py-1.5 disabled:opacity-50" style={border}>Next</button>
        </nav>
      )}

      {/* Detail drawer for cross-page deep-links: shown when ID is set but not on current page */}
      {selectedDetailId && !items.some((x) => x.id === selectedDetailId) && (
        <MerchandiseDetailDrawer
          id={selectedDetailId}
          headers={headers}
          onClose={() => setSelectedDetailId(null)}
          border={border}
        />
      )}
      </>
      )}
    </div>
  );
}

const CHECK_LABELS: Record<string, string> = {
  credential: "Credential",
  portal: "HubSpot account",
  pipeline: "Ticket pipeline",
  stage: "Initial stage",
  owner: "Default owner",
  reference_property: "Reference property",
};

const CHECK_STATUS: Record<HubSpotCheckItem["status"], { text: string; cls: string }> = {
  PASS: { text: "Pass", cls: "bg-green-100 text-green-900" },
  WARN: { text: "Needs attention", cls: "bg-amber-100 text-amber-900" },
  FAIL: { text: "Fail", cls: "bg-red-100 text-red-800" },
  NOT_CONFIGURED: { text: "Not configured", cls: "bg-slate-200 text-slate-700" },
};

/**
 * v2.21.0: read-only check of this environment's HubSpot setup using the
 * API's own credential. Never creates anything in HubSpot - it only reads
 * the account, pipeline, stage, owner and reference property.
 */
function HubSpotCheckPanel({ headers }: { headers: AuthHeaders }) {
  const [result, setResult] = useState<HubSpotCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const border = { borderColor: "var(--dt-border-base)" };

  async function runCheck() {
    setChecking(true);
    setError(null);
    try {
      setResult(await api.checkHubSpotSetup(headers));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The HubSpot check could not be run.");
    } finally {
      setChecking(false);
    }
  }

  return (
    <section aria-labelledby="hubspot-check-title" className="rounded-xl border p-4" style={border}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="hubspot-check-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            HubSpot setup
          </h3>
          <p className="mt-0.5 text-sm text-slate-500">
            Read-only check of the HubSpot account, ticket pipeline, stage and reference property. Nothing is created.
          </p>
          <HelpLink article="merchandise-admin-requests" about="Confirming a HubSpot result" />
        </div>
        <button
          type="button"
          onClick={() => void runCheck()}
          disabled={checking}
          className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60"
          style={border}
        >
          {checking ? "Checking…" : "Check HubSpot setup"}
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
          {error}
        </p>
      )}
      {result && (
        <div className="mt-3" role="status">
          <p className="text-sm text-slate-600">
            Ticket creation:{" "}
            <span className="font-medium">
              {result.transport === "hubspot" ? "on" : "off (requests are recorded only)"}
            </span>
            {result.test_tickets ? " · tickets marked as tests" : ""}
            {" · "}Contact/Company linking: {result.link_records ? "on" : "off"}
            {result.live_requesters > 0
              ? ` · live tickets limited to ${result.live_requesters} named requester${result.live_requesters === 1 ? "" : "s"}`
              : ""}
          </p>
          <p className={`mt-1 text-sm font-medium ${result.ready ? "text-green-800" : "text-amber-900"}`}>
            {result.ready
              ? "Ready: every required check passed."
              : "Not ready for live tickets: resolve the items below that are not marked Pass."}
          </p>
          <ul className="mt-2 divide-y divide-gray-200 rounded-lg border" style={border}>
            {result.checks.map((c) => (
              <li key={c.check} className="flex flex-wrap items-start gap-3 px-3 py-2 text-sm">
                <span className={`inline-flex min-w-[7rem] justify-center rounded-full px-2 py-0.5 text-xs font-semibold ${CHECK_STATUS[c.status].cls}`}>
                  {CHECK_STATUS[c.status].text}
                </span>
                <span className="font-medium">{CHECK_LABELS[c.check] ?? c.check}</span>
                <span className="text-slate-600">{c.detail}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

// --------------------------------------------------------------------------
// v2.25.1: Settings tab — HubSpot owner + notification recipients
// --------------------------------------------------------------------------

function MerchandiseSettingsTab({
  headers,
  viewAsActive,
}: {
  headers: AuthHeaders;
  viewAsActive: boolean;
}) {
  return (
    <div className="space-y-6">
      <HubSpotOwnerPanel headers={headers} viewAsActive={viewAsActive} />
      <NotificationRecipientsPanel headers={headers} viewAsActive={viewAsActive} />
    </div>
  );
}

function HubSpotOwnerPanel({
  headers,
  viewAsActive,
}: {
  headers: AuthHeaders;
  viewAsActive: boolean;
}) {
  const border = { borderColor: "var(--dt-border-base)" };
  const [currentOwnerId, setCurrentOwnerId] = useState<string | null>(null);
  const [currentOwnerName, setCurrentOwnerName] = useState<string | null>(null);
  const [source, setSource] = useState<string>("none");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selectedMatch, setSelectedMatch] = useState<DirectoryOwnerMatch | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    setLoading(true);
    api.getHubSpotOwners(headers)
      .then((res) => {
        setCurrentOwnerId(res.current_owner_id ?? null);
        setCurrentOwnerName(res.current_owner_name ?? null);
        setSource(res.source ?? "none");
      })
      .catch(() => setNotice({ kind: "error", text: "Could not load current owner." }))
      .finally(() => setLoading(false));
  }, [headers]);

  function handleOwnerSelect(match: DirectoryOwnerMatch) {
    if (match.hubspot_match_status === "no_match") {
      setNotice({ kind: "error", text: `${match.display_name} does not have a matching active HubSpot owner account.` });
      setSelectedMatch(null);
      return;
    }
    if (match.hubspot_match_status === "inactive") {
      setNotice({ kind: "error", text: `${match.display_name} has a HubSpot account but it is inactive.` });
      setSelectedMatch(null);
      return;
    }
    setSelectedMatch(match);
    setNotice(null);
  }

  async function save() {
    const ownerId = selectedMatch?.hubspot_owner_id ?? null;
    setSaving(true);
    setNotice(null);
    try {
      const res = await api.setHubSpotOwner(headers, ownerId);
      setCurrentOwnerId(res.owner_id ?? null);
      setCurrentOwnerName(res.owner_name ?? null);
      setSource(res.source ?? "db");
      setSelectedMatch(null);
      setNotice({ kind: "ok", text: res.owner_id ? `Owner set to ${res.owner_name ?? res.owner_id}.` : "Owner cleared." });
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof ApiError ? e.message : "Could not save." });
    } finally {
      setSaving(false);
    }
  }

  async function clear() {
    setSaving(true);
    setNotice(null);
    try {
      const res = await api.setHubSpotOwner(headers, null);
      setCurrentOwnerId(null);
      setCurrentOwnerName(null);
      setSource(res.source ?? "db");
      setSelectedMatch(null);
      setNotice({ kind: "ok", text: "Owner cleared — tickets will have no assigned owner." });
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof ApiError ? e.message : "Could not clear." });
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="hubspot-owner-title" className="rounded-xl border p-4" style={border}>
      <h3 id="hubspot-owner-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Default HubSpot ticket owner
      </h3>
      <p className="mt-0.5 text-sm text-slate-500">
        Search the organisation directory to find the person who should own new HubSpot tickets.
        The selected person must have an active HubSpot account.
        HubSpot tickets support one owner — this setting controls the default for all new requests.
      </p>
      {notice && (
        <p role={notice.kind === "error" ? "alert" : "status"} className={`mt-2 rounded-md border px-3 py-2 text-sm ${notice.kind === "error" ? "border-red-200 bg-red-50 text-red-800" : "border-green-200 bg-green-50 text-green-900"}`}>
          {notice.text}
        </p>
      )}
      {loading ? (
        <span className="mt-3 block text-sm text-slate-500">Loading…</span>
      ) : (
        <div className="mt-3 space-y-3">
          {currentOwnerId && (
            <div className="flex items-center gap-2 rounded-md border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-900">
              <span className="font-medium">Current owner:</span>
              <span>{currentOwnerName ?? currentOwnerId}</span>
              <span className="text-xs text-green-700">({source === "env" ? "environment variable" : "configured"})</span>
            </div>
          )}
          {!currentOwnerId && (
            <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">
              No owner configured — tickets will have no assigned owner.
            </div>
          )}
          {selectedMatch && (
            <div className="flex items-center gap-2 rounded-md border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-900">
              <span className="font-medium">Selected:</span>
              <span>{selectedMatch.display_name} ({selectedMatch.email})</span>
              <span className="inline-flex items-center rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-800">HubSpot ✓</span>
              <button type="button" onClick={() => setSelectedMatch(null)} className="text-xs text-blue-700 underline">Cancel</button>
            </div>
          )}
          <DirectoryOwnerCombobox
            headers={headers}
            placeholder="Search directory for ticket owner…"
            disabled={viewAsActive || saving}
            onSelect={handleOwnerSelect}
          />
          <div className="flex gap-2">
            <button
              type="button"
              disabled={viewAsActive || saving || !selectedMatch}
              onClick={() => void save()}
              className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
              style={{ background: "var(--dt-brand-orange)" }}
            >
              {saving ? "Saving…" : "Save owner"}
            </button>
            {currentOwnerId && (
              <button
                type="button"
                disabled={viewAsActive || saving}
                onClick={() => void clear()}
                className="rounded-md border px-4 py-2 text-sm font-medium disabled:opacity-60"
                style={border}
              >
                Clear owner
              </button>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function NotificationRecipientsPanel({
  headers,
  viewAsActive,
}: {
  headers: AuthHeaders;
  viewAsActive: boolean;
}) {
  const border = { borderColor: "var(--dt-border-base)" };
  const [emails, setEmails] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [manualInput, setManualInput] = useState("");
  const [inputErr, setInputErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    setLoading(true);
    api.getNotificationConfig(headers)
      .then((res) => {
        setEmails(res.recipients);
      })
      .catch(() => setNotice({ kind: "error", text: "Could not load notification config." }))
      .finally(() => setLoading(false));
  }, [headers]);

  function addEmail(email: string) {
    const v = email.trim().toLowerCase();
    if (!v) return;
    if (!EMAIL_RE.test(v)) { setInputErr("Invalid email address."); return; }
    if (emails.includes(v)) { setInputErr("Already in the list."); return; }
    if (emails.length >= 10) { setInputErr("Maximum 10 recipients."); return; }
    setEmails((prev) => [...prev, v]);
    setManualInput("");
    setInputErr(null);
  }

  function handleDirectorySelect(recipient: DirectoryRecipient) {
    const email = recipient.email || recipient.upn;
    if (!email) {
      setInputErr("Selected person has no email address.");
      return;
    }
    addEmail(email);
  }

  async function save() {
    setSaving(true);
    setNotice(null);
    try {
      const res = await api.setNotificationConfig(headers, emails);
      setEmails(res.recipients);
      setNotice({ kind: "ok", text: "Notification recipients saved." });
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof ApiError ? e.message : "Could not save." });
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="notif-recipients-title" className="rounded-xl border p-4" style={border}>
      <h3 id="notif-recipients-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Notification recipients
      </h3>
      <p className="mt-0.5 text-sm text-slate-500">
        These addresses receive an internal email for every new merchandise request.
        Search the organisation directory or enter an email address manually.
      </p>
      <HelpLink article="merchandise-settings" about="Notification recipients" />
      {notice && (
        <p role={notice.kind === "error" ? "alert" : "status"} className={`mt-2 rounded-md border px-3 py-2 text-sm ${notice.kind === "error" ? "border-red-200 bg-red-50 text-red-800" : "border-green-200 bg-green-50 text-green-900"}`}>
          {notice.text}
        </p>
      )}
      {loading ? (
        <p className="mt-3 text-sm text-slate-500">Loading…</p>
      ) : (
        <div className="mt-3 space-y-3">
          {emails.length === 0 && (
            <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              ⚠ No recipients configured — notifications will not be sent.
            </p>
          )}
          {emails.length > 0 && (
            <ul className="space-y-1">
              {emails.map((e) => (
                <li key={e} className="flex items-center gap-2 text-sm">
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs">{e}</span>
                  <button
                    type="button"
                    disabled={viewAsActive || saving}
                    onClick={() => setEmails((prev) => prev.filter((x) => x !== e))}
                    className="text-red-600 hover:text-red-800 disabled:opacity-50 text-xs"
                    aria-label={`Remove ${e}`}
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="space-y-2">
            <label className="block text-sm font-medium">Search directory</label>
            <DirectoryRecipientCombobox
              headers={headers}
              placeholder="Search by name, email, or group…"
              disabled={viewAsActive || saving || emails.length >= 10}
              onSelect={handleDirectorySelect}
            />
          </div>
          <div className="flex flex-wrap items-start gap-2">
            <div className="flex flex-col gap-1">
              <label className="text-xs text-slate-500">Or enter manually</label>
              <input
                type="email"
                value={manualInput}
                onChange={(e) => { setManualInput(e.target.value); setInputErr(null); }}
                onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addEmail(manualInput); } }}
                placeholder="e.g. cs@dijitalteam.com"
                disabled={viewAsActive || saving || emails.length >= 10}
                className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60"
                style={border}
              />
              {inputErr && <p className="text-xs text-red-600">{inputErr}</p>}
            </div>
            <button
              type="button"
              onClick={() => addEmail(manualInput)}
              disabled={viewAsActive || saving || !manualInput.trim() || emails.length >= 10}
              className="mt-5 rounded-md border px-3 py-1.5 text-sm disabled:opacity-50"
              style={border}
            >
              Add
            </button>
          </div>
          <button
            type="button"
            disabled={viewAsActive || saving}
            onClick={() => void save()}
            className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            style={{ background: "var(--dt-brand-orange)" }}
          >
            {saving ? "Saving…" : "Save recipients"}
          </button>
        </div>
      )}
    </section>
  );
}
