import type { NextResponse } from "next/server";

import { forwardToN8n } from "@/server/forward";
import { ViolationBody } from "@/server/schemas";

export const dynamic = "force-dynamic";

// POST /api/violations -> n8n /webhook/ui/violations (specs/029-violation-reports/contracts/violations.md).
export function POST(request: Request): Promise<NextResponse> {
  return forwardToN8n(request, "violations", ViolationBody, "violations");
}
