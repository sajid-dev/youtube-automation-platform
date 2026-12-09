import { NextResponse } from "next/server";
import { z } from "zod";

import { checkLogin, MAX_FAILURES, recordFailure, retryAfterSeconds } from "@/server/auth";
import { config } from "@/server/config";
import { apiError, readJson } from "@/server/http";
import { sealSession, SESSION_COOKIE, SESSION_COOKIE_OPTIONS } from "@/server/session";

export const dynamic = "force-dynamic";

const Body = z.object({ username: z.string().trim().min(1).max(64), password: z.string().min(1).max(1024) }).strict();

export async function POST(request: Request): Promise<NextResponse> {
  const wait = retryAfterSeconds();
  if (wait > 0) {
    return apiError(429, "too_many_attempts", `Too many failed sign-ins. Try again in ${Math.ceil(wait / 60)} minutes.`,
      true, { "Retry-After": String(wait) });
  }
  const parsed = Body.safeParse(await readJson(request));
  if (!parsed.success) return apiError(400, "invalid_input", "Enter your username and password.");

  let login: Awaited<ReturnType<typeof checkLogin>>;
  try {
    login = await checkLogin(parsed.data.username, parsed.data.password);
  } catch {
    return apiError(503, "database_unavailable", "The database did not answer, so the account could not be checked. Try again.", true);
  }
  if (login.result === "not_configured") {
    return apiError(503, "operator_password_not_set", "No Operator username and password are set. Run scripts/set-web-password.sh.");
  }
  if (login.result === "wrong_credentials") {
    const count = recordFailure();
    // Never log the password, the typed username (it may be a mistyped password) or anything derived from them.
    console.warn(JSON.stringify({ level: "warn", event: "login_failed", at: new Date().toISOString(),
      failures_in_window: count, limit: MAX_FAILURES }));
    return apiError(401, "invalid_credentials", "Wrong username or password.");
  }
  if (login.result !== "ok") {
    return apiError(403, "account_disabled", "This account is disabled. Ask the Operator to enable it.");
  }

  // The failures stay counted: clearing them here would let anyone with their own account keep guessing.
  console.info(JSON.stringify({ level: "info", event: "login_succeeded", at: new Date().toISOString(), sub: login.sub }));
  const response = new NextResponse(null, { status: 204, headers: { "Cache-Control": "no-store" } });
  response.cookies.set(SESSION_COOKIE, await sealSession(config().WEB_SESSION_SECRET, Date.now(), Date.now(), login.sub), SESSION_COOKIE_OPTIONS);
  return response;
}
