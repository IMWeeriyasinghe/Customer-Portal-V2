"use client";

/**
 * Header notification list for Team Member Leave Approval (v2.31.0).
 *
 * Two distinct indicators, never merged: the Leave nav badge counts every
 * request still awaiting the user's decision ("5 pending", cleared only by a
 * decision); this bell counts NEW notifications the user has not opened yet
 * ("3 new", cleared by opening a request or "Mark all as read"). Reading
 * never changes a leave request.
 *
 * During View-As the list is the target's, labelled "Preview" and read-only:
 * no mark-read, no actions (the API refuses them too).
 */
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import type { LeaveNotification } from "@/lib/api";
import { formatDateOnly, formatTimestamp } from "@/lib/datetime";
import { useLeaveNotifications } from "@/lib/useLeaveNotifications";

const STATUS_LABEL: Record<string, string> = {
  pending_approval: "Awaiting your approval",
  approved: "Approved",
  rejected: "Rejected",
  cancelled: "Cancelled",
  request_changed: "Changed - see the updated request",
};

function BellIcon() {
  return (
    <svg
      width={20}
      height={20}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8" />
      <path d="M10.3 20a2 2 0 0 0 3.4 0" />
    </svg>
  );
}

function duration(n: LeaveNotification): string {
  const amount = Number.isInteger(n.amount) ? String(n.amount) : n.amount.toFixed(2).replace(/0+$/, "");
  const unit = n.units === "days" ? (n.amount === 1 ? "day" : "days") : n.amount === 1 ? "hour" : "hours";
  return `${amount} ${unit}`;
}

function dates(n: LeaveNotification): string {
  return n.start_date === n.end_date
    ? formatDateOnly(n.start_date)
    : `${formatDateOnly(n.start_date)} – ${formatDateOnly(n.end_date)}`;
}

export function LeaveNotificationsBell() {
  const { data, unread, previewUnread, readOnly, markRead } = useLeaveNotifications();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const router = useRouter();
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    function onPointerDown(e: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
        buttonRef.current?.focus();
      }
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  // Nothing to show: no feature, or (in preview) nothing for the target.
  if (!data.enabled || data.items.length === 0) return null;

  const shownCount = readOnly ? previewUnread : unread;
  const label =
    shownCount > 0
      ? `Leave approval notifications, ${shownCount} new${readOnly ? " (preview)" : ""}`
      : `Leave approval notifications${readOnly ? " (preview)" : ""}`;

  const openItem = (n: LeaveNotification) => {
    setOpen(false);
    if (!readOnly && !n.is_read) void markRead({ ids: [n.id] });
    router.push(n.link);
  };

  return (
    <div className="relative" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        data-testid="leave-notifications-bell"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        aria-label={label}
        onClick={() => setOpen((v) => !v)}
        className="relative rounded-md p-1.5 transition-colors hover:bg-black/5 focus-visible:outline-2"
        style={{ color: "var(--dt-text-secondary)" }}
      >
        <BellIcon />
        {shownCount > 0 && (
          <span
            data-testid="leave-notifications-new-count"
            aria-hidden="true"
            className="absolute -right-1 -top-1 min-w-[1.1rem] rounded-full px-1 text-center text-[10px] font-semibold leading-[1.1rem] ring-2 ring-white"
            style={{ background: "var(--dt-brand-orange)", color: "#fff" }}
          >
            {shownCount > 99 ? "99+" : shownCount}
          </span>
        )}
      </button>

      {open && (
        <div
          id={panelId}
          role="dialog"
          aria-label="Leave approval notifications"
          data-testid="leave-notifications-panel"
          className="fixed inset-x-2 top-16 z-50 overflow-hidden rounded-lg border bg-white shadow-lg sm:absolute sm:inset-x-auto sm:right-0 sm:top-auto sm:mt-2 sm:w-96"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <div
            className="flex items-center justify-between gap-2 border-b px-4 py-3"
            style={{ borderColor: "var(--dt-border-base)" }}
          >
            <div>
              <p className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                Leave approvals
              </p>
              <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                {shownCount > 0 ? `${shownCount} new` : "No new notifications"}
              </p>
            </div>
            {readOnly ? (
              <span
                data-testid="leave-notifications-preview"
                className="rounded-full px-2 py-0.5 text-[11px] font-semibold"
                style={{ background: "var(--dt-status-warning-bg, #FEF3C7)", color: "var(--dt-status-warning-text, #92400E)" }}
              >
                Preview - read only
              </span>
            ) : (
              unread > 0 && (
                <button
                  type="button"
                  onClick={() => void markRead({ all: true })}
                  className="rounded-md px-2 py-1 text-xs font-medium hover:bg-[var(--dt-surface-50)]"
                  style={{ color: "var(--dt-brand-orange)" }}
                >
                  Mark all as read
                </button>
              )
            )}
          </div>
          {data.items.length === 0 ? (
            <p className="px-4 py-6 text-sm" style={{ color: "var(--dt-text-muted)" }}>
              No leave approval notifications yet.
            </p>
          ) : (
            <ul className="max-h-[70vh] divide-y overflow-y-auto sm:max-h-96" style={{ borderColor: "var(--dt-border-base)" }}>
              {data.items.map((n) => (
                <li key={n.id}>
                  <button
                    type="button"
                    data-testid="leave-notification-item"
                    onClick={() => openItem(n)}
                    className="flex w-full flex-col gap-0.5 px-4 py-3 text-left hover:bg-[var(--dt-surface-50)]"
                    style={{ background: n.is_new ? "color-mix(in srgb, var(--dt-brand-orange) 5%, white)" : undefined }}
                  >
                    <span className="flex items-center gap-2">
                      {n.is_new && (
                        <span
                          className="rounded-full px-1.5 py-0.5 text-[10px] font-semibold"
                          style={{ background: "var(--dt-status-danger-bg)", color: "var(--dt-brand-orange)" }}
                        >
                          New
                        </span>
                      )}
                      <span className="truncate text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                        {n.team_member}
                      </span>
                      <span className="ml-auto shrink-0 text-[11px]" style={{ color: "var(--dt-text-muted)" }}>
                        {formatTimestamp(n.created_at)}
                      </span>
                    </span>
                    <span className="text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                      {[n.client_name, n.leave_type].filter(Boolean).join(" · ")}
                    </span>
                    <span className="text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                      {dates(n)} · {duration(n)}
                    </span>
                    <span
                      className="text-xs font-medium"
                      style={{ color: n.state === "awaiting" ? "var(--dt-brand-orange)" : "var(--dt-text-muted)" }}
                    >
                      {STATUS_LABEL[n.status] ?? n.status}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
