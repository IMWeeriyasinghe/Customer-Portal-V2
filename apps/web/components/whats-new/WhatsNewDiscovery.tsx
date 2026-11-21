"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useMe } from "@/lib/MeContext";
import { readDismissed, shouldShowDiscoveryCard, writeDismissed } from "@/lib/whatsNew/dashboardCard";
import { useWhatsNew } from "@/lib/whatsNew/useWhatsNew";
import { WhatsNewIcon } from "./WhatsNewIcon";

/**
 * Sidebar / mobile-nav "New" badge for the What's New item. Reads the same
 * server-filtered response as the page and the Help menu, so it can never
 * disagree with them; it disappears once the unread announcements are
 * acknowledged (and is always hidden during View-As, where unread is 0).
 */
export function WhatsNewNavBadge({ collapsed }: { collapsed: boolean }) {
  const { unreadCount } = useWhatsNew();
  if (unreadCount <= 0) return null;
  if (collapsed) {
    return (
      <span
        data-testid="whats-new-nav-badge"
        aria-hidden="true"
        className="absolute left-7 top-1.5 h-2.5 w-2.5 rounded-full ring-2 ring-white"
        style={{ background: "var(--dt-brand-orange)" }}
      />
    );
  }
  return (
    <span
      data-testid="whats-new-nav-badge"
      aria-hidden="true"
      className="ml-auto shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide"
      style={{ background: "var(--dt-status-danger-bg)", color: "var(--dt-brand-orange)" }}
    >
      {unreadCount > 99 ? "99+" : unreadCount} New
    </span>
  );
}

/** Screen-reader suffix for the nav link, so the badge isn't conveyed by colour/position alone. */
export function useWhatsNewNavLabel(label: string): string {
  const { unreadCount } = useWhatsNew();
  return unreadCount > 0 ? `${label}, ${unreadCount} new ${unreadCount === 1 ? "update" : "updates"}` : label;
}

/**
 * Compact, dismissible Dashboard card shown only while applicable unread
 * announcements exist. Dismissing hides it for the current set of unread
 * announcements only - it never marks anything read, and it returns when a
 * new applicable announcement arrives. Never a modal, never a redirect.
 */
export function WhatsNewDiscoveryCard() {
  const { me } = useMe();
  const { data, readOnly, unreadCount } = useWhatsNew();
  const userKey = me?.user_id ?? null;
  const unreadIds = useMemo(
    () => (data?.releases ?? []).flatMap((r) => r.features.filter((f) => f.is_new).map((f) => f.id)),
    [data],
  );
  // Bumped on dismiss so the stored set is re-read; storage is the source of truth.
  const [version, setVersion] = useState(0);
  const dismissed = useMemo(
    () => (userKey ? readDismissed(userKey) : new Set<string>()),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [userKey, version],
  );

  if (readOnly || !userKey || unreadCount <= 0 || !shouldShowDiscoveryCard(unreadIds, dismissed)) return null;

  function dismiss() {
    writeDismissed(userKey!, [...dismissed, ...unreadIds]);
    setVersion((v) => v + 1);
  }

  return (
    <section
      aria-label="Discover What's New"
      data-testid="whats-new-discovery-card"
      className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border px-4 py-3 sm:flex-nowrap"
      style={{ borderColor: "rgba(241, 89, 42, 0.25)", background: "var(--dt-surface-white)", boxShadow: "var(--dt-shadow-sm)" }}
    >
      <span
        aria-hidden="true"
        className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg"
        style={{ background: "var(--dt-surface-50)", color: "var(--dt-brand-orange)", border: "1px solid var(--dt-border-base)" }}
      >
        <WhatsNewIcon name="sparkle" size={20} />
      </span>
      <div className="min-w-0 flex-1 basis-48">
        <p className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Discover What&apos;s New
        </p>
        <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Explore the latest improvements and features available to you.
        </p>
      </div>
      <Link
        href="/whats-new"
        className="shrink-0 whitespace-nowrap text-sm font-medium hover:underline"
        style={{ color: "var(--dt-brand-orange)" }}
      >
        Explore What&apos;s New <span aria-hidden="true">→</span>
      </Link>
      <button
        type="button"
        onClick={dismiss}
        aria-label="Dismiss What's New card"
        className="shrink-0 rounded-md p-1.5 text-base leading-none hover:bg-[var(--dt-surface-50)]"
        style={{ color: "var(--dt-text-muted)" }}
      >
        <span aria-hidden="true">×</span>
      </button>
    </section>
  );
}
