"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV_ITEMS = [
  { href: "/", label: "Dashboard" },
  { href: "/staff", label: "Assigned Staff" },
  { href: "/leave", label: "Leave" },
  { href: "/admin", label: "Admin" },
];

export function Header() {
  const pathname = usePathname();

  return (
    <header className="border-b" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-white)" }}>
      <div className="h-1 w-full" style={{ background: "var(--dt-gradient-brand)" }} />
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
        <span className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Dijital Team <span style={{ color: "var(--dt-brand-orange)" }}>Customer Portal</span>
        </span>
        <nav className="flex flex-wrap gap-1 text-sm" aria-label="Primary">
          {NAV_ITEMS.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname?.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className="rounded-full px-3 py-1.5 font-medium transition-colors"
                style={
                  active
                    ? {
                        background: "var(--dt-pill-active-bg)",
                        color: "var(--dt-pill-active-text)",
                        border: `1px solid var(--dt-pill-active-border)`,
                      }
                    : { color: "var(--dt-text-secondary)", border: "1px solid transparent" }
                }
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
