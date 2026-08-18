export default function Home() {
  return (
    <div className="mx-auto max-w-6xl px-6 py-10">
      <div
        className="rounded-xl p-8 text-white"
        style={{ background: "var(--dt-gradient-brand)" }}
      >
        <p className="text-sm uppercase tracking-wide opacity-90">Dijital Team</p>
        <h1 className="mt-1 text-2xl font-bold">Welcome to the Customer Portal</h1>
        <p className="mt-2 max-w-xl text-white/90">
          Sign-in, dashboard, assigned staff, and leave data land in Gate 2–4.
          This shell confirms the Gate 1 foundation (branding tokens, app
          routing) is in place.
        </p>
      </div>
    </div>
  );
}
