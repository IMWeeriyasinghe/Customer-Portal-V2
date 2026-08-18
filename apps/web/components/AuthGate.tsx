"use client";

import { isEntraConfigured } from "@/lib/config";
import { AuthGateConfigured } from "./AuthGateConfigured";

/**
 * Blocks rendering of `children` until the user is signed in via Entra.
 * If no Entra app registration is configured yet (FLOW.md §17 — a
 * confirmed external prerequisite, not something this app can fabricate),
 * shows an explicit configuration notice instead of a fake "signed in"
 * state — never a debug bypass (FLOW.md §14).
 */
export function AuthGate({ children }: { children: React.ReactNode }) {
  if (!isEntraConfigured()) {
    return (
      <div className="mx-auto max-w-md px-6 py-16 text-center">
        <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Sign-in is not configured
        </h1>
        <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          This environment has no Microsoft Entra app registration configured
          (NEXT_PUBLIC_ENTRA_TENANT_ID / NEXT_PUBLIC_ENTRA_CLIENT_ID /
          NEXT_PUBLIC_ENTRA_API_SCOPE). See docs/DELIVERY_STATUS.md.
        </p>
      </div>
    );
  }

  return <AuthGateConfigured>{children}</AuthGateConfigured>;
}
