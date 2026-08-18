import Link from "next/link";

export function Header() {
  return (
    <header className="border-b" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-white)" }}>
      <div className="h-1 w-full" style={{ background: "var(--dt-gradient-brand)" }} />
      <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
        <span className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Dijital Team <span style={{ color: "var(--dt-brand-orange)" }}>Customer Portal</span>
        </span>
        <nav className="flex gap-6 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
          <Link href="/" className="hover:underline">Dashboard</Link>
          <Link href="/staff" className="hover:underline">Assigned Staff</Link>
          <Link href="/admin" className="hover:underline">Admin</Link>
        </nav>
      </div>
    </header>
  );
}
