import { Configuration, PublicClientApplication } from "@azure/msal-browser";
import { config, isEntraConfigured } from "./config";

export const msalConfig: Configuration = {
  auth: {
    clientId: config.entraClientId,
    authority: config.entraTenantId ? `https://login.microsoftonline.com/${config.entraTenantId}` : undefined,
    redirectUri: typeof window !== "undefined" ? window.location.origin : undefined,
  },
  cache: {
    cacheLocation: "sessionStorage",
  },
};

export const loginRequest = {
  scopes: config.entraApiScope ? [config.entraApiScope] : [],
};

// A single MSAL instance for the whole app (msal-browser's documented
// pattern) — only constructed client-side (MSAL needs window/crypto) AND
// only when a real Entra app registration is actually configured; an
// empty clientId would otherwise construct an unusable/erroring instance.
export const msalInstance =
  typeof window !== "undefined" && isEntraConfigured() ? new PublicClientApplication(msalConfig) : null;
