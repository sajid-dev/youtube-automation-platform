import "server-only";

import { sealData, unsealData } from "iron-session";

// Operator session: a sealed (encrypted and signed) cookie; nothing is stored on the server
// (spec BR-1702). Sliding lifetime: 12 hours since the last request, re-sealed at most every 5 min.
export const SESSION_COOKIE = "ytauto_session";
export const SESSION_TTL_S = 12 * 60 * 60;
const REFRESH_AFTER_MS = 5 * 60 * 1000;

export type SessionData = { v: 1; issuedAt: number; refreshedAt: number };

// The app is served on http://127.0.0.1 only, so the cookie cannot be `Secure`.
export const SESSION_COOKIE_OPTIONS = {
  httpOnly: true,
  sameSite: "strict",
  path: "/",
  secure: false,
  maxAge: SESSION_TTL_S,
} as const;

// Signing out revokes every session issued before that moment ("sign out everywhere"). Kept on
// globalThis because the proxy and the route handlers are separate bundles in one Node process.
// Lost on a container restart, after which older cookies are valid again until they expire.
const REVOKED_KEY = Symbol.for("ytauto.web.sessionsRevokedBefore");
type RevocationStore = { [REVOKED_KEY]?: number };

export function revokeSessionsIssuedBefore(time = Date.now()): void {
  (globalThis as RevocationStore)[REVOKED_KEY] = time;
}

function revokedBefore(): number {
  return (globalThis as RevocationStore)[REVOKED_KEY] ?? 0;
}

export async function sealSession(secret: string, now = Date.now(), issuedAt = now): Promise<string> {
  const data: SessionData = { v: 1, issuedAt, refreshedAt: now };
  return sealData(data, { password: secret, ttl: SESSION_TTL_S });
}

export async function readSession(seal: string | undefined, secret: string, now = Date.now()): Promise<SessionData | null> {
  if (!seal) return null;
  try {
    const data = await unsealData<Partial<SessionData>>(seal, { password: secret, ttl: SESSION_TTL_S });
    if (data?.v !== 1 || typeof data.refreshedAt !== "number" || typeof data.issuedAt !== "number") return null;
    if (now - data.refreshedAt > SESSION_TTL_S * 1000 || data.refreshedAt > now + 60_000) return null;
    if (data.issuedAt < revokedBefore()) return null;
    return data as SessionData;
  } catch {
    return null;
  }
}

export function needsRefresh(session: SessionData, now = Date.now()): boolean {
  return now - session.refreshedAt > REFRESH_AFTER_MS;
}
