import type { NextResponse } from "next/server";

import { forwardToN8n } from "@/server/forward";
import { OperationsBody } from "@/server/schemas";

export const dynamic = "force-dynamic";

// POST /api/operations -> n8n /webhook/ui/operations (contracts/review-webhooks.md).
export function POST(request: Request): Promise<NextResponse> {
  return forwardToN8n(request, "operations", OperationsBody, "operations");
}
