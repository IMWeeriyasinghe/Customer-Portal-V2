"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuthContext } from "@/lib/AuthContext";
import { useMe } from "@/lib/MeContext";
import { useMsalProfilePhoto } from "@/lib/useMsalProfilePhoto";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import { Avatar } from "../ui/Avatar";
import { useWhatsNew } from "@/lib/whatsNew/useWhatsNew";
import { ProductToursPanel } from "../tours/ProductToursMenu";
import { ChevronDownIcon, SignOutIcon } from "./icons";

/**
 * A single, best-effort role label. Portal Admin is exclusive. Otherwise,
 * collects a friendly label per distinct client_relationships assignment_type
 * PLUS "Business Partner" when is_business_partner is set - a derived BP
 * (app/services/derived_access.py) never gets a client_relationships entry
 * (scope.py's BP branch is employee-level only), so it has its own separate
 * signal on `me` that must be folded in here, not just the relationships
 * list (the old DIJI_BP map entry below was dead code - that assignment_type
 * was removed with employee_bp_assignments; Business Partner has been a
 * derived, non-relationship concept ever since).
 *
 * Precedence, fixed for determinism: Portal Admin (exclusive) > join every
 * applicable label below with " + " in this order > no label at all for a
 * genuine no-relationship, non-BP user. A user with more than one role
 * (e.g. a direct Client Manager who is ALSO a derived BP) gets a combined
 * label rather than silently showing nothing.
 */
const FUNCTION_ROLE_LABELS: Record<string, string> = {
  portal_super_administrator: "Portal Super Administrator",
  portal_administrator: "Portal Administrator",
  org_wide_viewer: "Organisation-wide Viewer",
  portal_content_editor: "Portal Content Editor",
  portal_operations_manager: "Portal Operations Manager",
};
// Deterministic display order, most-privileged first.
const FUNCTION_ROLE_ORDER = [
  "portal_super_administrator",
  "portal_administrator",
  "portal_operations_manager",
  "portal_content_editor",
  "org_wide_viewer",
] as const;

function roleLabel(me: ReturnType<typeof useMe>["me"]): string | null {
  if (!me) return null;

  // Granular RBAC function roles come first (architecture plan §9): a user
  // can now hold several (e.g. Organisation-wide Viewer + Portal Content
  // Editor), so this joins every held role rather than being exclusive.
  const functionRoles = FUNCTION_ROLE_ORDER.filter((r) => me.roles?.includes(r)).map(
    (r) => FUNCTION_ROLE_LABELS[r],
  );
  if (functionRoles.length > 0) return functionRoles.join(" + ");

  // Legacy exclusive check, still honoured while the is_portal_admin shim
  // is authoritative (a boolean admin whose backfill role row somehow isn't
  // reflected in `roles` still reads correctly).
  if (me.is_portal_admin) return "Portal Administrator";

  const FRIENDLY: Record<string, string> = {
    CLIENT_MANAGER: "Client Manager",
    DIJI_CS: "Diji CS",
    CLIENT_USER: "Client User",
  };
  const ORDER = ["CLIENT_MANAGER", "DIJI_CS", "CLIENT_USER"] as const;
  const types = new Set(me.client_relationships.map((r) => r.assignment_type));

  const labels = ORDER.filter((t) => types.has(t)).map((t) => FRIENDLY[t]);
  if (me.is_business_partner) labels.push("Business Partner");

  return labels.length > 0 ? labels.join(" + ") : null;
}

