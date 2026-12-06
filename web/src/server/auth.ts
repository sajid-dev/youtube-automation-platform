import "server-only";

import { createHash, timingSafeEqual } from "node:crypto";

import { cookies } from "next/headers";

import { config } from "@/server/config";
import { parseHash, verifyPassword } from "@/server/password";
import { readSession, SESSION_COOKIE, type SessionData } from "@/server/session";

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

export type LoginResult = "ok" | "wrong_credentials" | "not_configured";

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

// For server components and route handlers (the proxy reads the cookie from the request directly).
export async function currentSession(): Promise<SessionData | null> {
  const jar = await cookies();
  return readSession(jar.get(SESSION_COOKIE)?.value, config().WEB_SESSION_SECRET);
}
