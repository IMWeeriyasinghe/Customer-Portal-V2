"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useAuthContext } from "./AuthContext";
import { api, ApiError, type Me } from "./api";
import { clearInteractiveAuthHint } from "./msal";
import { setStoredAppSessionId } from "./useAuth";

interface MeContextValue {
  me: Me | null;
  loading: boolean;
  /**
   * The error from the most recent failed /me fetch, or null if the last
   * fetch succeeded (or none has completed yet). Exposed so a consumer
   * that needs to distinguish a 401 (session/auth problem) from any other
   * failure - e.g. AdminView, which previously did this via its own
   * local getMe() call's catch block - can still do so after switching to
   * this shared context instead of fetching /me itself.
   */
  error: ApiError | null;
  /**
   * Re-fetch /me now. AdminView calls this after a role / permission
   * mutation that targets the *current* user, so the nav and Overview
   * update to the new effective permissions without a full-page reload.
   */
  refetchMe: () => void;
}

const MeContext = createContext<MeContextValue>({
  me: null,
  loading: true,
  error: null,
  refetchMe: () => {},
});

/**
 * The signed-in user's /me record, fetched once per app/provider mount
 * (or again on an auth-identity change - see the effect's dependency
 * array) and shared by every consumer via this context - the app shell
 * (sidebar role-gating, user menu) and every page that needs `me`
 * (Dashboard/Leave/Staff/Admin) all read from here now, instead of each
 * independently calling api.getMe() a second time on top of this
 * provider's own fetch (previously up to 2x /api/v1/me per page load).
 */
export function MeProvider({ children }: { children: React.ReactNode }) {
  const { headers, loading: authLoading, viewAsKey, setViewAsKey } = useAuthContext();
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ApiError | null>(null);
  const [refetchTick, setRefetchTick] = useState(0);

  const refetchMe = useCallback(() => setRefetchTick((n) => n + 1), []);

  useEffect(() => {
    if (authLoading) return;
    if (!headers) {
      setMe(null);
      setError(null);
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    api
      .getMe(headers)
      .then((m) => {
        if (cancelled) return;
        setMe(m);
        setError(null);
        // Remember the resolved application-session id (for signOut targeting)
        // and mark the interactive-sign-in hint consumed - the API has now
        // seen this session at least once.
        setStoredAppSessionId(m.app_session_id ?? null);
        clearInteractiveAuthHint();
        // Self-heals a stale sessionStorage key (UAT Round 3 §6): if we
        // sent a key but the server reports no active session for it
        // (already expired, or ended from elsewhere), stop sending it -
        // a "lost" client state always recovers from the server's
        // authoritative status rather than getting stuck.
        if (viewAsKey && !m.viewing_as) {
          setViewAsKey(null);
        }
      })
      .catch((err) => {
        if (cancelled) return;
        setMe(null);
        setError(err instanceof ApiError ? err : new ApiError(0, "Could not load user", "unknown"));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [headers, authLoading, viewAsKey, setViewAsKey, refetchTick]);

  return (
    <MeContext.Provider value={{ me, loading, error, refetchMe }}>{children}</MeContext.Provider>
  );
}

export function useMe(): MeContextValue {
  return useContext(MeContext);
}
