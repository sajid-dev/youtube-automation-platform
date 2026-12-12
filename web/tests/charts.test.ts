import { describe, expect, it } from "vitest";

import {
  bucketName, bucketRange, bucketStart, bucketTick, dayRange, grainOf, MAX_SERIES, niceScale, percent, rangeLabel, rangeParam, rangePhrase,
  RANGES, stackTotals, toMatrix,
} from "@/lib/charts";

describe("chart helpers", () => {
  it("lists every day of a range, across a month end", () => {
    expect(dayRange("2026-11-29", "2026-12-02")).toEqual(["2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02"]);
  });

  it("builds a day × series matrix ordered by total, zero where nothing happened", () => {
    const m = toMatrix([{ day: "2026-12-01", key: "fal", value: 1 }, { day: "2026-12-02", key: "anthropic", value: 3 },
      { day: "2026-12-02", key: "fal", value: 0.5 }, { day: "2026-11-01", key: "fal", value: 9 }], ["2026-12-01", "2026-12-02"]);
    expect(m.series.map((s) => [s.key, s.slot, s.values])).toEqual([["anthropic", 1, [0, 3]], ["fal", 2, [1, 0.5]]]);
    expect(stackTotals(m)).toEqual([1, 3.5]);
  });

  it("folds series past the palette into Other, keeping the sum", () => {
    const rows = Array.from({ length: 11 }, (_, i) => ({ day: "2026-12-01", key: `p${i}`, value: 11 - i }));
    const m = toMatrix(rows, ["2026-12-01"]);
    expect(m.series).toHaveLength(MAX_SERIES);
    expect(m.series.at(-1)!.key).toBe("Other");
    expect(stackTotals(m)[0]).toBe(rows.reduce((s, r) => s + r.value, 0));
  });

  it("chooses clean axis steps", () => {
    expect(niceScale(7.3)).toEqual({ max: 8, ticks: [0, 2, 4, 6, 8] });
    expect(niceScale(0).max).toBe(1);
    expect(niceScale(0.37, 4, 0.01).ticks.at(-1)).toBeCloseTo(0.4);
  });

  it("shows a percentage only when something was decided", () => {
    expect(percent(3, 4)).toBe("75%");
    expect(percent(0, 0)).toBe("—");
  });
});

describe("ranges up to three years", () => {
  it("offers 7 days to 3 years and names them", () => {
    expect(RANGES).toEqual([7, 30, 90, 365, 1095]);
    expect(RANGES.map(rangeLabel)).toEqual(["7 days", "30 days", "90 days", "1 year", "3 years"]);
    expect(rangeLabel(1)).toBe("Today");
    expect([1, 7, 365, 1095].map(rangePhrase)).toEqual(["today", "the last 7 days", "the last year", "the last 3 years"]);
  });

  it("reads ?days= as one of the offered ranges, else the fallback", () => {
    expect(rangeParam("1095", RANGES, 30)).toBe(1095);
    expect(rangeParam("400", RANGES, 30)).toBe(30);
    expect(rangeParam("1095abc", RANGES, 30)).toBe(30);
    expect(rangeParam(undefined, RANGES, undefined)).toBeUndefined();
  });

  it("adds days into weeks past 90 days and into months past a year", () => {
    expect([7, 30, 90, 365, 1095].map(grainOf)).toEqual(["day", "day", "day", "week", "month"]);
  });

  it("starts weeks on Monday and months on the 1st", () => {
    expect(bucketStart("2026-12-06", "week")).toBe("2026-11-30"); // a Sunday
    expect(bucketStart("2026-12-07", "week")).toBe("2026-12-07"); // a Monday
    expect(bucketStart("2026-12-07", "month")).toBe("2026-12-01");
    expect(bucketStart("2026-12-07", "day")).toBe("2026-12-07");
  });

  it("lists every bucket of a range, the first one holding the range start", () => {
    expect(bucketRange("2026-11-29", "2026-12-07", "week")).toEqual(["2026-11-23", "2026-11-30", "2026-12-07"]);
    expect(bucketRange("2026-11-15", "2027-01-31", "month")).toEqual(["2026-11-01", "2026-12-01", "2027-01-01"]);
    const three = bucketRange("2023-12-09", "2026-12-07", "month");
    expect(three).toHaveLength(37);
    expect([three[0], three.at(-1)]).toEqual(["2023-12-01", "2026-12-01"]);
    expect(bucketRange("2025-12-08", "2026-12-07", "week")).toHaveLength(53);
  });

  it("labels buckets on the axis and in words", () => {
    expect(bucketTick("2026-12-07", "week")).toBe("7/12");
    expect(bucketTick("2026-12-01", "month")).toBe("Dec 26");
    expect(bucketName("2026-11-30", "week")).toBe("Week of 2026-11-30");
    expect(bucketName("2026-12-01", "month")).toBe("Dec 2026");
    expect(bucketName("2026-12-07")).toBe("2026-12-07");
  });

  it("keeps the grain on the matrix", () => {
    const m = toMatrix([{ day: "2026-12-01", key: "fal", value: 2 }], ["2026-11-01", "2026-12-01"], "month");
    expect(m.grain).toBe("month");
    expect(m.series[0]?.values).toEqual([0, 2]);
  });
});
