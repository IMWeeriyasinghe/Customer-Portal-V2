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

/**
 * Build/version metadata, inlined at `next build` time by the deploy
 * pipeline (docs: deployment versioning). `appVersion` falls back to the
 * repo-root VERSION value carried into the build; the rest are empty on a
 * plain local run. Nothing here is secret - it is shown in the footer and
 * compared against GET /api/v1/version to detect a frontend/API mismatch.
 */
export const buildInfo = {
  appVersion: process.env.NEXT_PUBLIC_APP_VERSION ?? "",
  gitSha: process.env.NEXT_PUBLIC_GIT_SHA ?? "",
  buildId: process.env.NEXT_PUBLIC_BUILD_ID ?? "",
  buildTime: process.env.NEXT_PUBLIC_BUILD_TIME ?? "",
  environment: process.env.NEXT_PUBLIC_ENVIRONMENT ?? "",
  // The deployment/release date, e.g. "2026-09-22" - supplied by the
  // release pipeline (RELEASE_DATE), never computed from the browser's
  // current date. Empty on a plain local run, same as the fields above.
  releaseDate: process.env.NEXT_PUBLIC_RELEASE_DATE ?? "",
};

/** Short "v2.1.0 · DEV · 77fceaf" style label for the footer. */
export function shortVersionLabel(): string {
  const parts: string[] = [];
  if (buildInfo.appVersion) parts.push(`v${buildInfo.appVersion}`);
  if (buildInfo.environment) parts.push(buildInfo.environment.replace(/^azure-/, "").toUpperCase());
  if (buildInfo.gitSha) parts.push(buildInfo.gitSha.slice(0, 7));
  return parts.join(" · ");
}

export function isEntraConfigured(): boolean {
  return Boolean(config.entraTenantId && config.entraClientId && config.entraApiScope);
}

/**
 * Compares two git commit SHAs for the deployment-mismatch check. The
 * frontend build is often inlined with only a short (e.g. 7-char) prefix
 * while the API's `/api/v1/version` always reports its full 40-char SHA -
 * an exact string comparison between the two would report a mismatch even
 * when both sides are built from the exact same commit. Case-insensitive,
 * and prefix-matches in whichever direction the two lengths differ so it
 * is correct regardless of which side (if either) was truncated.
 */
export function shaMatches(a: string, b: string): boolean {
  if (!a || !b) return false;
  const left = a.trim().toLowerCase();
  const right = b.trim().toLowerCase();
  return left === right || left.startsWith(right) || right.startsWith(left);
}
