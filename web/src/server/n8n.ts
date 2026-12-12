import "server-only";

import type { Actor } from "@/lib/actor";
import { config } from "@/server/config";

// The only write path (constitution XII): POST JSON to an n8n `ui-` webhook over the internal
// network with the shared key in X-Ytauto-Key. Answers are mapped to the normalized error object;
// n8n's own headers, stack traces and HTML never reach the browser (contracts/web-app.md).
export const WEBHOOKS = {
  decision: "ui/decision",
  action: "ui/action",
  settings: "ui/settings",
  operations: "ui/operations",
  stories: "ui/stories", // create, approve, send back or reject stories (FR-1722)
  violations: "ui/violations", // violation reports and lesson decisions (spec 029)
  users: "ui/users", // accounts: sign-up and the Operator's changes (FR-1719)
  echo: "ui/echo", // test stack only (WEB_ENABLE_TEST_ROUTES=1)
} as const;
export type WebhookName = keyof typeof WEBHOOKS;

export const N8N_TIMEOUT_MS = 15_000;

// Who did it (FR-1720): the signed-in account, taken from the server-side session (never from the browser),
// goes to n8n in this header as base64 of JSON. The ui- workflows pass it to web_actor_set() in the database,
// which stamps it on the events and approvals of that transaction.
export const ACTOR_HEADER = "X-Ytauto-Actor";

export function encodeActor(actor: Actor): string {
  return Buffer.from(JSON.stringify(actor), "utf8").toString("base64");
}

export type N8nAnswer = { status: number; body: Record<string, unknown> };

const fail = (status: number, code: string, message: string, retryable: boolean): N8nAnswer => ({
  status,
  body: { ok: false, code, message, retryable },
});

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** `actor`: the signed-in account making the change; null only where nobody is signed in (sign-up). */
export async function callWebhook(name: WebhookName, payload: unknown, actor: Actor | null, fetchImpl: typeof fetch = fetch): Promise<N8nAnswer> {
  const cfg = config();
  if (name === "echo" && cfg.WEB_ENABLE_TEST_ROUTES !== "1") {
    return fail(404, "not_found", "Not found.", false);
  }
  const url = `${cfg.N8N_INTERNAL_URL.replace(/\/$/, "")}/webhook/${WEBHOOKS[name]}`;

  let res: Response;
  try {
    res = await fetchImpl(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json", "X-Ytauto-Key": cfg.WEB_N8N_API_KEY,
        ...(actor ? { [ACTOR_HEADER]: encodeActor(actor) } : {}) },
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(N8N_TIMEOUT_MS),
      redirect: "manual",
      cache: "no-store",
    });
  } catch (err) {
    const timedOut = (err as Error).name === "TimeoutError";
    console.error(JSON.stringify({ level: "error", event: "n8n_unreachable", webhook: name, timeout: timedOut }));
    return fail(503, "orchestrator_unavailable",
      timedOut ? "n8n did not answer within 15 seconds. Check the result before trying again." : "n8n is not reachable. Nothing was changed.",
      true);
  }

  if (res.status === 401 || res.status === 403) {
    console.error(JSON.stringify({ level: "error", event: "n8n_auth_failed", webhook: name, status: res.status }));
    return fail(500, "orchestrator_auth_failed",
      "n8n refused the web application's key. Run scripts/setup-credentials.sh and restart web.", false);
  }
  if (res.status === 404) {
    return fail(503, "workflow_not_active", "The n8n workflow for this action is not active.", false);
  }

  const text = await res.text();
  let body: unknown;
  try {
    body = text ? JSON.parse(text) : {};
  } catch {
    body = undefined;
  }
  if (!isRecord(body)) {
    console.error(JSON.stringify({ level: "error", event: "n8n_bad_answer", webhook: name, status: res.status }));
    return fail(502, "orchestrator_error", "n8n gave an unexpected answer. Check the n8n execution log.", res.status >= 500);
  }
  // A ui- workflow answers with the normalized object itself; a workflow crash does not.
  if (res.status >= 500 && typeof body.code !== "string") {
    return fail(502, "orchestrator_error", "The n8n workflow failed. Check the n8n execution log.", true);
  }
  return { status: res.status, body };
}
