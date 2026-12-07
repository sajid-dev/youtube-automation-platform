import { NextResponse } from "next/server";

import { config } from "@/server/config";
import { readSession, revokeSessionsIssuedBefore, SESSION_COOKIE, SESSION_COOKIE_OPTIONS } from "@/server/session";

export const dynamic = "force-dynamic";

function cookieValue(request: Request, name: string): string | undefined {
  for (const part of (request.headers.get("cookie") ?? "").split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === name) return v.join("=");
  }
  return undefined;
}

// Signs this account out everywhere: its sessions issued before now are revoked; other accounts stay signed in.
export async function POST(request: Request): Promise<NextResponse> {
  const session = await readSession(cookieValue(request, SESSION_COOKIE), config().WEB_SESSION_SECRET);
  if (session) revokeSessionsIssuedBefore(session.sub);
  const response = new NextResponse(null, { status: 204, headers: { "Cache-Control": "no-store" } });
  response.cookies.set(SESSION_COOKIE, "", { ...SESSION_COOKIE_OPTIONS, maxAge: 0 });
  return response;
}
