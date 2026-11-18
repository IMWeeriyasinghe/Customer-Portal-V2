"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { hasAnyClientService, hasAnyManagementPermission } from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { CloseIcon } from "./icons";
import { isNavItemActive, isNavParentActive, NAV_ITEMS, visibleNavChildren } from "./navItems";
import { VersionFooter } from "./VersionFooter";

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])';

export function MobileDrawer({
  open,
  onClose,
  returnFocusRef,
}: {
  open: boolean;
  onClose: () => void;
  returnFocusRef: React.RefObject<HTMLButtonElement | null>;
}) {
  const pathname = usePathname();
  const { me } = useMe();
  const panelRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  // Close automatically after a route change (legacy parity: tab click auto-closes the mobile drawer).
  useEffect(() => {
    if (open) onClose();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  // Prevent background scroll while open.
  useEffect(() => {
    if (!open) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [open]);

  // Focus the close button on open; return focus to the trigger on close.
  useEffect(() => {
    if (open) {
      closeButtonRef.current?.focus();
    } else {
      returnFocusRef.current?.focus();
    }
  }, [open, returnFocusRef]);

  // Escape closes; Tab is trapped within the panel.
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key !== "Tab" || !panelRef.current) return;
      const focusable = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
        (el) => el.offsetParent !== null
      );
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const showManagement = hasAnyManagementPermission(me);
  const items = NAV_ITEMS.filter(
    (item) => (!item.managementOnly || showManagement) && (!item.clientServicesOnly || hasAnyClientService(me)),
  );

  return (
    <div className="fixed inset-0 z-50 lg:hidden">
      <div
        className="absolute inset-0 bg-black/40"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label="Navigation"
        className="absolute inset-y-0 left-0 flex w-72 max-w-[85vw] flex-col bg-white shadow-xl"
      >
        <div className="flex items-center justify-between border-b px-4 py-3" style={{ borderColor: "var(--dt-border-base)" }}>
          <span className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Menu
          </span>
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="rounded-md p-1.5 hover:bg-[var(--dt-surface-50)]"
          >
            <CloseIcon />
          </button>
        </div>

        <nav aria-label="Primary" className="flex flex-1 flex-col gap-1 overflow-y-auto px-2 py-4">
          {items.map((item, index) => {
            const active = isNavParentActive(pathname, item);
            const children = visibleNavChildren(item, me);
            return (
              <div key={item.href}>
                {item.managementOnly && index > 0 && <hr className="my-2" style={{ borderColor: "var(--dt-border-base)" }} />}
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className="flex items-center gap-3 rounded-full px-3 py-2.5 text-sm font-medium transition-colors focus-visible:outline-2"
                  style={
                    active
                      ? {
                          background: "var(--dt-pill-active-bg)",
                          borderColor: "var(--dt-pill-active-border)",
                          color: "var(--dt-pill-active-text)",
                          boxShadow: "var(--dt-nav-active-shadow)",
                          border: "1px solid",
                        }
                      : { color: "var(--dt-text-secondary)", border: "1px solid transparent" }
                  }
                >
                  <span aria-hidden="true" className="flex w-5 shrink-0 items-center justify-center text-base">
                    {item.icon}
                  </span>
                  <span>{item.label}</span>
                </Link>
                {children.length > 0 && (
                  <ul aria-label={`${item.label} pages`} className="mt-1 flex flex-col gap-1">
                    {children.map((child) => {
                      const childActive = isNavItemActive(pathname, child.href);
                      return (
                        <li key={child.href}>
                          <Link
                            href={child.href}
                            aria-current={childActive ? "page" : undefined}
                            className="flex items-center rounded-full py-2 pr-3 pl-11 text-sm transition-colors focus-visible:outline-2"
                            style={
                              childActive
                                ? {
                                    background: "var(--dt-pill-active-bg)",
                                    borderColor: "var(--dt-pill-active-border)",
                                    color: "var(--dt-pill-active-text)",
                                    border: "1px solid",
                                    fontWeight: 600,
                                  }
                                : { color: "var(--dt-text-secondary)", border: "1px solid transparent" }
                            }
                          >
                            {child.label}
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            );
          })}
        </nav>
        <VersionFooter collapsed={false} />
      </div>
    </div>
  );
}
