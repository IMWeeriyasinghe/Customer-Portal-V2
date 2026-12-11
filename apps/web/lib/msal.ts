import {
  AccountInfo,
  BrowserAuthError,
  Configuration,
  InteractionRequiredAuthError,
  PublicClientApplication,
} from "@azure/msal-browser";
import { config, isEntraConfigured } from "./config";

const REDIRECT_URI = typeof window !== "undefined" ? window.location.origin : undefined;

export const msalConfig: Configuration = {
  auth: {
    clientId: config.entraClientId,
    authority: config.entraTenantId ? `https://login.microsoftonline.com/${config.entraTenantId}` : undefined,
    redirectUri: REDIRECT_URI,
  },
  cache: {
    cacheLocation: "sessionStorage",
  },
};

export const loginRequest = {
  scopes: config.entraApiScope ? [config.entraApiScope] : [],
};

function log(message: string, ...args: unknown[]) {
  // Sanitized diagnostics only - never a token or personal claim value.
  if (typeof window !== "undefined") {
    console.debug(`[msal] ${message}`, ...args);
  }
}

// A single MSAL instance for the whole app (msal-browser's documented
// pattern) — only constructed client-side (MSAL needs window/crypto) AND
// only when a real Entra app registration is actually configured; an
// empty clientId would otherwise construct an unusable/erroring instance.
// This is a genuine module-level singleton: it survives React re-renders,
// React 19/Next dev Strict-Mode's intentional double-effect-invocation,
// and Fast Refresh, because module state (not component/hook state) is
// what's shared here.
export const msalInstance =
  typeof window !== "undefined" && isEntraConfigured() ? new PublicClientApplication(msalConfig) : null;

// --- Singleton init + redirect handling ------------------------------------
//
// initialize() and handleRedirectPromise() must each run exactly once for
// the whole page lifetime. Calling handleRedirectPromise() a second time
// concurrently with the first (which is exactly what React Strict Mode's
// double effect-invocation causes if this lived inside a component's
// useEffect) is a well-documented source of MSAL's "interaction_in_progress"
// and "timed_out" errors surfacing as unhandled rejections. Caching the
// promise at module scope, not component scope, means every caller
// (however many components/renders ask) awaits the SAME in-flight or
// already-settled operation.
let readyPromise: Promise<AccountInfo | null> | null = null;

// Set true right after handleRedirectPromise() returns a fresh account;
// consumed once by getSessionHints(). A page-load that resolves an existing
// cached account (silent) leaves it false.
let lastAuthWasInteractive = false;

/**
 * Session hints for the API's session/sign-in audit. These are HINTS ONLY -
 * the API treats a trusted `auth_time` / `sid` claim as authoritative and uses
 * `authEvent` only to bias the decision when no such claim is present.
 *
 * - authEvent: "interactive" for the first call after an interactive redirect
 *   sign-in this page-load, "renew" otherwise (a silent-token page load).
 * - authTime / sid: read straight from the active account's ID-token claims
 *   (MSAL always caches these), when present.
 */
export function getSessionHints(): { authEvent: "interactive" | "renew"; authTime?: number; sid?: string } {
  const claims = (msalInstance?.getActiveAccount()?.idTokenClaims ?? {}) as Record<string, unknown>;
  const authTime = typeof claims.auth_time === "number" ? claims.auth_time : undefined;
  const sid = typeof claims.sid === "string" ? claims.sid : undefined;
  return { authEvent: lastAuthWasInteractive ? "interactive" : "renew", authTime, sid };
}

/** Called once the app has made its first authenticated call after a sign-in. */
export function clearInteractiveAuthHint(): void {
  lastAuthWasInteractive = false;
}

export function ensureMsalReady(): Promise<AccountInfo | null> {
  if (!msalInstance) {
    return Promise.resolve(null);
  }
  if (!readyPromise) {
    readyPromise = (async () => {
      log("initialize: start");
      await msalInstance.initialize();
      log("initialize: complete");

      log("handleRedirectPromise: start");
      const result = await msalInstance.handleRedirectPromise();
      log("handleRedirectPromise: complete", { accountReturned: Boolean(result?.account) });

      if (result?.account) {
        // A fresh interactive redirect sign-in just completed. Mark it so the
        // first API call can send `X-Auth-Event: interactive` (a hint - the
        // API still requires a trusted auth_time/sid claim to record a
        // confirmed interactive sign-in).
        lastAuthWasInteractive = true;
        msalInstance.setActiveAccount(result.account);
        return result.account;
      }

      const active = msalInstance.getActiveAccount();
      if (active) {
        return active;
      }

      const all = msalInstance.getAllAccounts();
      if (all.length > 0) {
        msalInstance.setActiveAccount(all[0]);
        return all[0];
      }

      return null;
    })().catch((err) => {
      // A failed redirect-handling attempt must not permanently wedge the
      // app in a broken state - clear the cached promise so a page
      // reload (the standard recovery path) can retry cleanly, and
      // report null rather than rethrow into every caller.
      log("ensureMsalReady: failed", err instanceof Error ? err.name : err);
      readyPromise = null;
      return null;
    });
  }
  return readyPromise;
}

