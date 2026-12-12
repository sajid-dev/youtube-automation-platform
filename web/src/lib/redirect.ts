// Where to go after signing in. Only paths on this site: no scheme, no host, no protocol-relative
// `//host`, no backslashes (some browsers treat them as `/`).
export function safeNextPath(value: unknown): string {
  if (typeof value !== "string" || value.length > 2000) return "/";
  if (!value.startsWith("/") || value.startsWith("//") || value.includes("\\")) return "/";
  if (/[\u0000-\u001f]/.test(value)) return "/";
  if (value === "/login" || value.startsWith("/login?") || value === "/signup" || value.startsWith("/signup?") || value.startsWith("/api/")) return "/";
  return value;
}
