"use client";

/**
 * Leave -> Recent Requests: leave request details drawer (v2.29.0, redesigned
 * v2.30.0). Identity, request information, the decision (approval source and
 * approver as the API filtered them for this viewer) and the activity
 * timeline, fetched on open. Read-only - decisions are made in Leave Approvals.
 */
import { useEffect, useId, useState, type ReactNode } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type ApprovalHistoryEvent, type RecentRequestRow } from "@/lib/api";
import { formatLeaveAmount } from "@/lib/leaveDashboardMath";
import { DrawerDecision, DrawerIdentity, DrawerRequestInfo, DrawerShell, DrawerTimeline } from "./LeaveRequestDrawer";

export function RequestApprovalDrawer({
  row,
  onClose,
  status,
}: {
  row: RecentRequestRow;
  onClose: () => void;
  /** The page's own status badge for this request. */
  status?: ReactNode;
}) {
  const { headers } = useAuthContext();
  const titleId = useId();
  const [events, setEvents] = useState<ApprovalHistoryEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);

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
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Activity could not be loaded.");
      });
    return () => {
      cancelled = true;
    };
  }, [headers, row.request_id]);

  const clients = row.clients?.length ? row.clients.map((c) => c.name) : row.client_name ? [row.client_name] : [];
  const submitted = events?.find((e) => e.kind === "submitted" && e.available)?.at ?? null;
  const decisionLabel = row.approval ? (row.approval.decision === "reject" ? "Rejected" : "Approved") : "";

  return (
    <DrawerShell titleId={titleId} onClose={onClose} testId="leave-request-drawer">
      <DrawerIdentity
        titleId={titleId}
        employeeId={row.employee_id}
        hasPhoto={row.has_photo}
        name={row.employee_name}
        clients={clients}
        status={status ?? <span className="text-xs font-medium capitalize">{row.status.toLowerCase()}</span>}
        synthetic={!!row.approval?.synthetic || row.bamboo_request_id.startsWith("SYN-")}
        onClose={onClose}
      />
      <DrawerRequestInfo
        leaveType={row.leave_type_name}
        duration={formatLeaveAmount(row.amount, row.units)}
        startDate={row.start_date}
        endDate={row.end_date}
        submittedAt={submitted}
        clients={clients}
      />
      {row.approval ? (
        <DrawerDecision approval={row.approval} statusLabel={decisionLabel} />
      ) : (
        <p className="border-t px-5 py-4 text-sm" style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-muted)" }}>
          No approval decision: this request is {row.status.toLowerCase()}.
        </p>
      )}
      <DrawerTimeline events={events} error={error} />
    </DrawerShell>
  );
}
