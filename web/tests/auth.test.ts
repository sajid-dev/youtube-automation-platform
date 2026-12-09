import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { applyTestEnv, TEST_ENV } from "./env";

applyTestEnv();

// No database in unit tests: no account exists (tests/accounts.test.ts covers accounts).
vi.mock("@/server/queries/users", () => ({
  getWebUser: async () => null,
  findWebUserForLogin: async () => null,
  listWebUsers: async () => [],
}));
vi.mock("@/server/queries/profile", () => ({ operatorDisplayName: async () => null }));

const { safeNextPath } = await import("@/lib/redirect");
const { isSameOrigin } = await import("@/server/http");
const session = await import("@/server/session");
const auth = await import("@/server/auth");
const { resetConfigForTests } = await import("@/server/config");
const { proxy } = await import("@/proxy");
const { hashPassword } = await import("@/server/password");
const loginRoute = await import("@/app/api/login/route");
const logoutRoute = await import("@/app/api/logout/route");

const SECRET = TEST_ENV.WEB_SESSION_SECRET;
const BASE = "http://localhost:3000";

function req(path: string, init: { method?: string; headers?: Record<string, string>; body?: string } = {}) {
  return new NextRequest(`${BASE}${path}`, {
    method: init.method ?? "GET",
    headers: { host: "localhost:3000", ...init.headers },
    body: init.body,
  });
}

async function cookieFor(now = Date.now()) {
  return `${session.SESSION_COOKIE}=${await session.sealSession(SECRET, now)}`;
}

describe("session cookie", () => {
  it("round-trips and rejects tampering, a wrong secret, and idle expiry", async () => {
    const now = Date.now();
    const seal = await session.sealSession(SECRET, now);
    expect(await session.readSession(seal, SECRET, now)).toMatchObject({ v: 2, sub: "operator" });
    expect(await session.readSession(`${seal.slice(0, -2)}xx`, SECRET, now)).toBeNull();
    expect(await session.readSession(seal, "t".repeat(64), now)).toBeNull();
    expect(await session.readSession(seal, SECRET, now + 12 * 3600 * 1000 + 1)).toBeNull();
    expect(await session.readSession(undefined, SECRET)).toBeNull();
    expect(await session.readSession("garbage", SECRET)).toBeNull();
  });

  it("refreshes after five minutes of use", async () => {
    const now = Date.now();
    const s = (await session.readSession(await session.sealSession(SECRET, now), SECRET, now))!;
    expect(session.needsRefresh(s, now + 60_000)).toBe(false);
    expect(session.needsRefresh(s, now + 6 * 60_000)).toBe(true);
  });

  it("uses HttpOnly, SameSite=Strict, Path=/ and a 12-hour lifetime", () => {
    expect(session.SESSION_COOKIE_OPTIONS).toMatchObject({ httpOnly: true, sameSite: "strict", path: "/", maxAge: 43200 });
  });
});

describe("origin check", () => {
  const post = (headers: Record<string, string>) => new Request(`${BASE}/api/actions`, { method: "POST", headers });
  it("accepts only the app's own origin", () => {
    expect(isSameOrigin(post({ host: "localhost:3000", origin: "http://localhost:3000" }))).toBe(true);
    expect(isSameOrigin(post({ host: "localhost:3000", origin: "http://evil.example" }))).toBe(false);
    expect(isSameOrigin(post({ host: "localhost:3000", origin: "http://localhost:3001" }))).toBe(false);
    expect(isSameOrigin(post({ host: "localhost:3000", origin: "null" }))).toBe(false);
    expect(isSameOrigin(post({ host: "localhost:3000" }))).toBe(false);
  });
});

describe("post-login redirect", () => {
  it("allows only local paths", () => {
    expect(safeNextPath("/videos/3?x=1")).toBe("/videos/3?x=1");
    for (const bad of ["//evil.example", "https://evil.example", "/\\evil.example", "videos", "/login", "/api/actions", 42]) {
      expect(safeNextPath(bad)).toBe("/");
    }
  });
});

describe("proxy", () => {
  it("redirects pages and answers 401 for APIs without a session", async () => {
    const page = await proxy(req("/videos?status=failed"));
    expect(page.status).toBe(303);
    expect(page.headers.get("location")).toBe(`${BASE}/login?next=%2Fvideos%3Fstatus%3Dfailed`);
    const api = await proxy(req("/api/actions", { method: "POST", headers: { origin: BASE } }));
    expect(api.status).toBe(401);
    expect(await api.json()).toMatchObject({ ok: false, code: "unauthenticated" });
  });

  it("lets public paths through and sets the CSP", async () => {
    for (const path of ["/login", "/api/health"]) {
      const res = await proxy(req(path));
      expect(res.status).toBe(200);
      expect(res.headers.get("content-security-policy")).toContain("'nonce-");
    }
  });

  it("answers only to this machine's own names (DNS rebinding)", async () => {
    for (const host of ["evil.example", "localhost.evil.example", "192.168.1.5:3000", ""]) {
      const res = await proxy(req("/login", { headers: { host, origin: `http://${host}` } }));
      expect(res.status).toBe(403);
      expect(await res.json()).toMatchObject({ code: "forbidden_host" });
    }
    for (const host of ["localhost:3000", "127.0.0.1:3001", "[::1]:3000"]) {
      expect((await proxy(req("/login", { headers: { host } }))).status).toBe(200);
    }
  });

  it("refuses POST from a foreign or missing origin before anything else", async () => {
    for (const headers of [{ origin: "http://evil.example" }, {}] as Record<string, string>[]) {
      const res = await proxy(req("/api/login", { method: "POST", headers }));
      expect(res.status).toBe(403);
      expect(await res.json()).toMatchObject({ code: "forbidden_origin" });
    }
  });

  it("passes signed-in requests and refreshes an older session", async () => {
    const fresh = await proxy(req("/", { headers: { cookie: await cookieFor() } }));
    expect(fresh.status).toBe(200);
    expect(fresh.headers.get("set-cookie")).toBeNull();
    const old = await proxy(req("/", { headers: { cookie: await cookieFor(Date.now() - 10 * 60_000) } }));
    expect(old.headers.get("set-cookie")).toMatch(/ytauto_session=.+HttpOnly/i);
    const login = await proxy(req("/login", { headers: { cookie: await cookieFor() } }));
    expect(login.status).toBe(303);
  });
});

