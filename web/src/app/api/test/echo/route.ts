import type { NextResponse } from "next/server";

import { config } from "@/server/config";
import { forwardToN8n } from "@/server/forward";
import { apiError } from "@/server/http";
import { EchoBody } from "@/server/schemas";

export const dynamic = "force-dynamic";

// Test stack only (WEB_ENABLE_TEST_ROUTES=1): forwards to the test-ui-echo workflow so the tests can
// prove the write path end to end before the real ui- workflows exist. 404 everywhere else.
export async function POST(request: Request): Promise<NextResponse> {
  if (config().WEB_ENABLE_TEST_ROUTES !== "1") return apiError(404, "not_found", "Not found.");
  return forwardToN8n(request, "echo", EchoBody, "admin");
}
