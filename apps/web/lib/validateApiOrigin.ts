/**
 * Pure validation logic for NEXT_PUBLIC_API_BASE_URL, extracted from
 * next.config.ts so it's unit-testable (next.config.ts itself only runs
 * inside `next build`, which isn't something Vitest exercises). See
 * next.config.ts's call site for why this exists: a leftover local
 * .env.local value (http://127.0.0.1:8010) was once silently baked into
 * an Azure production bundle, breaking every browser request for real
 * users. This throws instead of silently accepting a bad value.
 */
export function validateApiOrigin(
  raw: string | undefined,
  opts: { isProduction: boolean; allowLocal: boolean }
): void {
  if (!opts.isProduction || opts.allowLocal) return;

  if (!raw || raw.trim() === "") {
    throw new Error(
      "NEXT_PUBLIC_API_BASE_URL is not set. A production build must be given the deployment " +
        "target's real API origin explicitly (e.g. the Azure App Service HTTPS hostname) - " +
        "there is no safe default. Set it in the build environment before running `next build`, " +
        "or set ALLOW_LOCAL_API_ORIGIN=true for a deliberate local production-mode test."
    );
  }

  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    throw new Error(`NEXT_PUBLIC_API_BASE_URL is not a valid URL: "${raw}".`);
  }

  if (parsed.protocol !== "https:") {
    throw new Error(
      `NEXT_PUBLIC_API_BASE_URL must use https:// for a production build, got "${raw}". ` +
        "Set ALLOW_LOCAL_API_ORIGIN=true only for a deliberate local http:// test."
    );
  }

  // URL.hostname keeps the brackets for an IPv6 literal (e.g. "[::1]"),
  // not the bare "::1" - compare against both forms.
  const hostname = parsed.hostname.toLowerCase();
  if (
    hostname === "127.0.0.1" ||
    hostname === "localhost" ||
    hostname === "::1" ||
    hostname === "[::1]" ||
    hostname === "0.0.0.0"
  ) {
    throw new Error(
      `NEXT_PUBLIC_API_BASE_URL resolves to a loopback address ("${raw}"), which the browser ` +
        "would interpret as the end user's own machine, not the deployed API. This is almost " +
        "certainly a leftover local .env.local value - set NEXT_PUBLIC_API_BASE_URL explicitly " +
        "for this build, or set ALLOW_LOCAL_API_ORIGIN=true only for a deliberate local test."
    );
  }

  if (parsed.pathname.replace(/\/+$/, "").length > 0) {
    throw new Error(
      `NEXT_PUBLIC_API_BASE_URL must be a bare origin with no path (got "${raw}") - request paths ` +
        'like "/api/v1/..." are appended to it directly; a path here would duplicate/corrupt every request URL.'
    );
  }
}
