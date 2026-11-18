"use client";

import { useEffect, useRef, useState } from "react";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { SkeletonCard } from "@/components/ui/Skeleton";
import { useAuthContext } from "@/lib/AuthContext";
import {
  api,
  ApiError,
  clientServiceClientIds,
  type MerchandiseCatalogue,
  type MerchandiseRequestResult,
} from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { ServicesPageHeader } from "./servicesShared";

const MAX_COMMENT = 2000;
const MAX_QUANTITY = 1000;
const MAX_CUSTOM_NAME = 120;
const CUSTOM_KEY = "other";
const CUSTOM_MIN_DETAILS = 10;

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
export function MerchandiseRequestView() {
  const { headers } = useAuthContext();
  const { me, loading: meLoading } = useMe();
  const eligible = clientServiceClientIds(me, "merchandise").length > 0;

  const [catalogue, setCatalogue] = useState<MerchandiseCatalogue | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [clientId, setClientId] = useState("");
  const [itemKey, setItemKey] = useState("");
  const [comment, setComment] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [customName, setCustomName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const keyRef = useRef<string>(newKey());
  const outcomeRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!eligible || !headers) return;
    let cancelled = false;
    setLoadError(null);
    api
      .getMerchandiseCatalogue(headers)
      .then((c) => {
        if (cancelled) return;
        setCatalogue(c);
        if (c.eligible_clients.length === 1) setClientId(c.eligible_clients[0].id);
      })
      .catch(() => {
        if (!cancelled) setLoadError("The merchandise catalogue could not be loaded.");
      });
    return () => {
      cancelled = true;
    };
  }, [eligible, headers]);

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
        idempotency_key: keyRef.current,
      });
      setOutcome({ kind: result.status === "UNCERTAIN" ? "confirming" : "done", result });
    } catch (err) {
      if (err instanceof ApiError) {
        // 502: HubSpot definitely did not create a ticket -> same key may retry.
        // 409: still in progress (or the key was reused) -> check again.
        // 429: hourly limit. 0: network - outcome unknown, retry is safe (same key).
        const retryable = err.status === 502 || err.status === 409 || err.status === 0;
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
  function changeSelection(next: { clientId?: string; itemKey?: string; quantity?: string; customName?: string }) {
    if (outcome?.kind === "error") {
      keyRef.current = newKey();
      setOutcome(null);
    }
    if (next.clientId !== undefined) setClientId(next.clientId);
    if (next.itemKey !== undefined) setItemKey(next.itemKey);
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
  }

  const readOnly = Boolean(me?.client_services_read_only || catalogue?.read_only);
  const isCustom = itemKey === CUSTOM_KEY;
  const items = catalogue?.items ?? [];
  const clients = catalogue?.eligible_clients ?? [];
  const selectedClientName = clients.find((c) => c.id === clientId)?.name;
  const border = { borderColor: "var(--dt-border-base)" };

  return (
    <div className="mx-auto max-w-[1100px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <ServicesPageHeader
        title="Merchandise Requests"
        intro="Request merchandise for your team. The options below are our most common requests - choose Other / Custom Request for anything else. Dijital Team will be in touch to arrange the details."
        breadcrumb={{ href: "/services", label: "Client Services" }}
      />

      {meLoading && !me ? (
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
                : "Request received"}
          </p>
          <p className="mt-1 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            {outcome.result.message}
          </p>
          <dl className="mt-3 grid grid-cols-[auto,1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-slate-500">Reference</dt>
            <dd className="font-mono">{outcome.result.reference}</dd>
            <dt className="text-slate-500">Item</dt>
            <dd>
              {outcome.result.item_label}
              {outcome.result.custom_item_name ? `: ${outcome.result.custom_item_name}` : ""}
            </dd>
            <dt className="text-slate-500">Quantity</dt>
            <dd>{outcome.result.quantity ?? 1}</dd>
            {selectedClientName && (
              <>
                <dt className="text-slate-500">Client</dt>
                <dd>{selectedClientName}</dd>
              </>
            )}
          </dl>
          <div className="mt-4 flex gap-2">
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
          </div>
        </div>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-5" aria-label="Merchandise request">
          {readOnly && (
            <p
              role="note"
              className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900"
            >
              Preview only - you are viewing as {me?.viewing_as?.target_display_name || "another user"}. Requests can
              only be submitted by the person themselves, so submitting is disabled.
            </p>
          )}
          <fieldset disabled={readOnly} className="space-y-5">
          {clients.length > 1 && (
            <div>
              <label htmlFor="mr-client" className="mb-1 block text-sm font-medium">
                Client
              </label>
              <select
                id="mr-client"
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
              {isCustom ? "Request description" : "Additional details / special requirements (optional)"}
            </label>
            <p id="mr-comment-hint" className="mb-1 text-xs text-slate-500">
              {isCustom
                ? "Describe what you need - for example quantity breakdown, sizes, colours, logo or delivery date."
                : "For example sizes, colours, design or logo notes, voucher or gift value, a message, or a delivery date."}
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

          </fieldset>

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
