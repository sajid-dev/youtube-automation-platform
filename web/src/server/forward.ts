import "server-only";

import { NextResponse } from "next/server";
import type { z } from "zod";

import { apiError, readJson } from "@/server/http";
import { callWebhook, type WebhookName } from "@/server/n8n";
import { describeIssues } from "@/server/schemas";

// Shared body of the write routes: validate, then forward to n8n and pass its normalized answer on.
// Authentication and the Origin check already happened in src/proxy.ts.
export async function forwardToN8n(request: Request, webhook: WebhookName, schema: z.ZodType): Promise<NextResponse> {
  const parsed = schema.safeParse(await readJson(request));
  if (!parsed.success) return apiError(400, "invalid_input", describeIssues(parsed.error));
  const answer = await callWebhook(webhook, parsed.data);
  return NextResponse.json(answer.body, { status: answer.status, headers: { "Cache-Control": "no-store" } });
}
