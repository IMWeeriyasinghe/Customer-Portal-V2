"use client";

import { useEffect, useState } from "react";
import type { AccountInfo } from "@azure/msal-browser";
import { loginRequest, msalInstance } from "./msal";

/**
 * Silently acquires an Entra access token for the signed-in account.
 * Returns null while unauthenticated or loading — callers must treat null
 * as "cannot call the API yet", never fall back to an unauthenticated
 * request (FLOW.md §5: Entra authenticates, the API always enforces).
 *
 * Uses the msalInstance singleton directly (lib/msal.ts) rather than the
 * @azure/msal-react useMsal() hook, so this hook is safe to call even
 * when no MsalProvider is mounted (i.e. Entra isn't configured at all —
 * see AuthProvider.tsx) — it simply returns no token in that case.
 */
export function useAccessToken(): { token: string | null; loading: boolean; error: string | null } {
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    if (!msalInstance) {
      setLoading(false);
      return;
    }

    async function acquire() {
      await msalInstance!.initialize();
      // Completes any pending redirect login before checking accounts.
      await msalInstance!.handleRedirectPromise().catch(() => null);

      const accounts: AccountInfo[] = msalInstance!.getAllAccounts();
      if (accounts.length === 0) {
        return null;
      }
      const result = await msalInstance!.acquireTokenSilent({ ...loginRequest, account: accounts[0] });
      return result.accessToken;
    }

    acquire()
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
  }, []);

  return { token, loading, error };
}
