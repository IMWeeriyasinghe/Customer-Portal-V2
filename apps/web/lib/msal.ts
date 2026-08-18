import { Configuration, PublicClientApplication } from "@azure/msal-browser";
import { config } from "./config";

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
// pattern) — only constructed client-side, since MSAL needs window/crypto.
export const msalInstance = typeof window !== "undefined" ? new PublicClientApplication(msalConfig) : null;
