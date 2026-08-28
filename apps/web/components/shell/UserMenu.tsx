"use client";

import { useEffect, useRef, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { useMe } from "@/lib/MeContext";
import { useMsalProfilePhoto } from "@/lib/useMsalProfilePhoto";
import { Avatar } from "../ui/Avatar";
import { ChevronDownIcon, SignOutIcon } from "./icons";

/** A single, best-effort role label - only shown when every relationship agrees, per the brief's "where it can be determined accurately". */
function roleLabel(me: ReturnType<typeof useMe>["me"]): string | null {
  if (!me) return null;
  if (me.is_portal_admin) return "Portal Admin";
  const types = new Set(me.client_relationships.map((r) => r.assignment_type));
  if (types.size !== 1) return null;
  const type = [...types][0];
  const FRIENDLY: Record<string, string> = {
    CLIENT_USER: "Client User",
    CLIENT_MANAGER: "Client Manager",
    DIJI_CS: "Diji CS",
    DIJI_BP: "Business Partner",
  };
  return FRIENDLY[type] ?? null;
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
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(e: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpen(false);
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
        <Avatar name={name || "?"} photoUrl={photoUrl} size="sm" />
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
