import { describe, expect, it } from "vitest";

import { channelNameProblem, channelSlug } from "@/lib/channel-name";

// Must match channel_slug() in db/migrations/20261206000020_niche_channel_names.sql.
describe("channel slug (FR-209)", () => {
  it.each([
    ["Kitchen Physics", "kitchen-physics"],
    ["  Why Food Works!  ", "why-food-works"],
    ["Space in a Minute (2026)", "space-in-a-minute-2026"],
    ["---", ""],
    ["ab-".repeat(30), "ab-".repeat(16) + "ab"],
  ])("%j -> %j", (name, slug) => {
    expect(channelSlug(name)).toBe(slug);
  });

  it("explains names that cannot be used", () => {
    expect(channelNameProblem("Kitchen Physics")).toBeNull();
    expect(channelNameProblem(" ")).not.toBeNull();
    expect(channelNameProblem("!!!")).not.toBeNull();
    expect(channelNameProblem("x".repeat(101))).not.toBeNull();
  });
});
