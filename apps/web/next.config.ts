import type { NextConfig } from "next";
import { validateApiOrigin } from "./lib/validateApiOrigin";

/**
 * `NEXT_PUBLIC_API_BASE_URL` is inlined into the browser bundle at
 * `next build` time (standard Next.js behavior for NEXT_PUBLIC_* vars) -
 * an App Service environment variable set AFTER the build has zero effect
 * on an already-built bundle. A local `.env.local` (gitignored, dev-only
 * convenience file, normally pointing at http://127.0.0.1:8010 for `next
 * dev`) takes precedence over `.env`/`.env.example` and, if left in place
 * while running `next build` for a non-local deployment, silently bakes
 * a loopback address into the production bundle instead of failing -
 * exactly what happened once during Azure Dev deployment (browser
 * evidence: every API request going to 127.0.0.1:8010, ERR_CONNECTION_REFUSED
 * for every real user).
 *
 * This check runs at `next build` time (NODE_ENV=production) and fails
 * the build hard rather than allowing a repeat. `next dev`
 * (NODE_ENV=development) is unaffected - the local loopback default is
 * intentional there. A local production-mode build/test against a local
 * backend remains possible via the explicit ALLOW_LOCAL_API_ORIGIN=true
 * opt-out - never set on any deployed environment. See
 * lib/validateApiOrigin.ts (and its tests) for the actual rules.
 */
validateApiOrigin(process.env.NEXT_PUBLIC_API_BASE_URL, {
  isProduction: process.env.NODE_ENV === "production",
  allowLocal: process.env.ALLOW_LOCAL_API_ORIGIN === "true",
});

const nextConfig: NextConfig = {
  // Standalone output for a minimal, self-contained Docker image
  // (apps/web/Dockerfile copies .next/standalone rather than node_modules).
  output: "standalone",
};

export default nextConfig;
