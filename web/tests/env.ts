// Test configuration: fixed fake values, never real secrets.
export const TEST_ENV = {
  DATABASE_URL: "postgres://ytauto_web:test@postgres:5432/ytauto",
  N8N_INTERNAL_URL: "http://n8n:5678",
  N8N_EDITOR_URL: "http://localhost:5678",
  WEB_N8N_API_KEY: "a".repeat(64),
  WEB_SESSION_SECRET: "s".repeat(64),
  WEB_OPERATOR_PASSWORD_HASH: "",
  WEB_OPERATOR_USERNAME: "operator",
  WORK_ROOT: "/work",
};

export function applyTestEnv(overrides: Record<string, string> = {}): void {
  Object.assign(process.env, TEST_ENV, overrides);
}
