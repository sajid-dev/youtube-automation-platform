import { describe, expect, it } from "vitest";

import { formatCount, otherUnits, runIdParam, runKindLabel, runTitle } from "@/lib/usage";

// Model usage page helpers (FR-1412).
describe("model usage", () => {
  it("names runs", () => {
    expect(runTitle("video-12")).toBe("Video 12");
    expect(runTitle("day-2026-12-06")).toBe("Calls of 2026-12-06 without a run");
    expect(runTitle("nd-20261206-202930-05de5f")).toBe("nd-20261206-202930-05de5f");
    expect(runKindLabel("niche_discovery")).toBe("Niche discovery");
    expect(runKindLabel("channel_names")).toBe("Channel names");
  });

  it("accepts only run ids of the expected shape", () => {
    expect(runIdParam("nd-20261206-202930-05de5f")).toBe("nd-20261206-202930-05de5f");
    expect(runIdParam("video-12")).toBe("video-12");
    expect(runIdParam("Video 12")).toBeUndefined();
    expect(runIdParam("x'; DROP TABLE videos")).toBeUndefined();
    expect(runIdParam(["video-1"])).toBeUndefined();
  });

  it("formats counts and other units", () => {
    expect(formatCount(115417)).toBe("115,417");
    expect(formatCount(0)).toBe("—");
    expect(otherUnits({ web_searches: 5, images: 1 })).toBe("5 web searches, 1 image");
    expect(otherUnits({ input_tokens: 10 })).toBe("—");
  });
});
