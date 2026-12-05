import { NextResponse, type NextRequest } from "next/server";

import { config as appConfig } from "@/server/config";
import { buildCsp, newNonce } from "@/server/csp";
import { apiError, isSameOrigin } from "@/server/http";
import { needsRefresh, readSession, sealSession, SESSION_COOKIE, SESSION_COOKIE_OPTIONS } from "@/server/session";

// Runs before every page and API route (not static build files):
//   1. POST/PUT/PATCH/DELETE without this site's Origin  -> 403 forbidden_origin
//   2. no valid session: pages -> redirect to /login, /api/* -> 401 unauthenticated
//      (except /login, /api/login, /api/health)
//   3. sliding session refresh and the nonce-based Content-Security-Policy
// Route handlers rely on this; contracts/web-app.md "Rules for every route".
const PUBLIC_PATHS = new Set(["/login", "/api/login", "/api/health"]);
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

function withCsp(request: NextRequest): NextResponse {
  const nonce = newNonce();
  // eslint-disable-next-line no-restricted-syntax -- build-time constant, not configuration
  const csp = buildCsp(nonce, process.env.NODE_ENV === "development");
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

function redirectTo(request: NextRequest, pathname: string, next?: string): NextResponse {
  const url = request.nextUrl.clone();
  url.pathname = pathname;
  url.search = "";
  if (next) url.searchParams.set("next", next);
  return NextResponse.redirect(url, 303);
}

export async function proxy(request: NextRequest): Promise<NextResponse> {
  const { pathname, search } = request.nextUrl;

  if (!SAFE_METHODS.has(request.method) && !isSameOrigin(request)) {
    return apiError(403, "forbidden_origin", "This request did not come from the application's own pages.");
  }

  const secret = appConfig().WEB_SESSION_SECRET;
  const now = Date.now();
  const session = await readSession(request.cookies.get(SESSION_COOKIE)?.value, secret, now);

  if (PUBLIC_PATHS.has(pathname)) {
    if (pathname === "/login" && session && request.method === "GET") return redirectTo(request, "/");
    return withCsp(request);
  }

  if (!session) {
    if (pathname.startsWith("/api/")) return apiError(401, "unauthenticated", "Sign in first.");
    return redirectTo(request, "/login", `${pathname}${search}`);
  }

  const response = withCsp(request);
  if (needsRefresh(session, now) && pathname !== "/api/logout") {
    response.cookies.set(SESSION_COOKIE, await sealSession(secret, now, session.issuedAt), SESSION_COOKIE_OPTIONS);
  }
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
