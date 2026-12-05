import { describe, expect, it } from "vitest";

import { safeUrl, SCORE_KEYS, scoreList } from "@/server/queries/niches";
import { ActionBody, DecisionBody } from "@/server/schemas";

describe("niche page helpers", () => {
  it("lists the five criteria in order, with gaps for missing or malformed scores", () => {
    const list = scoreList({ demand: { score: 7.5, rationale: "r" }, competition: { score: "x", rationale: 1 } } as never);
    expect(list.map((s) => s.key)).toEqual([...SCORE_KEYS]);
    expect(list[0]).toEqual({ key: "demand", score: 7.5, rationale: "r" });
    expect(list[1]).toEqual({ key: "competition", score: null, rationale: "" });
    expect(scoreList(null).every((s) => s.score === null)).toBe(true);
  });

  it("links only http(s) evidence URLs", () => {
    expect(safeUrl("https://example.org/a?b=1")).toBe("https://example.org/a?b=1");
    expect(safeUrl("javascript:alert(1)")).toBeNull();
    expect(safeUrl("https://example.org/\"><script>")).toBeNull();
  });
});

describe("niche and link decision bodies", () => {
  it("accepts approve and reject with a reason for niches and channel links", () => {
    expect(DecisionBody.safeParse({ subject_type: "niche", subject_id: 3, decision: "approve" }).success).toBe(true);
    expect(DecisionBody.safeParse({ subject_type: "channel_link", subject_id: 3, decision: "reject", reason: "not a fit" }).success).toBe(true);
  });

  it("refuses a rejection without a reason and unknown fields", () => {
    expect(DecisionBody.safeParse({ subject_type: "niche", subject_id: 3, decision: "reject" }).success).toBe(false);
    expect(DecisionBody.safeParse({ subject_type: "niche", subject_id: 3, decision: "approve", extra: 1 }).success).toBe(false);
  });

  it("accepts run_niche_discovery without fields and produce_now with a format", () => {
    expect(ActionBody.safeParse({ action: "run_niche_discovery" }).success).toBe(true);
    expect(ActionBody.safeParse({ action: "run_niche_discovery", count: 5 }).success).toBe(false);
    expect(ActionBody.safeParse({ action: "produce_now", subject_id: 2, format: "long" }).success).toBe(true);
    expect(ActionBody.safeParse({ action: "produce_now", subject_id: 2 }).success).toBe(false);
  });
});
