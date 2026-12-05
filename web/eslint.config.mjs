import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

export default defineConfig([
  ...nextVitals,
  ...nextTs,
  globalIgnores([".next/**", "node_modules/**", "next-env.d.ts"]),
  {
    rules: {
      // Configuration reaches server code through src/server/config.ts only.
      "no-restricted-syntax": [
        "error",
        {
          selector: "MemberExpression[object.name='process'][property.name='env']",
          message: "Read environment variables through src/server/config.ts.",
        },
      ],
    },
  },
  {
    files: ["src/server/config.ts", "next.config.ts", "vitest.config.mts", "tests/**"],
    rules: { "no-restricted-syntax": "off" },
  },
]);
