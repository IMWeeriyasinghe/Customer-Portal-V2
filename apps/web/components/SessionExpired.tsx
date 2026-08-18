"use client";

import { SignInButton } from "./SignInButton";
import { isEntraConfigured } from "@/lib/config";

/**
 * Shown when the API rejects an in-flight request with 401 even though we
 * believed we were authenticated — the Entra token (or dev identity) has
 * expired or been revoked server-side since the page loaded.
 */
export function SessionExpired({ onSignOutDev }: { onSignOutDev?: () => void }) {
  return (
    <div className="mx-auto max-w-md px-6 py-16 text-center">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Your session has expired
      </h1>
      <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Please sign in again to continue.
      </p>
      <div className="mt-6 flex justify-center">
        {onSignOutDev ? (
          <button
            type="button"
            onClick={onSignOutDev}
            className="rounded-md px-4 py-2 text-sm font-medium text-white"
            style={{ background: "var(--dt-gradient-brand)" }}
          >
            Choose a dev identity again
          </button>
        ) : isEntraConfigured() ? (
          <SignInButton />
        ) : null}
      </div>
    </div>
  );
}
