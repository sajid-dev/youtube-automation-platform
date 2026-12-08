import "server-only";

import { createHash, timingSafeEqual } from "node:crypto";

import { cookies } from "next/headers";
import type { NextResponse } from "next/server";

import type { Actor } from "@/lib/actor";
import { can, type Permission, type Viewer } from "@/lib/permissions";
import { config } from "@/server/config";
import { apiError } from "@/server/http";
import { parseHash, verifyPassword } from "@/server/password";
import { operatorDisplayName } from "@/server/queries/profile";
import { findWebUserForLogin, getWebUser } from "@/server/queries/users";
import { OPERATOR_SUB, readSession, SESSION_COOKIE, userIdOf, type SessionData } from "@/server/session";

// Sign-in throttling: 5 failed attempts in 15 minutes block further attempts until the oldest one
// leaves the window. Kept in memory for the single web process. Every connection reaches the
// container through Docker's port forward, so all clients share one counter.
export const MAX_FAILURES = 5;
export const FAILURE_WINDOW_MS = 15 * 60 * 1000;
let failures: number[] = [];

function prune(now: number): void {
  failures = failures.filter((t) => now - t < FAILURE_WINDOW_MS);
}

export function retryAfterSeconds(now = Date.now()): number {
  prune(now);
  if (failures.length < MAX_FAILURES) return 0;
  const oldest = failures[0] ?? now;
  return Math.max(1, Math.ceil((oldest + FAILURE_WINDOW_MS - now) / 1000));
}

export function recordFailure(now = Date.now()): number {
  prune(now);
  failures.push(now);
  return failures.length;
}

export function resetFailures(): void {
  failures = [];
}

// Sign-up throttling: at most 10 new accounts an hour from this web process (all clients share one counter,
// as for sign-in). In memory; a restart clears it.
export const MAX_SIGNUPS = 10;
const SIGNUP_WINDOW_MS = 60 * 60 * 1000;
let signups: number[] = [];

export function signupsLeft(now = Date.now()): number {
  signups = signups.filter((t) => now - t < SIGNUP_WINDOW_MS);
  return Math.max(0, MAX_SIGNUPS - signups.length);
}

export function recordSignup(now = Date.now()): void {
  signups.push(now);
}

export function resetSignups(): void {
  signups = [];
}

export type LoginResult = "ok" | "wrong_credentials" | "not_configured";
export type AccountLogin = { result: "ok"; sub: string } | { result: "wrong_credentials" | "not_configured" | "disabled" };

// A fixed hash to verify against when the username is unknown, so an unknown name takes as long as a wrong
// password. Its password is random and thrown away.
const DUMMY_HASH = "scrypt:17:8:1:AAAAAAAAAAAAAAAAAAAAAA:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";

/** Usernames compare case-insensitively, in constant time (digests of equal length). */
function sameUsername(given: string, expected: string): boolean {
  const digest = (s: string) => createHash("sha256").update(s.trim().toLowerCase(), "utf8").digest();
  return timingSafeEqual(digest(given), digest(expected));
}

// One Operator (constitution XII): one username and one password hash from the environment. The password
// is always checked, so a wrong username takes as long as a wrong password and the answer never says
// which of the two was wrong.
export async function checkOperatorLogin(username: string, password: string): Promise<LoginResult> {
  const { WEB_OPERATOR_PASSWORD_HASH: stored, WEB_OPERATOR_USERNAME: expected } = config();
  if (!parseHash(stored) || !expected) return "not_configured";
  const passwordOk = await verifyPassword(password, stored);
  return passwordOk && sameUsername(username, expected) ? "ok" : "wrong_credentials";
}

/** True when the name is the Operator's (case and surrounding spaces ignored); no account may take it. */
export function isOperatorUsername(username: string): boolean {
  const expected = config().WEB_OPERATOR_USERNAME;
  return !!expected && sameUsername(username, expected);
}

