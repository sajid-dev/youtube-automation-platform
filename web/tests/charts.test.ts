import { describe, expect, it } from "vitest";

import { dayRange, MAX_SERIES, niceScale, percent, stackTotals, toMatrix } from "@/lib/charts";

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
