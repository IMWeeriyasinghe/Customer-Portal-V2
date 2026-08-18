"use client";

import { useEffect, useState } from "react";
import { useMsal } from "@azure/msal-react";
import { loginRequest } from "./msal";

/**
 * Silently acquires an Entra access token for the signed-in account.
 * Returns null while unauthenticated or loading — callers must treat null
 * as "cannot call the API yet", never fall back to an unauthenticated
 * request (FLOW.md §5: Entra authenticates, the API always enforces).
 */
export function useAccessToken(): { token: string | null; loading: boolean; error: string | null } {
  const { instance, accounts } = useMsal();
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    const acquire =
      accounts.length === 0
        ? Promise.resolve(null)
        : instance.acquireTokenSilent({ ...loginRequest, account: accounts[0] }).then((r) => r.accessToken);

    acquire
      .then((accessToken) => {
        if (cancelled) return;
        setToken(accessToken);
        setError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        setToken(null);
        setError(err instanceof Error ? err.message : "Could not acquire an access token");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [instance, accounts]);

  return { token, loading, error };
}
