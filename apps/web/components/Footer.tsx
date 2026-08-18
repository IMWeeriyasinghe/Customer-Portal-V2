export function Footer() {
  return (
    <footer
      className="mt-auto border-t px-6 py-4 text-center text-sm"
      style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-muted)" }}
    >
      © {new Date().getFullYear()} Dijital Team. Diji Customer Portal.
    </footer>
  );
}
