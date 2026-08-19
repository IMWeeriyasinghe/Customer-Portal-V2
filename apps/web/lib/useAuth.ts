"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type AuthHeaders, type PublicConfig } from "./api";
import { isEntraConfigured } from "./config";
import { getStoredDevIdentity, setStoredDevIdentity } from "./devIdentity";
import { signOutRedirect, startInteractiveSignIn } from "./msal";
import { useAccessToken } from "./useAccessToken";

export type AuthMode =
  | "loading"
  | "msal"
  | "dev"
  | "unauthenticated"
  | "not-configured"
  // MSAL could not silently acquire a token (timed out / a transient
  // error / an interaction is already in flight) - distinct from both
  // "unauthenticated" (never signed in) and a server-confirmed expired
  // session, so the UI can offer a Retry action instead of silently
  // looping back to "Sign in with Microsoft" or claiming the session
  // expired.
  | "auth-retry"
  // A page navigation just started (loginRedirect/acquireTokenRedirect in
  // flight) - render a loading state, not an error.
  | "redirecting";

/**
 * Unified auth state for the whole app: a real Entra token when signed in
 * via MSAL, OR (dev environments only, per the server's own /api/v1/config
 * — never assumed client-side) the dev identity selector's chosen user.
 * Every api.* call takes the `headers` this returns and fails closed (401)
 * if it's null — there is no third, unauthenticated path.
 */
export function useAuth() {
  const { token, status: tokenStatus, message: tokenMessage } = useAccessToken();
  const [publicConfig, setPublicConfig] = useState<PublicConfig | null>(null);
  const [configLoading, setConfigLoading] = useState(true);
  const [devEmail, setDevEmailState] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getPublicConfig()
      .then((cfg) => {
        if (!cancelled) setPublicConfig(cfg);
      })
      .catch(() => {
        if (!cancelled) setPublicConfig({ environment: "unknown", dev_auth_enabled: false });
      })
      .finally(() => {
        if (!cancelled) setConfigLoading(false);
      });
    setDevEmailState(getStoredDevIdentity());
    return () => {
      cancelled = true;
    };
  }, []);

  const selectDevIdentity = useCallback((email: string | null) => {
    setStoredDevIdentity(email);
    setDevEmailState(email);
  }, []);

  const retrySignIn = useCallback(() => {
    void startInteractiveSignIn();
  }, []);

  const loading = tokenStatus === "loading" || configLoading;
  const devAuthAvailable = publicConfig?.dev_auth_enabled ?? false;
  const entraConfigured = isEntraConfigured();

  let headers: AuthHeaders = null;
  let mode: AuthMode = "loading";

  if (!loading) {
    if (token) {
      headers = { Authorization: `Bearer ${token}` };
      mode = "msal";
    } else if (devAuthAvailable && devEmail) {
      headers = { "X-Dev-User-Email": devEmail };
      mode = "dev";
    } else if (tokenStatus === "interactive-redirect-started") {
      mode = "redirecting";
    } else if (tokenStatus === "timed-out" || tokenStatus === "error" || tokenStatus === "interaction-in-progress") {
      mode = "auth-retry";
    } else if (devAuthAvailable || entraConfigured) {
      mode = "unauthenticated";
    } else {
      mode = "not-configured";
    }
  }

  /** Signs out of whichever identity is currently active - dev selector or real MSAL account. */
  function signOut() {
    if (mode === "dev") {
      selectDevIdentity(null);
    } else {
      void signOutRedirect();
    }
  }

  return {
    headers,
    loading,
    mode,
    error: tokenMessage,
    devAuthAvailable,
    devEmail,
    selectDevIdentity,
    entraConfigured,
    retrySignIn,
    signOut,
  };
}
