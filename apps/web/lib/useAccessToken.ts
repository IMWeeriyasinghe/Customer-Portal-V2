"use client";

import { useEffect, useState } from "react";
import { acquireApiToken, msalInstance, type TokenResult } from "./msal";

export type AccessTokenStatus =
  | "loading"
  | "ok"
  | "unauthenticated"
  | "interaction-in-progress"
  | "interactive-redirect-started"
  | "timed-out"
  | "error";

/**
 * Silently acquires an Entra access token for the signed-in account, using
 * the module-level MSAL singleton (lib/msal.ts) so initialize()/
 * handleRedirectPromise() run exactly once for the whole page lifetime no
 * matter how many components mount (including React Strict Mode's
 * intentional double-invoke in dev).
 *
 * Every MSAL outcome is surfaced as a distinct `status` - callers must not
 * treat every non-"ok" status as "session expired" (FLOW.md §5: Entra
 * authenticates, the API always enforces; a failed *acquisition* is not
 * the same thing as a server-confirmed expired session).
 */
export function useAccessToken(): { token: string | null; status: AccessTokenStatus; message: string | null } {
  const [token, setToken] = useState<string | null>(null);
  const [status, setStatus] = useState<AccessTokenStatus>("loading");
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    if (!msalInstance) {
      setStatus("unauthenticated");
      return;
    }

    acquireApiToken().then((result: TokenResult) => {
      if (cancelled) return;

      switch (result.status) {
        case "ok":
          setToken(result.token);
          setStatus("ok");
          setMessage(null);
          break;
        case "timed-out":
          setToken(null);
          setStatus("timed-out");
          setMessage(result.message);
          break;
        case "error":
          setToken(null);
          setStatus("error");
          setMessage(result.message);
          break;
        default:
          setToken(null);
          setStatus(result.status);
          setMessage(null);
      }
    });

    return () => {
      cancelled = true;
    };
  }, []);

  return { token, status, message };
}
