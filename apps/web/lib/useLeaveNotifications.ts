"use client";

/**
 * In-app Team Member Leave Approval notifications (v2.31.0) for the header
 * bell, the Leave Approvals tab's "new" indicator and the open-request
 * read marker.
 *
 * Fetched for approvers (`me.can_approve_leave`) and, read-only, during
 * View-As (the server returns the target's notifications as a preview and
 * refuses every mutation). Shares the Leave nav badge's refresh rhythm: on
 * load / navigation (mount), after a decision (`notifyLeaveApprovalsChanged`)
 * and on the same lightweight 5-minute poll - never a BambooHR call.
 */
import { useCallback, useEffect, useState } from "react";
import { api, type LeaveNotificationList } from "./api";
import { useAuthContext } from "./AuthContext";
import { useMe } from "./MeContext";
import { CHANGED_EVENT, POLL_MS, notifyLeaveApprovalsChanged } from "./useLeaveApprovalCount";

const EMPTY: LeaveNotificationList = { enabled: false, read_only: false, preview: false, unread: 0, items: [] };

let inFlight: Promise<LeaveNotificationList> | null = null;

export function canSeeLeaveNotifications(me: { can_approve_leave?: boolean; viewing_as?: unknown } | null): boolean {
  return Boolean(me?.can_approve_leave) || Boolean(me?.viewing_as);
}

export function useLeaveNotifications() {
  const { headers } = useAuthContext();
  const { me } = useMe();
  const enabled = canSeeLeaveNotifications(me) && !!headers;
  const viewingAs = Boolean(me?.viewing_as);
  const [data, setData] = useState<LeaveNotificationList>(EMPTY);

  useEffect(() => {
    if (!enabled) {
      setData((prev) => (prev === EMPTY ? prev : EMPTY));
      return;
    }
    let cancelled = false;
    const load = () => {
      inFlight =
        inFlight ??
        api
          .listLeaveNotifications(headers)
          .catch(() => EMPTY)
          .finally(() => {
            inFlight = null;
          });
      inFlight.then((d) => {
        // Keep the same object when nothing changed, so a re-render never
        // cascades into another fetch.
        if (!cancelled) setData((prev) => (JSON.stringify(prev) === JSON.stringify(d) ? prev : d));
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
    // viewingAs: a View-As session starting/ending must refetch the right identity.
  }, [enabled, headers, viewingAs]);

  const readOnly = data.read_only || viewingAs;

  const markRead = useCallback(
    async (body: { ids?: string[]; request_id?: string; all?: boolean }) => {
      if (!headers || readOnly) return;
      try {
        await api.markLeaveNotificationsRead(headers, body);
      } catch {
        // Best effort: the item simply stays "new" until the next attempt.
      }
      notifyLeaveApprovalsChanged();
    },
    [headers, readOnly],
  );

  return {
    data: enabled ? data : EMPTY,
    unread: enabled && !readOnly ? data.unread : 0,
    previewUnread: enabled && readOnly ? data.unread : 0,
    readOnly,
    markRead,
  };
}
