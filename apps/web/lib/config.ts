/**
 * Frontend runtime configuration (FLOW.md §9). All Entra/API values come
 * from build-time env vars — no secret ever belongs here (only the public
 * client ID, tenant ID, and API scope, which are not secrets by design in
 * the OAuth2 authorization-code-with-PKCE flow MSAL uses for SPAs).
 *
 * Real values require an Entra app registration (FLOW.md §17 — an
 * external, not-yet-confirmed deployment prerequisite). Until one exists,
 * these are empty and sign-in fails closed with a clear configuration
 * error rather than silently granting access (see lib/msal.ts).
 */
export const config = {
  apiBaseUrl: process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000",
  entraTenantId: process.env.NEXT_PUBLIC_ENTRA_TENANT_ID ?? "",
  entraClientId: process.env.NEXT_PUBLIC_ENTRA_CLIENT_ID ?? "",
  entraApiScope: process.env.NEXT_PUBLIC_ENTRA_API_SCOPE ?? "",
};

export function isEntraConfigured(): boolean {
  return Boolean(config.entraTenantId && config.entraClientId && config.entraApiScope);
}
