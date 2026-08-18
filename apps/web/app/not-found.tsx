import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-md px-6 py-20 text-center">
      <h1 className="text-2xl font-bold" style={{ color: "var(--dt-text-primary)" }}>
        Page not found
      </h1>
      <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        The page you&apos;re looking for doesn&apos;t exist or has moved.
      </p>
      <Link
        href="/"
        className="mt-6 inline-block rounded-md px-4 py-2 text-sm font-medium text-white"
        style={{ background: "var(--dt-gradient-brand)" }}
      >
        Back to Dashboard
      </Link>
    </div>
  );
}
