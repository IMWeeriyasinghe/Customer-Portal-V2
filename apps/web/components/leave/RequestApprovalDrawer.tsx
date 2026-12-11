"use client";

/**
 * Leave -> Recent Requests: approval details drawer (v2.29.0). Shows the
 * request's approval source and approver (as the API filtered them for this
 * viewer) and its chronological history, fetched on open. Read-only.
 */
import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type ApprovalHistoryEvent, type RecentRequestRow } from "@/lib/api";
import { ApprovalHistoryList, ProvenanceDetails } from "./ApprovalProvenance";

export function RequestApprovalDrawer({ row, onClose }: { row: RecentRequestRow; onClose: () => void }) {
  const { headers } = useAuthContext();
  const titleId = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const [events, setEvents] = useState<ApprovalHistoryEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    if (!row.request_id) return;
    let cancelled = false;
    const requestId = row.request_id;
    Promise.resolve()
      .then(() => api.getRequestApprovalHistory(headers, requestId))
      .then((ev) => {
        if (!cancelled) setEvents(ev ?? []);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "History could not be loaded.");
      });
    return () => {
      cancelled = true;
    };
  }, [headers, row.request_id]);

  return createPortal(
    <div className="fixed inset-0 z-50 flex justify-end" style={{ background: "rgba(15, 11, 10, .35)" }}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="flex h-full w-full max-w-md flex-col overflow-y-auto shadow-2xl"
        style={{ background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
      >
        <div className="flex items-start justify-between gap-3 border-b px-5 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <h3 id={titleId} className="text-base font-semibold">
            Leave request: {row.employee_name}
          </h3>
          <button ref={closeRef} type="button" onClick={onClose} aria-label="Close" className="text-xl leading-none">
            ×
          </button>
        </div>
        <div className="space-y-5 px-5 py-4">
          {row.approval ? (
            <ProvenanceDetails approval={row.approval} />
          ) : (
            <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
              No approval decision: this request is {row.status.toLowerCase()}.
            </p>
          )}
          <div>
            <h4 className="mb-2 text-sm font-semibold">History</h4>
            {error ? (
              <p role="alert" className="text-sm" style={{ color: "var(--dt-status-danger-text)" }}>{error}</p>
            ) : events === null ? (
              <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>Loading…</p>
            ) : (
              <ApprovalHistoryList events={events} />
            )}
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
