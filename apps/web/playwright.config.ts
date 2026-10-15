import { defineConfig, devices } from "@playwright/test";

/**
 * Real browser end-to-end tests, run against the already-running local
 * Dev servers (never started/managed by this config - see
 * docs/operations/DEPLOYMENT_RUNBOOK.md for exact startup commands). Uses the dev
 * identity selector (ENVIRONMENT=dev only, structurally impossible to
 * enable in UAT/Prod - see apps/api/app/core/dev_auth.py) to exercise
 * real role-based visibility without needing an interactive Entra login,
 * which no automated test runner can perform against a real IdP.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  expect: { timeout: 5_000 },
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
