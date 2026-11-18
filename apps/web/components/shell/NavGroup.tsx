"use client";

import Link from "next/link";
import { useEffect, useId, useState } from "react";
import { isInNavSection, isNavItemActive, type NavChild, type NavItem } from "./navItems";

const ACTIVE_STYLE = {
  background: "var(--dt-pill-active-bg)",
  borderColor: "var(--dt-pill-active-border)",
  color: "var(--dt-pill-active-text)",
  border: "1px solid",
  fontWeight: 600,
} as const;

/**
 * An expandable primary-nav group (Client Services). The parent is a toggle
 * button (aria-expanded/aria-controls) - it never navigates, so toggling and
 * navigating cannot conflict; the hub page is its own "Overview" child.
 * Collapsed by default outside the section, expanded automatically whenever
 * the route is inside it. Shared by the desktop sidebar and the mobile drawer
 * so both behave identically; children come from the item definition, so
 * future services only need a new entry in navItems.ts.
 */
export function NavGroup({
  item,
  childItems,
  pathname,
  dataTour,
  dense = false,
}: {
  item: NavItem;
  childItems: NavChild[];
  pathname: string | null;
  dataTour?: (href: string) => string | undefined;
  dense?: boolean;
}) {
  const inSection = isInNavSection(pathname, item);
  const [open, setOpen] = useState(inSection);
  const listId = useId();

  useEffect(() => {
    if (inSection) setOpen(true);
  }, [inSection, pathname]);

  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={listId}
        data-tour={dataTour?.(item.href)}
        onClick={() => setOpen((o) => !o)}
        className={`flex w-full items-center gap-3 rounded-full px-3 text-left text-sm font-medium transition-colors focus-visible:outline-2 ${dense ? "py-2" : "py-2.5"}`}
        style={{
          color: inSection ? "var(--dt-pill-active-text)" : "var(--dt-text-secondary)",
          border: "1px solid transparent",
        }}
      >
        <span aria-hidden="true" className="flex w-5 shrink-0 items-center justify-center text-base">
          {item.icon}
        </span>
        <span className="flex-1">{item.label}</span>
        <span
          aria-hidden="true"
          className={`text-xs transition-transform motion-reduce:transition-none ${open ? "rotate-90" : ""}`}
        >
          ▶
        </span>
      </button>
      <ul id={listId} aria-label={`${item.label} pages`} hidden={!open} className="mt-1 flex flex-col gap-1">
        {childItems.map((child) => {
          const childActive =
            child.href === item.href ? pathname === item.href : isNavItemActive(pathname, child.href);
          return (
            <li key={child.href}>
              <Link
                href={child.href}
                data-tour={dataTour?.(child.href)}
                aria-current={childActive ? "page" : undefined}
                className={`flex items-center rounded-full pr-3 pl-11 text-sm transition-colors focus-visible:outline-2 ${dense ? "py-1.5" : "py-2"}`}
                style={
                  childActive ? ACTIVE_STYLE : { color: "var(--dt-text-secondary)", border: "1px solid transparent" }
                }
              >
                {child.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
