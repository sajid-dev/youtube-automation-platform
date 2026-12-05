import "server-only";

import { NextResponse } from "next/server";

// The normalized error object (constitution II; contracts/web-app.md "Rules for every route").
export type ApiError = { ok: false; code: string; message: string; retryable: boolean };

export function apiError(status: number, code: string, message: string, retryable = false, headers?: HeadersInit): NextResponse {
  const body: ApiError = { ok: false, code, message, retryable };
  return NextResponse.json(body, { status, headers: { "Cache-Control": "no-store", ...headers } });
}

// State-changing requests must come from the app's own pages: the browser's Origin header must name
// the host the request was sent to. A missing Origin is refused too.
export function isSameOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  const host = request.headers.get("host");
  if (!origin || !host || origin === "null") return false;
  try {
    const url = new URL(origin);
    return (url.protocol === "http:" || url.protocol === "https:") && url.host === host;
  } catch {
    return false;
  }
}

export async function readJson(request: Request, maxBytes = 64 * 1024): Promise<unknown> {
  const type = request.headers.get("content-type") ?? "";
  if (!type.toLowerCase().startsWith("application/json")) return undefined;
  const text = await request.text();
  if (text.length > maxBytes) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return undefined;
  }
}
