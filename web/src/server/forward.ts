import "server-only";

import { NextResponse } from "next/server";
import type { z } from "zod";

import { permissionFor, routePermissions, type WriteRoute } from "@/lib/permissions";
import { refuseUnless } from "@/server/auth";
import { apiError, readJson } from "@/server/http";
import { callWebhook, type WebhookName } from "@/server/n8n";
import { describeIssues } from "@/server/schemas";

// Shared body of the write routes: check the account's permission, validate, then forward to n8n and pass
// its normalized answer on. Authentication and the Origin check already happened in src/proxy.ts. An account
// holding none of the route's permissions (a viewer) is refused before the body is read; after validation
// the body's own permission is checked (FR-1719).
export async function forwardToN8n(request: Request, webhook: WebhookName, schema: z.ZodType, route: WriteRoute | "admin"): Promise<NextResponse> {
  const early = await refuseUnless(route === "admin" ? "admin" : routePermissions(route));
  if (early) return early;
  const parsed = schema.safeParse(await readJson(request));
  if (!parsed.success) return apiError(400, "invalid_input", describeIssues(parsed.error));
  if (route !== "admin") {
    const needed = permissionFor(route, parsed.data);
    if (!needed) return apiError(400, "invalid_input", "Unknown request.");
    const refused = await refuseUnless(needed);
    if (refused) return refused;
  }
  const answer = await callWebhook(webhook, parsed.data);
  return NextResponse.json(answer.body, { status: answer.status, headers: { "Cache-Control": "no-store" } });
}
