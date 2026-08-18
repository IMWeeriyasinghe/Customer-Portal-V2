import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    rules: {
      // This rule is React Compiler-oriented guidance (flags the standard
      // "fetch in useEffect" idiom entirely, including setLoading(true)
      // before starting a request). This project has not adopted the React
      // Compiler (create-next-app was run with --no-react-compiler), so the
      // rule's premise doesn't apply here; the data-fetching effects in
      // components/DashboardView.tsx, StaffTable.tsx, AdminView.tsx, and
      // lib/useAccessToken.ts already guard against stale updates with a
      // `cancelled` flag, which is the actual correctness concern.
      "react-hooks/set-state-in-effect": "off",
    },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
