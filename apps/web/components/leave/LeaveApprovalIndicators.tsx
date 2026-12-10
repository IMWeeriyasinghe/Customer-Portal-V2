"use client";

/**
 * Team Member Leave Approval indicators (v2.28.0): the Leave nav badge and
 * the Dashboard tile. Both render nothing unless the caller can approve leave
 * and has pending requests - and never during View-As (the count is 0 there).
 */
import Link from "next/link";
import { useLeaveApprovalCount } from "@/lib/useLeaveApprovalCount";

export function LeaveApprovalNavBadge({ collapsed }: { collapsed: boolean }) {
  const count = useLeaveApprovalCount();
  if (count <= 0) return null;
  if (collapsed) {
    return (
      <span
        data-testid="leave-approval-nav-badge"
        aria-hidden="true"
        className="absolute left-7 top-1.5 h-2.5 w-2.5 rounded-full ring-2 ring-white"
        style={{ background: "var(--dt-brand-orange)" }}
      />
    );
  }
  return (
    <span
      data-testid="leave-approval-nav-badge"
      aria-hidden="true"
      className="ml-auto shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold"
      style={{ background: "var(--dt-status-danger-bg)", color: "var(--dt-status-danger-text)" }}
    >
      {count > 99 ? "99+" : count}
    </span>
  );
}

/** Screen-reader label for the Leave nav link, so the badge is not conveyed by colour alone. */
export function useLeaveNavLabel(label: string): string {
  const count = useLeaveApprovalCount();
  return count > 0 ? `${label}, ${count} leave ${count === 1 ? "request" : "requests"} awaiting approval` : label;
}

export function LeaveApprovalDashboardTile() {
  const count = useLeaveApprovalCount();
  if (count <= 0) return null;
  return (
    <Link
      href="/leave?tab=approvals"
      data-testid="leave-approval-dashboard-tile"
      className="mb-4 flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm transition-shadow hover:shadow-md focus-visible:outline-2"
      style={{ borderColor: "var(--dt-border-medium)", background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
    >
      <span>
        <span className="block font-semibold">Team Member Leave Approval</span>
        <span style={{ color: "var(--dt-text-muted)" }}>
          {count} leave {count === 1 ? "request is" : "requests are"} waiting for your approval.
        </span>
      </span>
      <span className="shrink-0 font-semibold" style={{ color: "var(--dt-brand-orange)" }}>
        Review <span aria-hidden="true">→</span>
      </span>
    </Link>
  );
}
