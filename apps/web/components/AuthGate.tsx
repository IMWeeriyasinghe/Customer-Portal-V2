"use client";

import { useAuthContext } from "@/lib/AuthContext";
import { DevIdentitySelector } from "./DevIdentitySelector";
import { SignInButton } from "./SignInButton";

/**
 * Blocks rendering of `children` until the caller is authenticated —
 * either via real Entra sign-in, or (dev environments only) a selected
 * dev identity. Never fabricates a signed-in state (FLOW.md §14).
 */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const { mode, loading, devAuthAvailable, entraConfigured, devEmail, selectDevIdentity, error, retrySignIn } =
    useAuthContext();

  if (loading) {
    return <div className="mx-auto max-w-md px-6 py-16 text-center text-sm text-slate-500">Loading…</div>;
  }

  if (mode === "msal" || mode === "dev") {
    return <>{children}</>;
  }

  if (mode === "redirecting") {
    return (
      <div className="mx-auto max-w-md px-6 py-16 text-center text-sm text-slate-500">Signing in…</div>
    );
  }

  if (mode === "auth-retry") {
    return (
      <div className="mx-auto max-w-md space-y-4 px-6 py-16 text-center">
        <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Sign-in didn&apos;t complete
        </h1>
        <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
          {error ?? "We couldn't finish signing you in. This is usually temporary."}
        </p>
        <button
          type="button"
          onClick={retrySignIn}
          className="rounded-md px-4 py-2 text-sm font-medium text-white"
          style={{ background: "var(--dt-gradient-brand)" }}
        >
          Retry
        </button>
      </div>
    );
  }

  if (mode === "not-configured") {
    return (
      <div className="mx-auto max-w-md px-6 py-16 text-center">
        <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Sign-in is not configured
        </h1>
        <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          This environment has no Microsoft Entra app registration configured
          (NEXT_PUBLIC_ENTRA_TENANT_ID / NEXT_PUBLIC_ENTRA_CLIENT_ID /
          NEXT_PUBLIC_ENTRA_API_SCOPE), and the backend reports it is not a
          dev environment either. See docs/DELIVERY_STATUS.md.
        </p>
      </div>
    );
  }

  // mode === "unauthenticated": offer whichever sign-in paths are actually available.
  return (
    <div className="mx-auto max-w-md space-y-6 px-6 py-16 text-center">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Sign in required
      </h1>

      {entraConfigured && (
        <div>
          <p className="mb-3 text-sm" style={{ color: "var(--dt-text-muted)" }}>
            Sign in with your Dijital Team Microsoft account to continue.
          </p>
          <SignInButton />
        </div>
      )}

      {devAuthAvailable && (
        <div className="text-left">
          <DevIdentitySelector devEmail={devEmail} onSelect={selectDevIdentity} />
        </div>
      )}
    </div>
  );
}