export function UserMenu() {
  const { signOut, mode } = useAuthContext();
  const { me } = useMe();
  // Never fetch/show the real signed-in admin's own M365 photo while an
  // Admin View-As session is active - the name shown at that point is
  // the effective viewed-as user's, and there is no way to source THAT
  // person's photo, so showing the admin's own photo next to it would
  // misleadingly imply the photo belongs to them. Also never attempted
  // outside real MSAL sign-in (the dev identity selector has no Graph
  // account to fetch from).
  const photoUrl = useMsalProfilePhoto(mode === "msal" && !me?.viewing_as);
  const [open, setOpen] = useState(false);
  const [toursOpen, setToursOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const router = useRouter();
  const { eligibleTours, hasBadge: toursHaveNews } = useTourRuntime();
  const { unreadCount: whatsNewUnread } = useWhatsNew();
  // One Help indicator for both sources. Each source keeps its own state:
  // reading an announcement never completes a tour, and vice versa.
  const helpHasNews = toursHaveNews || whatsNewUnread > 0;

  useEffect(() => {
    if (!open) {
      setToursOpen(false);
      return;
    }
    function onPointerDown(e: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
        setToursOpen(false);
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

  const name = me?.display_name ?? "";
  const role = roleLabel(me);

  return (
    <div className="relative" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="User menu"
        onClick={() => setOpen((v) => !v)}
        className="flex items-center gap-2 rounded-md px-1.5 py-1 transition-colors hover:bg-black/5 focus-visible:outline-2"
      >
        <span className="relative inline-flex">
          <Avatar name={name || "?"} photoUrl={photoUrl} size="sm" />
          {/* One indicator per state on any screen: on desktop the sidebar's What's New
              badge carries announcements, so here they only light the dot below lg
              (sidebar hidden); unacknowledged tours light it everywhere. */}
          {toursHaveNews ? (
            <HelpDot className="absolute -right-0.5 -top-0.5 ring-2 ring-white" label="New in Help" />
          ) : (
            whatsNewUnread > 0 && (
              <HelpDot className="absolute -right-0.5 -top-0.5 ring-2 ring-white lg:hidden" label="New in Help" />
            )
          )}
        </span>
        <span className="hidden text-left sm:block">
          <span className="block text-sm font-medium leading-tight" style={{ color: "var(--dt-text-primary)" }}>
            {name}
          </span>
          {role && (
            <span className="block text-xs leading-tight" style={{ color: "var(--dt-text-muted)" }}>
              {role}
            </span>
          )}
        </span>
        <ChevronDownIcon className="hidden sm:block" />
      </button>

      {open && (
        <div
          role="menu"
          aria-label="User"
          className="absolute right-0 z-50 mt-2 w-56 overflow-hidden rounded-lg border bg-white py-1 shadow-lg"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <div className="border-b px-3 py-2 sm:hidden" style={{ borderColor: "var(--dt-border-base)" }}>
            <p className="text-sm font-medium" style={{ color: "var(--dt-text-primary)" }}>
              {name}
            </p>
            {role && (
              <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                {role}
              </p>
            )}
          </div>
          {!toursOpen && (
            <div role="group" aria-label="Help">
              <p
                className="flex items-center gap-2 px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wide"
                style={{ color: "var(--dt-text-muted)" }}
              >
                Help
                {helpHasNews && <HelpDot label="New in Help" />}
              </p>
              <button
                type="button"
                role="menuitem"
                data-tour="user-menu-whats-new"
                onClick={() => {
                  setOpen(false);
                  router.push("/whats-new");
                }}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-[var(--dt-surface-50)]"
                style={{ color: "var(--dt-text-secondary)" }}
              >
                What&apos;s New
                {whatsNewUnread > 0 && <NewCount count={whatsNewUnread} />}
              </button>
              {eligibleTours.length > 0 && (
                <button
                  type="button"
                  role="menuitem"
                  data-tour="user-menu-product-tours"
                  onClick={() => setToursOpen(true)}
                  className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-[var(--dt-surface-50)]"
                  style={{ color: "var(--dt-text-secondary)" }}
                >
                  Guided Tours
                  {toursHaveNews && <NewCount />}
                </button>
              )}
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  router.push("/help");
                }}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-[var(--dt-surface-50)]"
                style={{ color: "var(--dt-text-secondary)" }}
              >
                User Guide
              </button>
            </div>
          )}
          {toursOpen && (
            <div className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
              <button
                type="button"
                onClick={() => setToursOpen(false)}
                className="w-full px-3 pb-1 pt-2 text-left text-xs underline"
                style={{ color: "var(--dt-text-muted)" }}
              >
                Back
              </button>
              <ProductToursPanel onClose={() => setOpen(false)} />
            </div>
          )}
          <div className="border-t" style={{ borderColor: "var(--dt-border-base)" }} />
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              signOut();
            }}
            className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-[var(--dt-surface-50)]"
            style={{ color: "var(--dt-text-secondary)" }}
          >
            <SignOutIcon />
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}

/** The single Help notification dot - subtle, never a modal or redirect. */
function HelpDot({ className = "", label }: { className?: string; label: string }) {
  return (
    <span
      role="status"
      aria-label={label}
      className={`inline-block h-2 w-2 rounded-full ${className}`}
      style={{ background: "var(--dt-brand-orange)" }}
    />
  );
}

/** Per-source label inside Help, so users can tell what is new where. */
function NewCount({ count }: { count?: number }) {
  return (
    <span
      className="ml-auto rounded-full px-1.5 py-0.5 text-[10px] font-semibold"
      style={{ background: "var(--dt-status-danger-bg)", color: "var(--dt-brand-orange)" }}
    >
      {count ? `${count} new` : "New"}
    </span>
  );
}
