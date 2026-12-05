// Liveness for the Compose health check. No authentication, no data, no dependency checks.
export const dynamic = "force-dynamic";

export function GET(): Response {
  return Response.json({ ok: true }, { headers: { "Cache-Control": "no-store" } });
}
