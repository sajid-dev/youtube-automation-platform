import { NextResponse } from "next/server";
import { z } from "zod";

import { checkOperatorLogin, MAX_FAILURES, recordFailure, resetFailures, retryAfterSeconds } from "@/server/auth";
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

  const result = await checkOperatorLogin(parsed.data.username, parsed.data.password);
  if (result === "not_configured") {
    return apiError(503, "operator_password_not_set", "No Operator username and password are set. Run scripts/set-web-password.sh.");
  }
  if (result === "wrong_credentials") {
    const count = recordFailure();
    // Never log the password, the typed username (it may be a mistyped password) or anything derived from them.
    console.warn(JSON.stringify({ level: "warn", event: "login_failed", at: new Date().toISOString(),
      failures_in_window: count, limit: MAX_FAILURES }));
    return apiError(401, "invalid_credentials", "Wrong username or password.");
  }

  resetFailures();
  console.info(JSON.stringify({ level: "info", event: "login_succeeded", at: new Date().toISOString() }));
  const response = new NextResponse(null, { status: 204, headers: { "Cache-Control": "no-store" } });
  response.cookies.set(SESSION_COOKIE, await sealSession(config().WEB_SESSION_SECRET), SESSION_COOKIE_OPTIONS);
  return response;
}
