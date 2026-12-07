import "server-only";

import { sealData, unsealData } from "iron-session";

// Session: a sealed (encrypted and signed) cookie; nothing is stored on the server
// (spec BR-1702). Sliding lifetime: 12 hours since the last request, re-sealed at most every 5 min.
export const SESSION_COOKIE = "ytauto_session";
export const SESSION_TTL_S = 12 * 60 * 60;
const REFRESH_AFTER_MS = 5 * 60 * 1000;

// `sub` names the account: "operator" (the admin from .env) or "user:<web_users.id>". A version-1 cookie
// (before accounts, 2026-12-07) was only ever issued to the Operator and still reads as "operator".
export type SessionData = { v: 2; sub: string; issuedAt: number; refreshedAt: number };
export const OPERATOR_SUB = "operator";
const SUB_PATTERN = /^(operator|user:[1-9][0-9]{0,17})$/;

export function userIdOf(sub: string): number | null {
  return sub.startsWith("user:") ? Number(sub.slice(5)) : null;
}

// The app is served on http://127.0.0.1 only, so the cookie cannot be `Secure`.
export const SESSION_COOKIE_OPTIONS = {
  httpOnly: true,
  sameSite: "strict",
  path: "/",
  secure: false,
  maxAge: SESSION_TTL_S,
} as const;

// Signing out revokes every session of that account issued before that moment ("sign out everywhere");
// other accounts stay signed in. Kept on globalThis because the proxy and the route handlers are separate
// bundles in one Node process. Lost on a container restart, after which older cookies are valid again until
// they expire.
const REVOKED_KEY = Symbol.for("ytauto.web.sessionsRevokedBefore.v2");
type RevocationStore = { [REVOKED_KEY]?: Map<string, number> };

function revocations(): Map<string, number> {
  const store = globalThis as RevocationStore;
  store[REVOKED_KEY] ??= new Map();
  return store[REVOKED_KEY];
}

export function revokeSessionsIssuedBefore(sub: string, time = Date.now()): void {
  revocations().set(sub, time);
}

function revokedBefore(sub: string): number {
  return revocations().get(sub) ?? 0;
}

export async function sealSession(secret: string, now = Date.now(), issuedAt = now, sub: string = OPERATOR_SUB): Promise<string> {
  if (!SUB_PATTERN.test(sub)) throw new Error("invalid session subject");
  const data: SessionData = { v: 2, sub, issuedAt, refreshedAt: now };
  return sealData(data, { password: secret, ttl: SESSION_TTL_S });
}

export async function readSession(seal: string | undefined, secret: string, now = Date.now()): Promise<SessionData | null> {
  if (!seal) return null;
  try {
    const data = await unsealData<{ v?: number; sub?: unknown; issuedAt?: unknown; refreshedAt?: unknown }>(seal, { password: secret, ttl: SESSION_TTL_S });
    if (typeof data?.refreshedAt !== "number" || typeof data.issuedAt !== "number") return null;
    const sub = data.v === 1 ? OPERATOR_SUB : data.v === 2 && typeof data.sub === "string" && SUB_PATTERN.test(data.sub) ? data.sub : null;
    if (!sub) return null;
    if (now - data.refreshedAt > SESSION_TTL_S * 1000 || data.refreshedAt > now + 60_000) return null;
    if (data.issuedAt < revokedBefore(sub)) return null;
    return { v: 2, sub, issuedAt: data.issuedAt, refreshedAt: data.refreshedAt };
  } catch {
    return null;
  }
}

export function needsRefresh(session: SessionData, now = Date.now()): boolean {
  return now - session.refreshedAt > REFRESH_AFTER_MS;
}
