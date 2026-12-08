import { NextResponse } from "next/server";

import { isOperatorUsername, recordSignup, signupsLeft } from "@/server/auth";
import { SignUpBody } from "@/server/account-schemas";
import { config } from "@/server/config";
import { apiError, readJson } from "@/server/http";
import { callWebhook } from "@/server/n8n";
import { hashPassword } from "@/server/password";
import { describeIssues } from "@/server/schemas";
import { sealSession, SESSION_COOKIE, SESSION_COOKIE_OPTIONS } from "@/server/session";

export const dynamic = "force-dynamic";

// POST /api/signup (public): a new account, always a viewer (FR-1719). The password is hashed here with
// scrypt; only the hash goes to n8n ui-users, which stores the account. On success the new account is signed in.
export async function POST(request: Request): Promise<NextResponse> {
  const now = Date.now();
  if (signupsLeft(now) === 0) {
    return apiError(429, "too_many_signups", "Too many new accounts in the last hour. Try again later.", true, { "Retry-After": "600" });
  }
  const parsed = SignUpBody.safeParse(await readJson(request));
  if (!parsed.success) return apiError(400, "invalid_input", describeIssues(parsed.error));
  const { username, display_name, password } = parsed.data;
  if (isOperatorUsername(username)) return apiError(409, "username_taken", "That username is taken. Choose another one.");

  const password_hash = await hashPassword(password);
  const answer = await callWebhook("users", { kind: "sign_up", username, display_name, password_hash }, null); // nobody signed in yet
  if (answer.status !== 201 || typeof answer.body.user_id !== "number") {
    return NextResponse.json(answer.body, { status: answer.status === 201 ? 502 : answer.status, headers: { "Cache-Control": "no-store" } });
  }
  recordSignup(now);
  // Never log the password or the hash.
  console.info(JSON.stringify({ level: "info", event: "signup_succeeded", at: new Date().toISOString(), user_id: answer.body.user_id }));
  const response = NextResponse.json({ ok: true, user_id: answer.body.user_id, username, display_name, permissions: [] },
    { status: 201, headers: { "Cache-Control": "no-store" } });
  response.cookies.set(SESSION_COOKIE, await sealSession(config().WEB_SESSION_SECRET, now, now, `user:${answer.body.user_id}`), SESSION_COOKIE_OPTIONS);
  return response;
}
