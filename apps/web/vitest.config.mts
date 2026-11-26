import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import path from "path";
import { fileURLToPath } from "url";

const dirname = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./vitest.setup.ts"],
    globals: true,
    pool: "threads",
    // The Windows CI box runs the whole suite single-threaded
    // (--no-file-parallelism); the heavier AdminView interaction tests
    // (server-driven tables + debounced search) brush the 5s default
    // under full-suite load though each passes comfortably in isolation.
    testTimeout: 15000,
    // e2e/ holds Playwright browser tests (run via `npm run test:e2e`),
    // not vitest specs - excluded here so vitest's default include glob
    // doesn't also try to load them as unit tests.
    exclude: ["**/node_modules/**", "e2e/**"],
  },
  resolve: {
    alias: {
      "@": dirname,
    },
  },
});
