import "server-only";

import { z } from "zod";

// The only place that reads process.env (eslint enforces it). Parsed on first use, not at import,
// so `next build` needs no secrets. Error messages name the variables, never their values.
const Schema = z.object({
  DATABASE_URL: z.string().regex(/^postgres(ql)?:\/\//),
  N8N_INTERNAL_URL: z.url(),
  N8N_EDITOR_URL: z.url(),
  WEB_N8N_API_KEY: z.string().regex(/^[0-9a-f]{64}$/, "64 hex characters"),
  WEB_SESSION_SECRET: z.string().min(32),
  WEB_OPERATOR_PASSWORD_HASH: z.string().default(""),
  // The single Operator's sign-in name (not secret). Empty: sign-in refused until set-web-password.sh sets it.
  WEB_OPERATOR_USERNAME: z.string().trim().default(""),
  WORK_ROOT: z.string().startsWith("/").default("/work"),
  // The runbooks the Setup page shows (docs/runbooks, mounted read only; FR-1717).
  DOCS_DIR: z.string().startsWith("/").default("/docs/runbooks"),
  // Health probe of the renderer only (constitution XII); no other renderer endpoint is called.
  RENDERER_HEALTH_URL: z.url().default("http://renderer:8080/health"),
  // Test stack only: enables POST /api/test/echo (contracts/web-app.md "Test stack").
  WEB_ENABLE_TEST_ROUTES: z.enum(["0", "1"]).default("0"),
});

export type Config = z.infer<typeof Schema>;

let cached: Config | undefined;

export function config(): Config {
  if (cached) return cached;
  const parsed = Schema.safeParse(process.env);
  if (!parsed.success) {
    const fields = [...new Set(parsed.error.issues.map((i) => i.path.join(".")))].join(", ");
    throw new Error(`web configuration invalid or missing: ${fields}`);
  }
  cached = parsed.data;
  return cached;
}

export function resetConfigForTests(): void {
  cached = undefined;
}
