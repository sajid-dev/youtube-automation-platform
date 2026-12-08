import { NextResponse } from "next/server";

import { actorOf, authorize } from "@/server/auth";
import { ProfileBody } from "@/server/account-schemas";
import { apiError, readJson } from "@/server/http";
import { callWebhook } from "@/server/n8n";
import { describeIssues } from "@/server/schemas";

export const dynamic = "force-dynamic";

// POST /api/profile -> n8n /webhook/ui/users kind profile (FR-1721): the signed-in account changes its own
// personal details. Any active account may, viewers included: it is their own data, not the pipeline's. The
// account is taken from the session, never from the body; the username cannot be changed.
export async function POST(request: Request): Promise<NextResponse> {
  const access = await authorize("signed_in");
  if (access.refused) return access.refused;
  const parsed = ProfileBody.safeParse(await readJson(request));
  if (!parsed.success) return apiError(400, "invalid_input", describeIssues(parsed.error));
  const viewer = access.viewer;
  if (!viewer.admin && !parsed.data.display_name) return apiError(400, "invalid_input", "display_name: enter your name");
  const answer = await callWebhook("users", { kind: "profile", account: viewer.sub, ...parsed.data }, actorOf(viewer));
  return NextResponse.json(answer.body, { status: answer.status, headers: { "Cache-Control": "no-store" } });
}
