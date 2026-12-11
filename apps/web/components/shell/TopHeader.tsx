"use client";

import Image from "next/image";
import Link from "next/link";
import { useAuthContext } from "@/lib/AuthContext";
import { MenuIcon } from "./icons";
import { UserMenu } from "./UserMenu";
import { LeaveNotificationsBell } from "../leave/LeaveNotificationsBell";

export function TopHeader({
  onOpenDrawer,
  menuButtonRef,
}: {
  onOpenDrawer: () => void;
  menuButtonRef: React.RefObject<HTMLButtonElement | null>;
}) {
  const { mode } = useAuthContext();
  const authenticated = mode === "msal" || mode === "dev";

  return (
    <header
      className="sticky top-0"
      style={{
        // Predominantly white (preserves contrast for logo/wording/nav/
        // user photo, per UAT §5), with a soft warm wash anchored at the
        // logo that fades out well before the user menu - a restrained
        // accent that fills the header's own visual weight without
        // competing with the content sitting on top of it. A shadow
        // (not a flat border) gives the header a touch of depth so it
        // reads as a distinct surface, not just "more white space".
        background: "linear-gradient(90deg, color-mix(in srgb, var(--dt-brand-orange) 6%, white) 0%, var(--dt-surface-white) 46%)",
        boxShadow: "0 1px 0 var(--dt-border-base), 0 6px 16px -12px rgba(88, 40, 14, .35)",
        zIndex: "var(--dt-z-header)",
      }}
    >
      <div className="h-0.75 w-full" style={{ background: "var(--dt-gradient-brand)" }} />
      <div className="flex h-14 items-center gap-3 px-4 sm:px-6">
        {authenticated && (
          <button
            ref={menuButtonRef}
            type="button"
            onClick={onOpenDrawer}
            aria-label="Open navigation"
            className="-ml-1.5 rounded-md p-1.5 hover:bg-[var(--dt-surface-50)] lg:hidden"
          >
            <MenuIcon />
          </button>
        )}

        {/* The whole brand block is a single link to Dashboard (Task 4) -
            next/link for client-side navigation (never a full reload, never
            drops auth/View-As state - the same pattern already used by
            DashboardView's "View Assigned Staff"/"View Leave" links,
            Sidebar, and MobileDrawer). A plain <a>, so no nested-interactive-
            element concern with the Image/spans inside it. */}
        <Link
          href="/"
          aria-label="Dijital Team Customer Portal - go to Dashboard"
          className="flex min-w-0 items-center gap-3 rounded-md focus-visible:outline-2"
        >
          <Image
            src="/logo.webp"
            alt="Dijital Team"
            width={139}
            height={35}
            className="h-7 w-auto shrink-0 sm:h-8"
            priority
          />
          <span aria-hidden="true" className="hidden h-5 w-px shrink-0 sm:block" style={{ background: "var(--dt-border-medium)" }} />
          <span
            className="hidden truncate whitespace-nowrap text-[0.95rem] font-semibold tracking-wide sm:inline"
            style={{ color: "var(--dt-brand-orange)", fontFamily: "var(--font-quicksand)" }}
          >
            Customer Portal
          </span>
        </Link>

        <div className="min-w-2 flex-1" />

        {authenticated && <LeaveNotificationsBell />}
        {authenticated && <UserMenu />}
      </div>
    </header>
  );
}
