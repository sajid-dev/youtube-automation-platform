import "server-only";

import { NextResponse } from "next/server";
import type { z } from "zod";

import { permissionFor, routePermissions, type WriteRoute } from "@/lib/permissions";
import { actorOf, authorize, refusalFor } from "@/server/auth";
import { apiError, readJson } from "@/server/http";
import { callWebhook, type WebhookName } from "@/server/n8n";
import { describeIssues } from "@/server/schemas";

// Shared body of the write routes: check the account's permission, validate, then forward to n8n and pass
// its normalized answer on. Authentication and the Origin check already happened in src/proxy.ts. An account
// holding none of the route's permissions (a viewer) is refused before the body is read; after validation
// the body's own permission is checked (FR-1719). The signed-in account goes along as the actor (FR-1720):
// n8n and the database record it on the events and approvals of the change.
export async function forwardToN8n(request: Request, webhook: WebhookName, schema: z.ZodType, route: WriteRoute | "admin"): Promise<NextResponse> {
  const access = await authorize(route === "admin" ? "admin" : routePermissions(route));
  if (access.refused) return access.refused;
  const parsed = schema.safeParse(await readJson(request));
  if (!parsed.success) return apiError(400, "invalid_input", describeIssues(parsed.error));
  if (route !== "admin") {
    const needed = permissionFor(route, parsed.data);
    if (!needed) return apiError(400, "invalid_input", "Unknown request.");
    const refused = refusalFor(access.viewer, needed);
    if (refused) return refused;
  }
  const answer = await callWebhook(webhook, parsed.data, actorOf(access.viewer));
  return NextResponse.json(answer.body, { status: answer.status, headers: { "Cache-Control": "no-store" } });
}
