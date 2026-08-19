"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { useAuthContext } from "./AuthContext";
import { api, type Me } from "./api";

interface MeContextValue {
  me: Me | null;
  loading: boolean;
}

const MeContext = createContext<MeContextValue>({ me: null, loading: true });

/**
 * The signed-in user's /me record, fetched once and shared by the app
 * shell (sidebar role-gating, user menu) - separate from each page's own
 * getMe() call (Dashboard/StaffTable/AdminView already fetch it themselves
 * for their own data needs and are left untouched, per this pass's
 * "don't redesign page interiors" scope).
 */
export function MeProvider({ children }: { children: React.ReactNode }) {
  const { headers, loading: authLoading, viewAsKey, setViewAsKey } = useAuthContext();
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (authLoading) return;
    if (!headers) {
      setMe(null);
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
        // Self-heals a stale sessionStorage key (UAT Round 3 §6): if we
        // sent a key but the server reports no active session for it
        // (already expired, or ended from elsewhere), stop sending it -
        // a "lost" client state always recovers from the server's
        // authoritative status rather than getting stuck.
        if (viewAsKey && !m.viewing_as) {
          setViewAsKey(null);
        }
      })
      .catch(() => {
        if (!cancelled) setMe(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [headers, authLoading, viewAsKey, setViewAsKey]);

  return <MeContext.Provider value={{ me, loading }}>{children}</MeContext.Provider>;
}

export function useMe(): MeContextValue {
  return useContext(MeContext);
}
