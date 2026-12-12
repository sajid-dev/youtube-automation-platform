import { describe, expect, it } from "vitest";

import { GET } from "@/app/api/health/route";

describe("/api/health", () => {
  it("answers ok without data and is not cached", async () => {
    const res = GET();
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    expect(res.headers.get("cache-control")).toBe("no-store");
  });
});
