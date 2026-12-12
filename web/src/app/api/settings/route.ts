import type { NextResponse } from "next/server";

import { forwardToN8n } from "@/server/forward";
import { SettingsBody } from "@/server/schemas";

export const dynamic = "force-dynamic";

// POST /api/settings -> n8n /webhook/ui/settings (contracts/review-webhooks.md).
export function POST(request: Request): Promise<NextResponse> {
  return forwardToN8n(request, "settings", SettingsBody, "settings");
}
