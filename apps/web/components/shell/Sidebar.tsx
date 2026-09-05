"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { hasAnyManagementPermission } from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { MenuIcon } from "./icons";
import { isNavItemActive, NAV_ITEMS } from "./navItems";
import { VersionFooter } from "./VersionFooter";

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
  const items = NAV_ITEMS.filter((item) => !item.managementOnly || showManagement);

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

      <nav aria-label="Primary" className="flex flex-1 flex-col gap-1 overflow-y-auto px-2 py-2">
        {items.map((item, index) => {
          const active = isNavItemActive(pathname, item.href);
          const showDividerBefore = item.managementOnly && index > 0;
          return (
            <div key={item.href}>
              {showDividerBefore && <hr className="my-2" style={{ borderColor: "var(--dt-border-base)" }} />}
              <NavLink item={item} active={active} collapsed={collapsed} />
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

  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      aria-describedby={collapsed ? tooltipId : undefined}
      title={collapsed ? item.label : undefined}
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
      {collapsed ? (
        <span
          role="tooltip"
          id={tooltipId}
          className="pointer-events-none absolute left-full top-1/2 z-50 ml-2 -translate-y-1/2 whitespace-nowrap rounded-md bg-slate-900 px-2 py-1 text-xs text-white opacity-0 shadow-lg transition-opacity duration-150 group-hover:opacity-100 group-focus-visible:opacity-100 motion-reduce:transition-none"
        >
          {item.label}
        </span>
      ) : (
        <span className="truncate">{item.label}</span>
      )}
    </Link>
  );
}
