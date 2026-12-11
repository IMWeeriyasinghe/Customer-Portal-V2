"use client";

/**
 * Leave request details drawer (v2.30.0) - shared by Leave Approvals (review)
 * and Recent Requests (read-only history).
 *
 * Desktop: a right-hand drawer, 520px wide. Mobile (< 640px): full screen.
 * Five sections: identity, request information, decision (approved /
 * rejected only), activity timeline and - Leave Approvals only - a sticky
 * actions area for pending requests. Keyboard: focus moves into the drawer
 * on open, Tab is trapped inside it, Escape closes (unless busy); callers
 * return focus to the opener.
 */
import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { ApprovalHistoryEvent, ApprovalProvenance } from "@/lib/api";
import { EmployeeAvatar } from "../ui/EmployeeAvatar";
import { ApprovalHistoryList, ProvenanceDetails, SyntheticBadge } from "./ApprovalProvenance";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function DrawerShell({
  titleId,
  onClose,
  busy = false,
  blockEscape = false,
  footer,
  children,
  testId,
}: {
  titleId: string;
  onClose: () => void;
  /** True while a decision is being submitted: close is disabled. */
  busy?: boolean;
  /** True while a nested dialog (confirm) owns Escape. */
  blockEscape?: boolean;
  footer?: ReactNode;
  children: ReactNode;
  testId?: string;
}) {
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const panel = panelRef.current;
    const first = panel?.querySelector<HTMLElement>("[data-drawer-close]");
    first?.focus();
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (blockEscape) return;
      if (e.key === "Escape" && !busy) {
        onClose();
        return;
      }
      if (e.key === "Tab" && panelRef.current) {
        const items = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
          (el) => !el.closest("[hidden]"),
        );
        if (items.length === 0) return;
        const first = items[0];
        const last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, busy, blockEscape]);

  // Portalled to <body>: inside the page's stacking context the sticky
  // app header would otherwise paint over the overlay.
  return createPortal(
    <div
      className="fixed inset-0 z-50 flex justify-end"
      style={{ background: "rgba(15, 11, 10, .35)" }}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !busy) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        data-testid={testId}
        className="flex h-full w-full flex-col shadow-2xl sm:w-[520px] sm:max-w-[calc(100vw-2rem)]"
        style={{ background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
      >
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">{children}</div>
        {footer && (
          <div
            className="border-t px-5 py-4"
            data-testid="drawer-actions"
            style={{
              borderColor: "var(--dt-border-base)",
              background: "var(--dt-surface-white)",
              paddingBottom: "max(1rem, env(safe-area-inset-bottom))",
            }}
          >
            {footer}
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}

export function DrawerSection({ title, children, testId }: { title: string; children: ReactNode; testId?: string }) {
  return (
    <section className="border-t px-5 py-4" style={{ borderColor: "var(--dt-border-base)" }} data-testid={testId} aria-label={title}>
      <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
        {title}
      </h4>
      {children}
    </section>
  );
}

/** (a) Identity: photo (authorised endpoint) or initials, name, client(s), status, synthetic badge. */
export function DrawerIdentity({
  titleId,
  employeeId,
  hasPhoto,
  name,
  clients,
  status,
  synthetic,
  onClose,
  closeDisabled,
}: {
  titleId: string;
  employeeId: string;
  hasPhoto: boolean;
  name: string;
  clients: string[];
  status: ReactNode;
  synthetic?: boolean;
  onClose: () => void;
  closeDisabled?: boolean;
}) {
  return (
    <header className="flex items-start gap-3 px-5 pb-4 pt-5" data-testid="drawer-identity">
      <EmployeeAvatar employeeId={employeeId} hasPhoto={hasPhoto} name={name} size="lg" />
      <div className="min-w-0 flex-1">
        <h3 id={titleId} className="break-words text-lg font-semibold leading-tight">
          {name || "Team member"}
        </h3>
        {clients.length > 0 && (
          <p className="mt-0.5 break-words text-sm" style={{ color: "var(--dt-text-muted)" }}>
            {clients.join(", ")}
          </p>
        )}
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {status}
          {synthetic && <SyntheticBadge />}
        </div>
      </div>
      <button
        type="button"
        data-drawer-close
        onClick={onClose}
        disabled={closeDisabled}
        aria-label="Close"
        className="-mr-1 -mt-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-2xl leading-none disabled:opacity-40"
        style={{ color: "var(--dt-text-secondary)" }}
      >
        ×
      </button>
    </header>
  );
}

function formatDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

/** (b) Request information: leave type + duration prominent, then dates and client. */
export function DrawerRequestInfo({
  leaveType,
  duration,
  startDate,
  endDate,
  submittedAt,
  clients,
}: {
  leaveType: string;
  /** Already formatted with the existing hours/days unit rules. */
  duration: string;
  startDate: string;
  endDate: string;
  submittedAt?: string | null;
  clients: string[];
}) {
  const muted = { color: "var(--dt-text-muted)" };
  return (
    <DrawerSection title="Request" testId="drawer-request">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2 rounded-lg border px-3 py-2.5" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}>
        <span className="text-base font-semibold">{leaveType || "Leave"}</span>
        <span className="text-base font-semibold" data-testid="drawer-duration">{duration}</span>
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
        <div>
          <dt className="text-xs font-medium" style={muted}>Start</dt>
          <dd>{formatDate(startDate)}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium" style={muted}>End</dt>
          <dd>{formatDate(endDate)}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium" style={muted}>Submitted</dt>
          <dd>{formatDate(submittedAt) || <span style={muted}>Not recorded</span>}</dd>
        </div>
        <div>
          <dt className="text-xs font-medium" style={muted}>{clients.length > 1 ? "Clients" : "Client"}</dt>
          <dd className="break-words">{clients.length ? clients.join(", ") : <span style={muted}>—</span>}</dd>
        </div>
      </dl>
    </DrawerSection>
  );
}

/** (c) Decision - approved / rejected requests only. */
export function DrawerDecision({ approval, statusLabel }: { approval: ApprovalProvenance | null | undefined; statusLabel: string }) {
  if (!approval) return null;
  return (
    <DrawerSection title="Decision" testId="drawer-decision">
      <ProvenanceDetails approval={approval} statusLabel={statusLabel} />
    </DrawerSection>
  );
}

/** (d) Activity timeline. */
export function DrawerTimeline({ events, error }: { events: ApprovalHistoryEvent[] | null | undefined; error?: string | null }) {
  return (
    <DrawerSection title="Activity" testId="drawer-timeline">
      {error ? (
        <p role="alert" className="text-sm" style={{ color: "var(--dt-status-danger-text)" }}>{error}</p>
      ) : !events ? (
        <p className="text-sm" style={{ color: "var(--dt-text-muted)" }} aria-live="polite">Loading activity…</p>
      ) : (
        <ApprovalHistoryList events={events} />
      )}
    </DrawerSection>
  );
}
