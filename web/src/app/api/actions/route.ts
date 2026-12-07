import type { NextResponse } from "next/server";

import { forwardToN8n } from "@/server/forward";
import { ActionBody } from "@/server/schemas";

export const dynamic = "force-dynamic";

// POST /api/actions -> n8n /webhook/ui/action (contracts/review-webhooks.md).
export function POST(request: Request): Promise<NextResponse> {
  return forwardToN8n(request, "action", ActionBody, "action");
}
