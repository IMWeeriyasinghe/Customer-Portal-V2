"use client";

import { useCallback, useMemo } from "react";
import { api, type Me, type WhatsNewResponse } from "../api";
import { useAuthContext } from "../AuthContext";
import { useMe } from "../MeContext";
import { useResource } from "../useResource";

/**
 * Cache key for the viewer's What's New list. It changes whenever the
 * effective identity or its access changes (a View-As session starting or
 * ending, a permission granted or revoked, Client Services eligibility
 * changing), so a refreshed /me automatically refetches a correctly
 * filtered list instead of showing a stale one.
 */
export function whatsNewKey(me: Me | null | undefined): string {
  if (!me) return "whats-new:none";
  const access = [
    me.user_id ?? me.email,
    me.viewing_as?.session_id ?? "",
    (me.permissions ?? []).join(","),
    me.client_relationships.map((r) => `${r.client_id}:${r.assignment_type}`).sort().join(","),
    Object.entries(me.client_services ?? {})
      .map(([k, ids]) => `${k}=${(ids ?? []).length}`)
      .sort()
      .join(","),
    me.is_portal_admin ? "1" : "0",
    me.is_business_partner ? "1" : "0",
  ].join("|");
  return `whats-new:${access}`;
}

/** Applies an acknowledgement locally so the badge and pills update before the server answers. */
export function applyAcknowledged(prev: WhatsNewResponse, ids: ReadonlySet<string>): WhatsNewResponse {
  const releases = prev.releases.map((r) => ({
    ...r,
    features: r.features.map((f) => (ids.has(f.id) ? { ...f, is_read: true, is_new: false, just_read: f.is_new || f.just_read } : f)),
  }));
  const unread_count = releases.reduce((n, r) => n + r.features.filter((f) => f.is_new).length, 0);
  return { ...prev, releases, unread_count };
}

export function useWhatsNew() {
  const { me } = useMe();
  const { headers } = useAuthContext();
  const resource = useResource<WhatsNewResponse>(whatsNewKey(me), () => api.getWhatsNew(headers), {
    enabled: !!headers && !!me,
  });
  const { mutate } = resource;
  const readOnly = resource.data?.read_only ?? !!me?.viewing_as;

  const acknowledge = useCallback(
    async (ids: readonly string[] | "all") => {
      if (!headers || readOnly) return;
      const data = resource.data;
      const wanted =
        ids === "all"
          ? new Set((data?.releases ?? []).flatMap((r) => r.features.map((f) => f.id)))
          : new Set(ids);
      if (wanted.size === 0) return;
      mutate((prev) => (prev ? applyAcknowledged(prev, wanted) : (prev as unknown as WhatsNewResponse)));
      try {
        const res = await api.ackWhatsNew(headers, ids === "all" ? { all: true } : { announcement_ids: [...wanted] });
        mutate((prev) => (prev ? { ...prev, unread_count: res.unread_count } : (prev as unknown as WhatsNewResponse)));
      } catch {
        // Best-effort, like tour state: a failed write only means the
        // announcement shows as new again on the next load.
      }
    },
    [headers, readOnly, resource.data, mutate],
  );

  const unreadCount = useMemo(() => (readOnly ? 0 : (resource.data?.unread_count ?? 0)), [readOnly, resource.data]);

  return {
    data: resource.data,
    error: resource.error,
    loading: resource.loading,
    refetch: resource.refetch,
    readOnly,
    unreadCount,
    acknowledge,
  };
}
