import { NextResponse } from "next/server";

import { actorOf, authorize } from "@/server/auth";
import { UserUpdateBody } from "@/server/account-schemas";
import { apiError, readJson } from "@/server/http";
import { callWebhook } from "@/server/n8n";
import { describeIssues } from "@/server/schemas";

export const dynamic = "force-dynamic";

// POST /api/users -> n8n /webhook/ui/users kind update (FR-1719): the Operator grants an account permissions
// task by task, or disables or enables it. Only the Operator (admin) may call it.
export async function POST(request: Request): Promise<NextResponse> {
  const access = await authorize("admin");
  if (access.refused) return access.refused;
  const parsed = UserUpdateBody.safeParse(await readJson(request));
  if (!parsed.success) return apiError(400, "invalid_input", describeIssues(parsed.error));
  const answer = await callWebhook("users", { kind: "update", ...parsed.data }, actorOf(access.viewer));
  return NextResponse.json(answer.body, { status: answer.status, headers: { "Cache-Control": "no-store" } });
}
