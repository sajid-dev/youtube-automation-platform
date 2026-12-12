import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { applyTestEnv, TEST_ENV } from "./env";

applyTestEnv();

// Accounts (FR-1719) without a database: an in-memory web_users and a fake cookie jar for next/headers.
type Row = { id: number; username: string; display_name: string; permissions: string[]; status: "active" | "disabled";
  created_at: string; updated_at: string; password_hash: string };
const users = new Map<number, Row>();
let cookieValue: string | undefined;

vi.mock("@/server/queries/users", () => ({
  getWebUser: async (id: number) => users.get(id) ?? null,
  findWebUserForLogin: async (name: string) => [...users.values()].find((u) => u.username === name.trim().toLowerCase()) ?? null,
  listWebUsers: async () => [...users.values()],
}));
let operatorName: string | null = null;
vi.mock("@/server/queries/profile", () => ({ operatorDisplayName: async () => operatorName }));
vi.mock("next/headers", () => ({
  cookies: async () => ({ get: (name: string) => (name === "ytauto_session" && cookieValue ? { name, value: cookieValue } : undefined) }),
}));

const session = await import("@/server/session");
const auth = await import("@/server/auth");
const perms = await import("@/lib/permissions");
const { resetConfigForTests } = await import("@/server/config");
const { hashPassword } = await import("@/server/password");
const { ActionBody } = await import("@/server/schemas");
const { SignUpBody, UserUpdateBody, ProfileBody, birthDateOk } = await import("@/server/account-schemas");
const { proxy } = await import("@/proxy");
const actions = await import("@/app/api/actions/route");
const decisions = await import("@/app/api/decisions/route");
const settings = await import("@/app/api/settings/route");
const operations = await import("@/app/api/operations/route");
const signup = await import("@/app/api/signup/route");
const usersRoute = await import("@/app/api/users/route");
const profileRoute = await import("@/app/api/profile/route");
const loginRoute = await import("@/app/api/login/route");

const SECRET = TEST_ENV.WEB_SESSION_SECRET;
const BASE = "http://localhost:3000";
const FAST = { log2N: 14, r: 8, p: 1 };

function addUser(id: number, permissions: string[] = [], status: Row["status"] = "active", password_hash = "") {
  users.set(id, { id, username: `user${id}`, display_name: `User ${id}`, permissions, status,
    created_at: "2026-12-07T00:00:00Z", updated_at: "2026-12-07T00:00:00Z", password_hash });
}

async function signInAs(sub: string) {
  cookieValue = await session.sealSession(SECRET, Date.now(), Date.now(), sub);
}

