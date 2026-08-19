"use client";

import { useAuthContext } from "@/lib/AuthContext";
import { MenuIcon } from "./icons";
import { UserMenu } from "./UserMenu";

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
      className="sticky top-0 border-b"
      style={{
        borderColor: "var(--dt-border-base)",
        background: "var(--dt-surface-white)",
        zIndex: "var(--dt-z-header)",
      }}
    >
      <div className="h-1 w-full" style={{ background: "var(--dt-gradient-brand)" }} />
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

        <div className="flex min-w-0 items-center gap-2">
          <span
            aria-hidden="true"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-xs font-bold text-white"
            style={{ background: "var(--dt-gradient-brand)" }}
          >
            DT
          </span>
          <span
            className="truncate whitespace-nowrap text-base font-semibold leading-tight sm:text-lg"
            style={{ color: "var(--dt-text-primary)" }}
          >
            Dijital Team <span className="hidden sm:inline" style={{ color: "var(--dt-brand-orange)" }}>Customer Portal</span>
          </span>
        </div>

        <div className="min-w-2 flex-1" />

        {authenticated && <UserMenu />}
      </div>
    </header>
  );
}
