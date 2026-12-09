import type { NextResponse } from "next/server";

import { forwardToN8n } from "@/server/forward";
import { StoryBody } from "@/server/schemas";

export const dynamic = "force-dynamic";

// POST /api/stories -> n8n /webhook/ui/stories (contracts/review-webhooks.md).
export function POST(request: Request): Promise<NextResponse> {
  return forwardToN8n(request, "stories", StoryBody, "stories");
}