const post = (path: string, body: unknown) =>
  new Request(`${BASE}${path}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

// One valid body for every write the web application can send.
const WRITES: { route: { POST: (r: Request) => Promise<Response> }; path: string; body: Record<string, unknown> }[] = [
  { route: actions, path: "/api/actions", body: { action: "run_niche_discovery" } },
  { route: actions, path: "/api/actions", body: { action: "suggest_channel_names", subject_id: 1 } },
  { route: actions, path: "/api/actions", body: { action: "set_channel_name", subject_id: 1, channel_name: "Name" } },
  { route: actions, path: "/api/actions", body: { action: "force_channel_name", subject_id: 1, channel_name: "Name" } },
  { route: actions, path: "/api/actions", body: { action: "create_channel_workflow", subject_id: 1 } },
  { route: actions, path: "/api/actions", body: { action: "verify_channel", subject_id: 1 } },
  { route: actions, path: "/api/actions", body: { action: "produce_now", subject_id: 1, format: "short" } },
  { route: actions, path: "/api/actions", body: { action: "retry_video", subject_id: 1 } },
  { route: decisions, path: "/api/decisions", body: { subject_type: "niche", subject_id: 1, decision: "approve" } },
  { route: decisions, path: "/api/decisions", body: { subject_type: "video", subject_id: 1, decision: "approve_keep_private",
    contains_synthetic_media: true, video_sha256: "a".repeat(64), metadata_sha256: "b".repeat(64) } },
  { route: settings, path: "/api/settings", body: { kind: "settings", changes: { daily_video_count: 1 } } },
  { route: operations, path: "/api/operations", body: { action: "run_daily_plan" } },
];

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>;

beforeEach(() => {
  users.clear();
  cookieValue = undefined;
  operatorName = null;
  applyTestEnv();
  resetConfigForTests();
  auth.resetFailures();
  auth.resetSignups();
  fetchMock = vi.fn<typeof fetch>(async () => new Response('{"ok":true}', { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
  vi.spyOn(console, "info").mockImplementation(() => undefined);
});

describe("permissions", () => {
  it("maps every action the schema accepts to a permission", () => {
    const names = ActionBody.options.flatMap((o) => {
      const a = o.shape.action;
      return "options" in a ? [...a.options] : [a.value];
    });
    for (const action of names) expect(perms.permissionFor("action", { action })).not.toBeNull();
    expect(perms.permissionFor("action", { action: "nope" })).toBeNull();
    expect(perms.permissionFor("decision", { subject_type: "video" })).toBe("review_videos");
    expect(perms.permissionFor("decision", { subject_type: "channel_link" })).toBe("decide_niches");
    expect(perms.permissionFor("settings", {})).toBe("edit_settings");
    expect(perms.permissionFor("operations", {})).toBe("run_operations");
  });

  it("gives a viewer nothing, the admin everything, and names the role", () => {
    const viewer = { admin: false, permissions: [] };
    const admin = { admin: true, permissions: [] };
    for (const p of perms.PERMISSIONS) {
      expect(perms.can(viewer, p)).toBe(false);
      expect(perms.can(admin, p)).toBe(true);
      expect(perms.can(null, p)).toBe(false);
    }
    expect(perms.roleLabel(viewer)).toBe("Viewer (read only)");
    expect(perms.roleLabel(admin)).toBe("Admin");
    expect(perms.roleLabel({ admin: false, permissions: ["review_videos"] })).toMatch(/^Contributor \(1 of 8/);
    expect(perms.roleLabel({ admin: false, permissions: [...perms.PERMISSIONS] })).toBe("Operator");
  });

  it("validates sign-up and user changes", () => {
    expect(SignUpBody.parse({ username: " Ann.B ", display_name: " Ann ", password: "x".repeat(12) }))
      .toEqual({ username: "ann.b", display_name: "Ann", password: "x".repeat(12) });
    expect(SignUpBody.safeParse({ username: "ab", display_name: "A", password: "x".repeat(12) }).success).toBe(false);
    expect(SignUpBody.safeParse({ username: "anna", display_name: "A", password: "short" }).success).toBe(false);
    expect(SignUpBody.safeParse({ username: "anna", display_name: "A", password: "x".repeat(12), role: "admin" }).success).toBe(false);
    expect(UserUpdateBody.safeParse({ user_id: 1, permissions: ["review_videos"] }).success).toBe(true);
    expect(UserUpdateBody.safeParse({ user_id: 1, permissions: ["manage_users"] }).success).toBe(false);
    expect(UserUpdateBody.safeParse({ user_id: 1 }).success).toBe(false);
  });
});

describe("sessions per account", () => {
  it("reads an old version-1 cookie as the Operator and revokes per account", async () => {
    const { sealData } = await import("iron-session");
    const now = Date.now();
    const legacy = await sealData({ v: 1, issuedAt: now, refreshedAt: now }, { password: SECRET, ttl: session.SESSION_TTL_S });
    expect(await session.readSession(legacy, SECRET, now)).toMatchObject({ sub: "operator" });
    const a = await session.sealSession(SECRET, now - 1000, now - 1000, "user:7");
    const b = await session.sealSession(SECRET, now - 1000, now - 1000, "user:8");
    session.revokeSessionsIssuedBefore("user:7", now);
    expect(await session.readSession(a, SECRET, now)).toBeNull();
    expect(await session.readSession(b, SECRET, now)).not.toBeNull();
    await expect(session.sealSession(SECRET, now, now, "admin")).rejects.toThrow();
  });
});

describe("write routes refuse what the account may not do", () => {
  it("refuses a viewer on every write, without calling n8n", async () => {
    addUser(1);
    await signInAs("user:1");
    for (const w of WRITES) {
      const res = await w.route.POST(post(w.path, w.body));
      expect([w.path, w.body, res.status]).toEqual([w.path, w.body, 403]);
      expect(await res.json()).toMatchObject({ ok: false, code: "forbidden" });
    }
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("refuses a viewer even with an invalid body (no hint about validation)", async () => {
    addUser(1);
    await signInAs("user:1");
    expect((await actions.POST(post("/api/actions", { action: "nope" }))).status).toBe(403);
  });

  it("lets the Operator do everything", async () => {
    await signInAs("operator");
    for (const w of WRITES) expect((await w.route.POST(post(w.path, w.body))).status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(WRITES.length);
  });

  it("lets an account do exactly the tasks it was granted", async () => {
    addUser(2, ["review_videos", "channel_names"]);
    await signInAs("user:2");
    const allowed = WRITES.filter((w) => ["review_videos", "channel_names"].includes(
      perms.permissionFor(w.path === "/api/actions" ? "action" : w.path === "/api/decisions" ? "decision" : w.path === "/api/settings" ? "settings" : "operations", w.body)!));
    expect(allowed.length).toBe(4);
    for (const w of WRITES) {
      const status = (await w.route.POST(post(w.path, w.body))).status;
      expect([w.body, status]).toEqual([w.body, allowed.includes(w) ? 200 : 403]);
    }
  });

  it("refuses a disabled or deleted account", async () => {
    addUser(3, [...perms.PERMISSIONS], "disabled");
    await signInAs("user:3");
    expect((await operations.POST(post("/api/operations", { action: "run_daily_plan" }))).status).toBe(401);
    await signInAs("user:99");
    expect((await operations.POST(post("/api/operations", { action: "run_daily_plan" }))).status).toBe(401);
  });

  it("lets only the Operator change accounts", async () => {
    addUser(4, [...perms.PERMISSIONS]);
    await signInAs("user:4");
    expect((await usersRoute.POST(post("/api/users", { user_id: 4, permissions: [] }))).status).toBe(403);
    await signInAs("operator");
    const res = await usersRoute.POST(post("/api/users", { user_id: 4, permissions: ["review_videos"] }));
    expect(res.status).toBe(200);
    expect(JSON.parse(String(fetchMock.mock.calls[0]![1]!.body))).toEqual({ kind: "update", user_id: 4, permissions: ["review_videos"] });
  });
});

describe("sign-up", () => {
  it("hashes the password, sends only the hash to n8n, and signs the new viewer in", async () => {
    fetchMock.mockImplementation(async () => new Response('{"ok":true,"user_id":12}', { status: 201 }));
    const res = await signup.POST(post("/api/signup", { username: "Viewer.One", display_name: "Viewer One", password: "a long password!" }));
    expect(res.status).toBe(201);
    const sent = JSON.parse(String(fetchMock.mock.calls[0]![1]!.body)) as Record<string, string>;
    expect(sent).toMatchObject({ kind: "sign_up", username: "viewer.one", display_name: "Viewer One" });
    expect(sent.password_hash).toMatch(/^scrypt:/);
    expect(JSON.stringify(sent)).not.toContain("a long password!");
    const cookie = /ytauto_session=([^;]+)/.exec(res.headers.get("set-cookie") ?? "")![1];
    expect(await session.readSession(cookie, SECRET)).toMatchObject({ sub: "user:12" });
    const logged = vi.mocked(console.info).mock.calls.flat().join(" ");
    expect(logged).not.toContain("a long password!");
    expect(logged).not.toContain("scrypt:");
  });

  it("refuses the Operator's username and passes n8n's refusals on", async () => {
    expect((await signup.POST(post("/api/signup", { username: "OPERATOR", display_name: "x", password: "a long password!" }))).status).toBe(409);
    fetchMock.mockImplementation(async () => new Response('{"ok":false,"code":"username_taken","message":"taken","retryable":false}', { status: 409 }));
    const res = await signup.POST(post("/api/signup", { username: "taken", display_name: "x", password: "a long password!" }));
    expect(res.status).toBe(409);
    expect(res.headers.get("set-cookie")).toBeNull();
  });
});

describe("sign-in of accounts", () => {
  const login = (username: string, password: string) => loginRoute.POST(post("/api/login", { username, password }));

  it("signs an active account in, refuses a disabled one, and keeps the Operator's sign-in", async () => {
    addUser(5, [], "active", await hashPassword("account password", FAST));
    addUser(6, [], "disabled", await hashPassword("account password", FAST));
    applyTestEnv({ WEB_OPERATOR_PASSWORD_HASH: await hashPassword("operator password", FAST) });
    resetConfigForTests();
    const ok = await login("USER5", "account password");
    expect(ok.status).toBe(204);
    const cookie = /ytauto_session=([^;]+)/.exec(ok.headers.get("set-cookie") ?? "")![1];
    expect(await session.readSession(cookie, SECRET)).toMatchObject({ sub: "user:5" });
    expect((await login("user5", "wrong password")).status).toBe(401);
    expect((await login("nobody", "account password")).status).toBe(401);
    expect((await login("user6", "account password")).status).toBe(403);
    expect((await login("operator", "operator password")).status).toBe(204);
  });
});

describe("proxy", () => {
  const req = (path: string, cookie: string) =>
    new NextRequest(`${BASE}${path}`, { headers: { host: "localhost:3000", cookie: `ytauto_session=${cookie}` } });

  it("lets an active account through and signs out a disabled one", async () => {
    addUser(7);
    addUser(8, [], "disabled");
    const now = Date.now();
    expect((await proxy(req("/videos", await session.sealSession(SECRET, now, now, "user:7")))).status).toBe(200);
    const res = await proxy(req("/videos", await session.sealSession(SECRET, now, now, "user:8")));
    expect(res.status).toBe(303);
    expect(res.headers.get("set-cookie")).toMatch(/ytauto_session=;.*Max-Age=0/i);
    expect((await proxy(req("/signup", "x"))).status).toBe(200);
  });
});

// Who did it (FR-1720): the account comes from the session and travels to n8n in X-Ytauto-Actor.
const sentActor = (call: number) => {
  const header = (fetchMock.mock.calls[call]![1]!.headers as Record<string, string>)["X-Ytauto-Actor"];
  return header ? JSON.parse(Buffer.from(header, "base64").toString("utf8")) : undefined;
};

describe("the actor of a change", () => {
  it("sends the signed-in account with every write, never one named in the body", async () => {
    addUser(9, [...perms.PERMISSIONS]);
    await signInAs("user:9");
    for (const w of WRITES) expect((await w.route.POST(post(w.path, w.body))).status).toBe(200);
    for (let i = 0; i < WRITES.length; i++) {
      expect(sentActor(i)).toEqual({ kind: "user", username: "user9", display_name: "User 9", user_id: 9 });
    }
    const res = await settings.POST(post("/api/settings", { kind: "settings", changes: { daily_total: 1 }, actor: { username: "someone" } }));
    expect(res.status).toBe(400);
  });

  it("names the Operator by its profile or Settings name, else its username", async () => {
    await signInAs("operator");
    await operations.POST(post("/api/operations", { action: "run_daily_plan" }));
    expect(sentActor(0)).toEqual({ kind: "operator", username: TEST_ENV.WEB_OPERATOR_USERNAME, display_name: TEST_ENV.WEB_OPERATOR_USERNAME, user_id: null });
    operatorName = "Sam Operator";
    await usersRoute.POST(post("/api/users", { user_id: 1, status: "active" }));
    expect(sentActor(1)).toMatchObject({ kind: "operator", display_name: "Sam Operator" });
    expect((await auth.viewerFor({ v: 2, sub: "operator", issuedAt: 0, refreshedAt: 0 }))?.displayName).toBe("Sam Operator");
  });

  it("sends no actor with a sign-up (nobody is signed in)", async () => {
    fetchMock.mockImplementation(async () => new Response('{"ok":true,"user_id":13}', { status: 201 }));
    await signup.POST(post("/api/signup", { username: "newbie", display_name: "New", password: "a long password!" }));
    expect(sentActor(0)).toBeUndefined();
  });
});

describe("profile", () => {
  const full = { display_name: "Ana Núñez", first_name: "Ana", last_name: "Núñez-O'Neil", date_of_birth: "1990-02-28",
    phone: "+44 (0)20 7946-0000", address_line1: "1 High St", address_line2: "", city: "London", region: "Greater London",
    postal_code: "SW1A 1AA", country: "gb" };

  it("validates the fields and never accepts a username", () => {
    const ok = ProfileBody.parse(full);
    expect(ok).toMatchObject({ country: "GB", address_line2: null, last_name: "Núñez-O'Neil" });
    expect(ProfileBody.parse({})).toEqual(Object.fromEntries(Object.keys(full).map((k) => [k, null])));
    for (const bad of [{ username: "other" }, { date_of_birth: "2999-01-01" }, { date_of_birth: "1990-02-30" },
      { date_of_birth: "1899-12-31" }, { phone: "call me" }, { postal_code: "!" }, { country: "XX" }, { first_name: "Ana1" },
      { city: "x".repeat(65) }, { address_line1: "a\u0007b" }]) {
      expect([bad, ProfileBody.safeParse(bad).success]).toEqual([bad, false]);
    }
    expect(birthDateOk("2000-01-01", new Date("2026-12-07T00:00:00Z"))).toBe(true);
    expect(birthDateOk("2026-12-08", new Date("2026-12-07T00:00:00Z"))).toBe(false);
  });

  it("sends the account from the session, for a viewer too, with the actor", async () => {
    addUser(10);
    await signInAs("user:10");
    const res = await profileRoute.POST(post("/api/profile", full));
    expect(res.status).toBe(200);
    expect(JSON.parse(String(fetchMock.mock.calls[0]![1]!.body))).toMatchObject({ kind: "profile", account: "user:10", country: "GB",
      display_name: "Ana Núñez" });
    expect(String(fetchMock.mock.calls[0]![0])).toMatch(/\/webhook\/ui\/users$/);
    expect(sentActor(0)).toMatchObject({ kind: "user", user_id: 10 });
    expect((await profileRoute.POST(post("/api/profile", { ...full, account: "operator" }))).status).toBe(400);
    expect((await profileRoute.POST(post("/api/profile", { ...full, display_name: "" }))).status).toBe(400);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("lets the Operator keep its display name empty, and refuses when signed out", async () => {
    await signInAs("operator");
    expect((await profileRoute.POST(post("/api/profile", { ...full, display_name: "" }))).status).toBe(200);
    expect(JSON.parse(String(fetchMock.mock.calls[0]![1]!.body))).toMatchObject({ account: "operator", display_name: null });
    cookieValue = undefined;
    expect((await profileRoute.POST(post("/api/profile", full))).status).toBe(401);
  });
});