describe("login and logout routes", () => {
  beforeEach(() => {
    auth.resetFailures();
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    vi.spyOn(console, "info").mockImplementation(() => undefined);
  });

  const login = (body: unknown, type = "application/json") =>
    loginRoute.POST(new Request(`${BASE}/api/login`, { method: "POST", headers: { "content-type": type }, body: JSON.stringify(body) }));

  it("refuses sign-in while no password hash is set", async () => {
    applyTestEnv({ WEB_OPERATOR_PASSWORD_HASH: "" });
    resetConfigForTests();
    const res = await login({ username: "operator", password: "whatever-it-is" });
    expect(res.status).toBe(503);
  });

  it("refuses sign-in while no username is set", async () => {
    applyTestEnv({ WEB_OPERATOR_USERNAME: "", WEB_OPERATOR_PASSWORD_HASH: await hashPassword("right password here", { log2N: 14, r: 8, p: 1 }) });
    resetConfigForTests();
    expect((await login({ username: "operator", password: "right password here" })).status).toBe(503);
  });

  it("needs both the username and the password, and never says which was wrong", async () => {
    applyTestEnv({ WEB_OPERATOR_USERNAME: "Sajid", WEB_OPERATOR_PASSWORD_HASH: await hashPassword("right password here", { log2N: 14, r: 8, p: 1 }) });
    resetConfigForTests();
    const wrongName = await login({ username: "someone", password: "right password here" });
    const wrongPassword = await login({ username: "sajid", password: "nope nope nope" });
    expect([wrongName.status, wrongPassword.status]).toEqual([401, 401]);
    expect((await wrongName.json()).message).toBe((await wrongPassword.json()).message);
    expect((await login({ username: " SAJID ", password: "right password here" })).status).toBe(204); // case and spaces ignored
    expect((await login({ password: "right password here" })).status).toBe(400); // username required
  });

  it("keeps counting failures across a successful sign-in", async () => {
    applyTestEnv({ WEB_OPERATOR_PASSWORD_HASH: await hashPassword("right password here", { log2N: 14, r: 8, p: 1 }) });
    resetConfigForTests();
    const attempt = async (password: string) => (await login({ username: "operator", password })).status;
    for (let i = 0; i < 4; i++) expect(await attempt(`wrong-${i}`)).toBe(401);
    expect(await attempt("right password here")).toBe(204);
    expect(await attempt("wrong-again")).toBe(401);
    expect(await attempt("right password here")).toBe(429);
  });

  it("signs in, rejects a wrong password, throttles the sixth failure, never logs the password", async () => {
    applyTestEnv({ WEB_OPERATOR_PASSWORD_HASH: await hashPassword("right password here", { log2N: 14, r: 8, p: 1 }) });
    resetConfigForTests();

    expect((await login({ pw: "x" })).status).toBe(400);
    expect((await login({ username: "operator", password: "x" }, "text/plain")).status).toBe(400);

    const ok = await login({ username: "operator", password: "right password here" });
    expect(ok.status).toBe(204);
    expect(ok.headers.get("set-cookie")).toMatch(/ytauto_session=.+; Path=\/; .*HttpOnly; SameSite=strict/i);

    for (let i = 0; i < 5; i++) expect((await login({ username: "operator", password: `wrong-${i}` })).status).toBe(401);
    const blocked = await login({ username: "operator", password: "right password here" });
    expect(blocked.status).toBe(429);
    expect(Number(blocked.headers.get("retry-after"))).toBeGreaterThan(0);

    const logged = vi.mocked(console.warn).mock.calls.flat().join(" ");
    expect(logged).toContain("login_failed");
    expect(logged).not.toContain("wrong-");
  });

  it("logout clears the cookie and revokes sessions issued before it", async () => {
    const before = await session.sealSession(SECRET, Date.now() - 1000);
    expect(await session.readSession(before, SECRET)).not.toBeNull();
    const res = await logoutRoute.POST(new Request(`${BASE}/api/logout`, { method: "POST",
      headers: { cookie: `${session.SESSION_COOKIE}=${before}` } }));
    expect(res.status).toBe(204);
    expect(res.headers.get("set-cookie")).toMatch(/ytauto_session=;.*Max-Age=0/i);
    expect(await session.readSession(before, SECRET)).toBeNull();
    const after = await session.sealSession(SECRET, Date.now() + 1);
    expect(await session.readSession(after, SECRET, Date.now() + 2)).not.toBeNull();
  });
});
