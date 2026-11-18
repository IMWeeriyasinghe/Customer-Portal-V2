"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { hasAnyClientService, hasAnyManagementPermission } from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { MenuIcon } from "./icons";
import { isNavItemActive, isNavParentActive, NAV_ITEMS, visibleNavChildren } from "./navItems";
import { VersionFooter } from "./VersionFooter";

const DATA_TOUR_BY_HREF: Record<string, string> = {
  "/": "nav-dashboard",
  "/staff": "nav-staff",
  "/leave": "nav-leave",
  "/calendar": "nav-calendar",
  "/services": "nav-services",
  "/services/brochures": "nav-services-brochures",
  "/services/merchandise": "nav-services-merchandise",
  "/admin": "nav-management",
};

export function Sidebar({
  collapsed,
  onToggleCollapse,
}: {
  collapsed: boolean;
  onToggleCollapse: () => void;
}) {
  const pathname = usePathname();
  const { me } = useMe();
  const showManagement = hasAnyManagementPermission(me);
  const items = NAV_ITEMS.filter(
    (item) => (!item.managementOnly || showManagement) && (!item.clientServicesOnly || hasAnyClientService(me)),
  );

  return (
    <aside
      aria-label="Sidebar"
      className="sticky flex shrink-0 flex-col self-start border-r bg-white transition-[width] duration-200 motion-reduce:transition-none"
      style={{
        top: "var(--dt-header-height)",
        width: collapsed ? "var(--dt-sidebar-width-collapsed)" : "var(--dt-sidebar-width-expanded)",
        height: "calc(100vh - var(--dt-header-height))",
        borderColor: "var(--dt-border-base)",
        zIndex: "var(--dt-z-nav)",
      }}
    >
      <div className="flex items-center px-2 py-2" style={{ justifyContent: collapsed ? "center" : "flex-start" }}>
        <button
          type="button"
          onClick={onToggleCollapse}
          aria-expanded={!collapsed}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="flex items-center justify-center rounded-md p-2 transition-colors hover:bg-(--dt-surface-50) focus-visible:outline-2"
          style={{ color: "var(--dt-text-secondary)" }}
        >
          <MenuIcon />
        </button>
      </div>

      <nav aria-label="Primary" className="flex flex-1 flex-col gap-1 overflow-x-hidden overflow-y-auto px-2 py-2">
        {items.map((item, index) => {
          const active = isNavParentActive(pathname, item);
          const showDividerBefore = item.managementOnly && index > 0;
          const children = collapsed ? [] : visibleNavChildren(item, me);
          return (
            <div key={item.href}>
              {showDividerBefore && <hr className="my-2" style={{ borderColor: "var(--dt-border-base)" }} />}
              <NavLink item={item} active={active} collapsed={collapsed} />
              {children.length > 0 && (
                <ul aria-label={`${item.label} pages`} className="mt-1 flex flex-col gap-1">
                  {children.map((child) => {
                    const childActive = isNavItemActive(pathname, child.href);
                    return (
                      <li key={child.href}>
                        <Link
                          href={child.href}
                          data-tour={DATA_TOUR_BY_HREF[child.href]}
                          aria-current={childActive ? "page" : undefined}
                          className="flex items-center rounded-full py-1.5 pr-3 pl-11 text-sm transition-colors focus-visible:outline-2"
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

      <VersionFooter collapsed={collapsed} />
    </aside>
  );
}

function NavLink({
  item,
  active,
  collapsed,
}: {
  item: (typeof NAV_ITEMS)[number];
  active: boolean;
  collapsed: boolean;
}) {
  const tooltipId = `navtip-${item.href.replace(/\W+/g, "-") || "root"}`;
  const linkRef = useRef<HTMLAnchorElement>(null);
  const [tooltipPos, setTooltipPos] = useState<{ top: number; left: number } | null>(null);

  // The collapsed-state tooltip must visually escape the sidebar's own
  // bounds (it sits to the right of an icon-only rail), but the nav list it
  // lives in scrolls vertically (overflow-y-auto) and - per the CSS overflow
  // spec - anything positioned outside a scrolling ancestor's box otherwise
  // forces a horizontal scrollbar onto that ancestor. Rendering the tooltip
  // through a portal, positioned with `fixed` coordinates measured from the
  // trigger, keeps it visible without the nav ever needing to grow to
  // contain it (the nav's own overflow-x is hidden regardless, as a second,
  // independent safeguard against the same bug).
  const showTooltip = () => {
    if (!collapsed || !linkRef.current) return;
    const rect = linkRef.current.getBoundingClientRect();
    setTooltipPos({ top: rect.top + rect.height / 2, left: rect.right + 8 });
  };
  const hideTooltip = () => setTooltipPos(null);

  return (
    <Link
      ref={linkRef}
      href={item.href}
      data-tour={DATA_TOUR_BY_HREF[item.href]}
      aria-current={active ? "page" : undefined}
      aria-describedby={collapsed ? tooltipId : undefined}
      title={collapsed ? item.label : undefined}
      onMouseEnter={showTooltip}
      onMouseLeave={hideTooltip}
      onFocus={showTooltip}
      onBlur={hideTooltip}
      className="group relative flex items-center gap-3 rounded-full px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-2"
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
      <span
        aria-hidden="true"
        className="flex w-5 shrink-0 items-center justify-center text-base"
        style={!active ? { color: "var(--dt-text-muted)" } : undefined}
      >
        {item.icon}
      </span>
      {collapsed
        ? tooltipPos &&
          typeof document !== "undefined" &&
          createPortal(
            <span
              role="tooltip"
              id={tooltipId}
              className="pointer-events-none fixed z-50 -translate-y-1/2 whitespace-nowrap rounded-md bg-slate-900 px-2 py-1 text-xs text-white shadow-lg"
              style={{ top: tooltipPos.top, left: tooltipPos.left }}
            >
              {item.label}
            </span>,
            document.body,
          )
        : <span className="truncate">{item.label}</span>}
    </Link>
  );
}