// --- Interaction guard -------------------------------------------------
//
// Never start a second interactive operation (loginRedirect /
// acquireTokenRedirect / loginPopup) while one is already in flight - MSAL
// itself throws BrowserAuthError("interaction_in_progress") for this, but
// only AFTER the damage (a confusing redirect loop / unhandled rejection)
// is already visible to the user. This flag is checked BEFORE ever
// starting one.
let interactionInProgress = false;

export function isInteractionInProgress(): boolean {
  return interactionInProgress;
}

/**
 * v2.31.0: the sign-in redirect returns to the exact page that started it
 * (e.g. an email deep link /leave?tab=approvals&request=<id>), query string
 * included - MSAL's navigateToLoginRequestUrl (default true) navigates back to
 * redirectStartPage after handleRedirectPromise().
 */
export function loginRedirectRequest(href: string) {
  return { ...loginRequest, redirectStartPage: href };
}

export async function startInteractiveSignIn(): Promise<void> {
  if (!msalInstance || interactionInProgress) {
    return;
  }
  interactionInProgress = true;
  log("startInteractiveSignIn: loginRedirect");
  try {
    await msalInstance.loginRedirect(loginRedirectRequest(window.location.href));
    // loginRedirect navigates the whole page away on success; if it
    // resolves without navigating (can happen in edge cases), fall
    // through to reset the guard below.
  } catch (err) {
    log("startInteractiveSignIn: failed", err instanceof Error ? err.name : err);
    throw err;
  } finally {
    interactionInProgress = false;
  }
}

/** Signs out of the active MSAL account and redirects to the post-logout page (defaults to this origin). */
export async function signOutRedirect(): Promise<void> {
  if (!msalInstance) return;
  const account = msalInstance.getActiveAccount() ?? undefined;
  await msalInstance.logoutRedirect({ account });
}

export type TokenResult =
  | { status: "ok"; token: string }
  | { status: "unauthenticated" }
  | { status: "interaction-in-progress" }
  | { status: "interactive-redirect-started" }
  | { status: "timed-out"; message: string }
  | { status: "error"; message: string };

/**
 * Acquires an API access token for the current account, silently. Never
 * loops: an interactive fallback is started at most once per call (guarded
 * by the module-level interaction flag), and every MSAL failure mode is
 * classified rather than collapsed into a single generic error - callers
 * must not treat every non-"ok" result as "session expired".
 */
export async function acquireApiToken(): Promise<TokenResult> {
  if (!msalInstance) {
    return { status: "unauthenticated" };
  }

  const account = await ensureMsalReady();
  if (!account) {
    return { status: "unauthenticated" };
  }

  if (interactionInProgress) {
    return { status: "interaction-in-progress" };
  }

  try {
    log("acquireTokenSilent: start");
    const result = await msalInstance.acquireTokenSilent({ ...loginRequest, account });
    log("acquireTokenSilent: success");
    return { status: "ok", token: result.accessToken };
  } catch (err) {
    if (err instanceof InteractionRequiredAuthError) {
      log("acquireTokenSilent: interaction required, starting one controlled redirect");
      if (!interactionInProgress) {
        interactionInProgress = true;
        try {
          await msalInstance.acquireTokenRedirect({ ...loginRequest, account });
        } finally {
          // acquireTokenRedirect navigates away on success; if we get
          // here without navigating, the guard must be released so a
          // later retry is possible.
          interactionInProgress = false;
        }
      }
      return { status: "interactive-redirect-started" };
    }

    if (err instanceof BrowserAuthError && err.errorCode === "interaction_in_progress") {
      return { status: "interaction-in-progress" };
    }

    if (err instanceof BrowserAuthError && err.errorCode === "timed_out") {
      log("acquireTokenSilent: timed out");
      return { status: "timed-out", message: err.message };
    }

    const message = err instanceof Error ? err.message : String(err);
    log("acquireTokenSilent: error", err instanceof Error ? err.name : err);
    return { status: "error", message };
  }
}
