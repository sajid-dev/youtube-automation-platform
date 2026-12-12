import { NextResponse, type NextRequest } from "next/server";

import { config as appConfig } from "@/server/config";
import { buildCsp, newNonce } from "@/server/csp";
import { apiError, isSameOrigin } from "@/server/http";
import { getWebUser } from "@/server/queries/users";
import { needsRefresh, readSession, sealSession, SESSION_COOKIE, SESSION_COOKIE_OPTIONS, userIdOf, type SessionData } from "@/server/session";

// Runs before every page and API route (not static build files):
//   0. a Host that is not this machine's own name -> 403 forbidden_host
//   1. POST/PUT/PATCH/DELETE without this site's Origin  -> 403 forbidden_origin
//   2. no valid session: pages -> redirect to /login, /api/* -> 401 unauthenticated
//      (except /login, /signup, /api/login, /api/signup, /api/health). A session of an account that was
//      disabled or no longer exists counts as none, and its cookie is cleared (FR-1719).
//   3. sliding session refresh and the nonce-based Content-Security-Policy
// Route handlers rely on this; contracts/web-app.md "Rules for every route".
const PUBLIC_PATHS = new Set(["/login", "/signup", "/api/login", "/api/signup", "/api/health"]);
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
// The app is served to this machine only. A foreign name pointed at 127.0.0.1 (DNS rebinding) would pass the
// Origin check below, and sign-up is open.
const LOCAL_HOST = /^(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?$/i;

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

// The Operator's session needs no lookup; an account's is valid only while web_users says it is active. When
// the database does not answer, the account's request is refused rather than let through.
async function accountActive(session: SessionData): Promise<boolean> {
  const id = userIdOf(session.sub);
  if (id === null) return true;
  try {
    return (await getWebUser(id))?.status === "active";
  } catch {
    return false;
  }
}

function signedOut(response: NextResponse): NextResponse {
  response.cookies.set(SESSION_COOKIE, "", { ...SESSION_COOKIE_OPTIONS, maxAge: 0 });
  return response;
}

export async function proxy(request: NextRequest): Promise<NextResponse> {
  const { pathname, search } = request.nextUrl;

  if (!LOCAL_HOST.test(request.headers.get("host") ?? "")) {
    return apiError(403, "forbidden_host", "Open the application at http://localhost.");
  }

  if (!SAFE_METHODS.has(request.method) && !isSameOrigin(request)) {
    return apiError(403, "forbidden_origin", "This request did not come from the application's own pages.");
  }

  const secret = appConfig().WEB_SESSION_SECRET;
  const now = Date.now();
  const sealed = await readSession(request.cookies.get(SESSION_COOKIE)?.value, secret, now);
  const session = sealed && (await accountActive(sealed)) ? sealed : null;

  if (PUBLIC_PATHS.has(pathname)) {
    if ((pathname === "/login" || pathname === "/signup") && session && request.method === "GET") return redirectTo(request, "/");
    return withCsp(request);
  }

  if (!session) {
    const refused = pathname.startsWith("/api/") ? apiError(401, "unauthenticated", "Sign in first.")
      : redirectTo(request, "/login", `${pathname}${search}`);
    return sealed ? signedOut(refused) : refused;
  }

  const response = withCsp(request);
  if (needsRefresh(session, now) && pathname !== "/api/logout") {
    response.cookies.set(SESSION_COOKIE, await sealSession(secret, now, session.issuedAt, session.sub), SESSION_COOKIE_OPTIONS);
  }
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
