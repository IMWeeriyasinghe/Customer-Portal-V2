"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type AuthHeaders, type PublicConfig } from "./api";
import { isEntraConfigured } from "./config";
import { getStoredDevIdentity, setStoredDevIdentity } from "./devIdentity";
import { getSessionHints, signOutRedirect, startInteractiveSignIn } from "./msal";
import { useAccessToken } from "./useAccessToken";
import { getStoredViewAsKey, setStoredViewAsKey } from "./viewAsStorage";

// The current application-session id (user_sessions.id) as last reported by
// /me - stored in sessionStorage so signOut() can end exactly this session
// and it survives a same-tab reload. Never a secret.
const APP_SESSION_KEY = "cpv2:app-session-id";
export function setStoredAppSessionId(id: string | null): void {
  try {
    if (id) sessionStorage.setItem(APP_SESSION_KEY, id);
    else sessionStorage.removeItem(APP_SESSION_KEY);
  } catch {
    /* storage disabled - the header just won't be sent */
  }
}
function getStoredAppSessionId(): string | null {
  try {
    return sessionStorage.getItem(APP_SESSION_KEY);
  } catch {
    return null;
  }
}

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
  const [viewAsKey, setViewAsKeyState] = useState<string | null>(null);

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
    setViewAsKeyState(getStoredViewAsKey());
    return () => {
      cancelled = true;
    };
  }, []);

  const selectDevIdentity = useCallback((email: string | null) => {
    setStoredDevIdentity(email);
    setDevEmailState(email);
  }, []);

  /**
   * Sets (or clears) the active View-As session key - persisted to
   * sessionStorage so it survives a refresh in this tab (UAT Round 3
   * §6). Every subsequent api.* call automatically carries it via
   * `headers` below until this is cleared (Exit View, a self-healing
   * clear when the server reports the header didn't resolve, or
   * sign-out).
   */
  const setViewAsKey = useCallback((key: string | null) => {
    setStoredViewAsKey(key);
    setViewAsKeyState(key);
  }, []);

  const retrySignIn = useCallback(() => {
    void startInteractiveSignIn();
  }, []);

  const loading = tokenStatus === "loading" || configLoading;
  const devAuthAvailable = publicConfig?.dev_auth_enabled ?? false;
  const entraConfigured = isEntraConfigured();

  // Stable object identity across renders unless the actual auth value
  // changes - a fresh object literal every render (the previous shape of
  // this hook) makes every effect keyed on `headers` re-fire on every
  // unrelated re-render, which shows up as redundant refetches
  // everywhere headers is a dependency (e.g. the employee photo proxy -
  // see docs/qa/CORE_UI_PARITY.md "avoid repeated upstream requests").
  const headers = useMemo((): AuthHeaders => {
    if (loading) return null;
    let base: AuthHeaders = null;
    if (token) {
      base = { Authorization: `Bearer ${token}` };
      // Session/sign-in audit HINTS (never authoritative - the API trusts a
      // real auth_time/sid claim over these). Only for the real-token path.
      const h = getSessionHints();
      base["X-Auth-Event"] = h.authEvent;
      if (h.authTime != null) base["X-Auth-Time"] = String(h.authTime);
      if (h.sid) base["X-Id-Sid"] = h.sid;
    } else if (devAuthAvailable && devEmail) {
      base = { "X-Dev-User-Email": devEmail };
    }
    if (!base) return null;
    const appSessionId = getStoredAppSessionId();
    if (appSessionId) base["X-App-Session"] = appSessionId;
    // The View-As header is request-scoped, not identity-scoped - it
    // rides along on every call once set, but a request from a tab that
    // never received the key (or after Exit View) simply omits it,
    // resolving as the caller's own real scope (app/api/deps.py).
    return viewAsKey ? { ...base, "X-View-As-Session": viewAsKey } : base;
  }, [loading, token, devAuthAvailable, devEmail, viewAsKey]);

  let mode: AuthMode = "loading";

  if (!loading) {
    if (token) {
      mode = "msal";
    } else if (devAuthAvailable && devEmail) {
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
    // Best-effort: tell the API to close THIS application session (Phase 6
    // auth.session_ended, reason "logout"). Passing the id closes exactly this
    // session, not every open session the user has on other devices.
    // Fire-and-forget - a logout must never appear to fail.
    if (headers) {
      void api.endAppSession(headers, getStoredAppSessionId() ?? undefined).catch(() => {});
    }
    setStoredAppSessionId(null);
    setViewAsKey(null);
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
    viewAsKey,
    setViewAsKey,
  };
}
