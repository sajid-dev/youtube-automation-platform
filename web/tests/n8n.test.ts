import { beforeEach, describe, expect, it, vi } from "vitest";

import { applyTestEnv, TEST_ENV } from "./env";

applyTestEnv();
const { callWebhook } = await import("@/server/n8n");
const { resetConfigForTests } = await import("@/server/config");

const answer = (status: number, body: string) => vi.fn<typeof fetch>(async () => new Response(body, { status }));

describe("n8n client", () => {
  beforeEach(() => {
    applyTestEnv({ WEB_ENABLE_TEST_ROUTES: "0" });
    resetConfigForTests();
    vi.spyOn(console, "error").mockImplementation(() => undefined);
  });

  it("posts JSON to the internal webhook URL with the key header", async () => {
    const f = answer(200, '{"ok":true,"approval_id":17}');
    const res = await callWebhook("decision", { a: 1 }, null, f);
    expect(res).toEqual({ status: 200, body: { ok: true, approval_id: 17 } });
    const [url, init] = f.mock.calls[0]!;
    expect(url).toBe("http://n8n:5678/webhook/ui/decision");
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string>)["X-Ytauto-Key"]).toBe(TEST_ENV.WEB_N8N_API_KEY);
    expect(init?.body).toBe('{"a":1}');
    expect(init?.signal).toBeInstanceOf(AbortSignal);
  });

  it("sends the signed-in account as base64 JSON in X-Ytauto-Actor, and no header without one", async () => {
    const f = answer(200, '{"ok":true}');
    const actor = { kind: "user" as const, username: "ana", display_name: "Ana Núñez", user_id: 7 };
    await callWebhook("settings", {}, actor, f);
    const sent = (f.mock.calls[0]![1]?.headers as Record<string, string>)["X-Ytauto-Actor"]!;
    expect(sent).toMatch(/^[A-Za-z0-9+/]+=*$/);
    expect(JSON.parse(Buffer.from(sent, "base64").toString("utf8"))).toEqual(actor);
    await callWebhook("settings", {}, null, f);
    expect(f.mock.calls[1]![1]?.headers).not.toHaveProperty("X-Ytauto-Actor");
  });

  it("passes the workflow's normalized errors through", async () => {
    const res = await callWebhook("decision", {}, null, answer(409, '{"ok":false,"code":"hash_mismatch","message":"m","retryable":false}'));
    expect(res.status).toBe(409);
    expect(res.body.code).toBe("hash_mismatch");
  });

  it("maps n8n down to 503 orchestrator_unavailable", async () => {
    const down = vi.fn<typeof fetch>(async () => { throw new TypeError("fetch failed"); });
    const res = await callWebhook("action", {}, null, down);
    expect(res).toEqual({ status: 503, body: expect.objectContaining({ ok: false, code: "orchestrator_unavailable", retryable: true }) });
  });

  it("maps a timeout to 503 and says to check the result", async () => {
    const slow = vi.fn<typeof fetch>(async () => { throw new DOMException("t", "TimeoutError"); });
    const res = await callWebhook("action", {}, null, slow);
    expect(res.status).toBe(503);
    expect(String(res.body.message)).toMatch(/15 seconds/);
  });

  it("maps a refused key to 500 orchestrator_auth_failed and never echoes n8n's body", async () => {
    for (const status of [401, 403]) {
      const res = await callWebhook("settings", {}, null, answer(status, "Authorization data is wrong! <stack>"));
      expect(res.status).toBe(500);
      expect(res.body.code).toBe("orchestrator_auth_failed");
      expect(JSON.stringify(res.body)).not.toContain("stack");
    }
  });

  it("maps a missing workflow to 503 workflow_not_active", async () => {
    const res = await callWebhook("action", {}, null, answer(404, '{"code":404,"message":"not registered"}'));
    expect(res).toEqual({ status: 503, body: expect.objectContaining({ code: "workflow_not_active" }) });
  });

  it("maps crashes and non-JSON answers to 502 orchestrator_error", async () => {
    expect((await callWebhook("action", {}, null, answer(500, '{"message":"Error in workflow"}'))).body.code).toBe("orchestrator_error");
    expect((await callWebhook("action", {}, null, answer(200, "<html>oops</html>"))).status).toBe(502);
    expect((await callWebhook("action", {}, null, answer(200, "[1,2]"))).status).toBe(502);
  });

  it("refuses the echo webhook unless test routes are enabled", async () => {
    const f = answer(200, "{}");
    expect((await callWebhook("echo", {}, null, f)).status).toBe(404);
    expect(f).not.toHaveBeenCalled();
    applyTestEnv({ WEB_ENABLE_TEST_ROUTES: "1" });
    resetConfigForTests();
    expect((await callWebhook("echo", {}, null, f)).status).toBe(200);
    expect(f.mock.calls[0]![0]).toBe("http://n8n:5678/webhook/ui/echo");
  });
});
