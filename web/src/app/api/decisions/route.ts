import type { NextResponse } from "next/server";

import { forwardToN8n } from "@/server/forward";
import { DecisionBody } from "@/server/schemas";

export const dynamic = "force-dynamic";

// POST /api/decisions -> n8n /webhook/ui/decision (contracts/review-webhooks.md).
export function POST(request: Request): Promise<NextResponse> {
  return forwardToN8n(request, "decision", DecisionBody, "decision");
}
