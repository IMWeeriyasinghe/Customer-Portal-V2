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
    if (accounts.length === 0) {
      setToken(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    instance
      .acquireTokenSilent({ ...loginRequest, account: accounts[0] })
      .then((result) => {
        setToken(result.accessToken);
        setError(null);
      })
      .catch((err) => {
        setToken(null);
        setError(err instanceof Error ? err.message : "Could not acquire an access token");
      })
      .finally(() => setLoading(false));
  }, [instance, accounts]);

  return { token, loading, error };
}
