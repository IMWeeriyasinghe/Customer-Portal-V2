"use client";

import type { ApiErrorCode } from "@/lib/api";
import { isEntraConfigured } from "@/lib/config";
import { SignInButton } from "./SignInButton";

const CONFIG_ERROR_CODES: ApiErrorCode[] = [
  "not_configured",
  "invalid_audience",
  "invalid_issuer",
  "invalid_token",
  "missing_scope",
  "missing_object_id",
  "malformed_token",
  "no_matching_key",
  "jwks_unavailable",
  "missing_bearer_token",
];

/**
 * Renders the right message for a 401/network failure a data-fetching
 * component received - never a single "Your session has expired" for
 * every case (FLOW.md: authentication configuration errors, an
 * unknown/deactivated user, a genuinely expired session, and the API
 * being unreachable are all different situations with different, honest
 * user-facing copy and different recovery actions).
 */
export function AuthErrorState({
  errorCode,
  message,
  mode,
  onSignOutDev,
  onRetry,
}: {
  errorCode: ApiErrorCode;
  message?: string;
  mode: "msal" | "dev" | string;
  onSignOutDev?: () => void;
  onRetry?: () => void;
}) {
  if (errorCode === "network_unavailable") {
    return (
      <StateBlock
        title="Could not reach the API"
        message={message ?? "The API is not responding. Check that it is running and reachable."}
      >
        {onRetry && <RetryButton onRetry={onRetry} />}
      </StateBlock>
    );
  }

  if (CONFIG_ERROR_CODES.includes(errorCode)) {
    return (
      <StateBlock
        title="Authentication configuration error"
        message={
          message ?? "The API rejected this sign-in because of a server-side authentication configuration issue."
        }
      >
        <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Signing in again will not fix this — it needs a configuration change on the API.
        </p>
      </StateBlock>
    );
  }

  if (errorCode === "unknown_dev_user") {
    return (
      <StateBlock title="Unknown dev identity" message={message ?? "That dev identity no longer exists."}>
        {onSignOutDev && <DevSwitchButton onClick={onSignOutDev} />}
      </StateBlock>
    );
  }

  // expired_token, account_deactivated, not_signed_in, and any
  // unclassified 401 fall back to the genuine "please sign in again" state.
  return (
    <StateBlock title="Your session has expired" message="Please sign in again to continue.">
      {onSignOutDev ? <DevSwitchButton onClick={onSignOutDev} /> : mode !== "dev" && isEntraConfigured() ? <SignInButton /> : null}
    </StateBlock>
  );
}

function StateBlock({
  title,
  message,
  children,
}: {
  title: string;
  message: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="mx-auto max-w-md space-y-4 px-6 py-16 text-center">
      <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        {title}
      </h1>
      <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
        {message}
      </p>
      {children && <div className="flex justify-center">{children}</div>}
    </div>
  );
}

function RetryButton({ onRetry }: { onRetry: () => void }) {
  return (
    <button
      type="button"
      onClick={onRetry}
      className="rounded-md px-4 py-2 text-sm font-medium text-white"
      style={{ background: "var(--dt-gradient-brand)" }}
    >
      Retry
    </button>
  );
}

function DevSwitchButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="rounded-md px-4 py-2 text-sm font-medium text-white"
      style={{ background: "var(--dt-gradient-brand)" }}
    >
      Choose a dev identity again
    </button>
  );
}