// Sign-in for every account (FR-1719): the Operator's name goes to the .env check; any other name to
// web_users. Unknown names still cost one scrypt verification, and the answer never says which part was wrong.
export async function checkLogin(username: string, password: string): Promise<AccountLogin> {
  if (isOperatorUsername(username)) {
    const r = await checkOperatorLogin(username, password);
    return r === "ok" ? { result: "ok", sub: OPERATOR_SUB } : { result: r };
  }
  const user = await findWebUserForLogin(username);
  const ok = await verifyPassword(password, user?.password_hash ?? DUMMY_HASH);
  if (!user || !ok) {
    // With no Operator configured and no such account, say so rather than "wrong password".
    if (!user && (!config().WEB_OPERATOR_USERNAME || !parseHash(config().WEB_OPERATOR_PASSWORD_HASH))) return { result: "not_configured" };
    return { result: "wrong_credentials" };
  }
  if (user.status !== "active") return { result: "disabled" };
  return { result: "ok", sub: `user:${user.id}` };
}

// For server components and route handlers (the proxy reads the cookie from the request directly).
export async function currentSession(): Promise<SessionData | null> {
  const jar = await cookies();
  return readSession(jar.get(SESSION_COOKIE)?.value, config().WEB_SESSION_SECRET);
}

/** The account behind a session; null when the account is gone or disabled. */
export async function viewerFor(session: SessionData | null): Promise<Viewer | null> {
  if (!session) return null;
  if (session.sub === OPERATOR_SUB) {
    const username = config().WEB_OPERATOR_USERNAME || "Operator";
    // The Operator's name from its profile or Settings (FR-1720); its username when unset or the database is down.
    const name = await operatorDisplayName().catch(() => null);
    return { sub: OPERATOR_SUB, id: null, username, displayName: name || username, admin: true, permissions: [] };
  }
  const id = userIdOf(session.sub);
  const user = id ? await getWebUser(id) : null;
  if (!user || user.status !== "active") return null;
  return { sub: session.sub, id: user.id, username: user.username, displayName: user.display_name, admin: false, permissions: user.permissions };
}

export async function currentViewer(): Promise<Viewer | null> {
  return viewerFor(await currentSession());
}

/** Who did it (FR-1720): the account behind a change, as sent to n8n. Built from the session only. */
export function actorOf(viewer: Viewer): Actor {
  return { kind: viewer.admin ? "operator" : "user", username: viewer.username, display_name: viewer.displayName, user_id: viewer.id };
}

type Needed = Permission | readonly Permission[] | "admin" | "signed_in";

/**
 * The server-side gate of every write route: the signed-in account when it may do it, else the refusal.
 * `needed` is one permission, any of a list (the account must hold at least one), "admin", or "signed_in"
 * (any active account: changes to its own profile).
 */
export async function authorize(needed: Needed): Promise<{ viewer: Viewer; refused?: undefined } | { viewer?: undefined; refused: NextResponse }> {
  let viewer: Viewer | null;
  try {
    viewer = await currentViewer();
  } catch {
    return { refused: apiError(503, "database_unavailable", "The database did not answer; your account could not be checked. Try again.", true) };
  }
  if (!viewer) return { refused: apiError(401, "unauthenticated", "Sign in first.") };
  const refused = refusalFor(viewer, needed);
  return refused ? { refused } : { viewer };
}

/** null when `viewer` may do what `needed` names, else the 403 answer. */
export function refusalFor(viewer: Viewer, needed: Needed): NextResponse | null {
  const allowed = needed === "signed_in" ? true : needed === "admin" ? viewer.admin
    : typeof needed === "string" ? can(viewer, needed) : needed.some((p) => can(viewer, p));
  if (allowed) return null;
  console.warn(JSON.stringify({ level: "warn", event: "permission_refused", at: new Date().toISOString(), sub: viewer.sub,
    needed: typeof needed === "string" ? needed : [...needed] }));
  return apiError(403, "forbidden", needed === "admin"
    ? "Only the Operator can manage accounts."
    : "Your account has view-only access to this. Ask the Operator to grant the permission on the Users page.");
}

/** authorize() for routes that only need the refusal. */
export async function refuseUnless(needed: Needed): Promise<NextResponse | null> {
  return (await authorize(needed)).refused ?? null;
}
