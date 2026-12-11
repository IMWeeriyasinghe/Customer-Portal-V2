"use client";

/**
 * Actionable Team Member Leave Approval count (v2.28.0) for the Leave nav
 * badge, the Dashboard tile and the Leave Approvals tab.
 *
 * Only fetched when /me says the caller can approve leave - which the API
 * already reports as false while the UI flag is off or during View-As, so no
 * actionable indicator is ever shown while impersonating. Every consumer on
 * the page shares one in-flight request; a decision announces a change with
 * `notifyLeaveApprovalsChanged()` so the badge and tile refresh together.
 */
import { useEffect, useState } from "react";
import { useAuthContext } from "./AuthContext";
import { api } from "./api";
import { useMe } from "./MeContext";

export const CHANGED_EVENT = "leave-approvals:changed";
export const POLL_MS = 5 * 60 * 1000;

let inFlight: Promise<number> | null = null;

export function notifyLeaveApprovalsChanged(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(CHANGED_EVENT));
}

export function canShowLeaveApprovals(me: { can_approve_leave?: boolean; viewing_as?: unknown } | null): boolean {
  return Boolean(me?.can_approve_leave) && !me?.viewing_as;
}

export function useLeaveApprovalCount(): number {
  const { headers } = useAuthContext();
  const { me } = useMe();
  const enabled = canShowLeaveApprovals(me) && !!headers;
  const [count, setCount] = useState(0);

  useEffect(() => {
    if (!enabled) {
      setCount(0);
      return;
    }
    let cancelled = false;
    const load = () => {
      inFlight =
        inFlight ??
        api
          .getLeaveApprovalCount(headers)
          .then((r) => (r.enabled ? r.pending : 0))
          .catch(() => 0)
          .finally(() => {
            inFlight = null;
          });
      inFlight.then((n) => {
        if (!cancelled) setCount(n);
      });
    };
    load();
    const timer = setInterval(load, POLL_MS);
    window.addEventListener(CHANGED_EVENT, load);
    return () => {
      cancelled = true;
      clearInterval(timer);
      window.removeEventListener(CHANGED_EVENT, load);
    };
  }, [enabled, headers]);

  return enabled ? count : 0;
}
