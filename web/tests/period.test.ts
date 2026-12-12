import { describe, expect, it } from "vitest";

import { bucketName, bucketRange, bucketStart, bucketTick, grainFor, RANGES } from "@/lib/charts";
import { pageWindow, pageParam } from "@/lib/format";
import { dateTimeParam, periodChoice, periodGrain, periodLabel, periodMinutes, periodQuery, withQuery } from "@/lib/period";

describe("date and time ranges", () => {
  it("reads a date and time, or a date alone as the start or end of that day", () => {
    expect(dateTimeParam("2026-12-07T14:30")).toBe("2026-12-07T14:30");
    expect(dateTimeParam("2026-12-07T14:30:59.123")).toBe("2026-12-07T14:30");
    expect(dateTimeParam("2026-12-07")).toBe("2026-12-07T00:00");
    expect(dateTimeParam("2026-12-07", true)).toBe("2026-12-07T23:59");
    for (const bad of ["2026-02-30T10:00", "2026-12-07T24:00", "07/12/2026", "", 5, undefined]) expect(dateTimeParam(bad)).toBeUndefined();
  });

  it("prefers From and To over a preset, and keeps the preset otherwise", () => {
    expect(periodChoice({ days: "365" }, RANGES, 30).choice).toEqual({ kind: "preset", days: 365 });
    expect(periodChoice({ days: "365", from: "", to: "" }, RANGES, 30).choice).toEqual({ kind: "preset", days: 365 });
    expect(periodChoice({ days: "7", from: "2026-12-01T09:00", to: "2026-12-07T18:30" }, RANGES, 30).choice)
      .toEqual({ kind: "custom", from: "2026-12-01T09:00", to: "2026-12-07T18:30" });
  });

  it("refuses a range it cannot use and says why, falling back to the default", () => {
    const back = { kind: "preset", days: 30 };
    expect(periodChoice({ from: "2026-12-01T09:00" }, RANGES, 30)).toEqual({ choice: back, error: expect.stringMatching(/both a start and an end/) });
    expect(periodChoice({ from: "2026-12-07T10:00", to: "2026-12-07T09:59" }, RANGES, 30).error).toMatch(/not be after/);
    expect(periodChoice({ from: "2023-01-01T00:00", to: "2026-12-07T00:00" }, RANGES, 30).error).toMatch(/at most 3 years/);
    expect(periodChoice({ from: "2023-12-07T00:00", to: "2026-12-07T23:59" }, RANGES, 30).error).toBeUndefined();
    expect(periodChoice({ from: "2023-12-07T00:00", to: "2026-12-08T00:00" }, RANGES, 30).error).toMatch(/at most 3 years/);
  });

  it("counts minutes with the end minute included and picks the chart grain from the length", () => {
    expect(periodMinutes("2026-12-07T00:00", "2026-12-07T23:59")).toBe(1440);
    expect(periodGrain("2026-12-07T00:00", "2026-12-09T23:59")).toBe("hour");
    expect(periodGrain("2026-12-01T00:00", "2026-12-07T23:59")).toBe("day");
    expect(grainFor(365 * 1440)).toBe("week");
    expect(grainFor(1095 * 1440)).toBe("month");
  });

  it("buckets hours", () => {
    expect(bucketStart("2026-12-07T14:37", "hour")).toBe("2026-12-07T14:00");
    expect(bucketRange("2026-12-07T22:15", "2026-12-08T01:00", "hour")).toEqual(
      ["2026-12-07T22:00", "2026-12-07T23:00", "2026-12-08T00:00", "2026-12-08T01:00"]);
    expect(bucketTick("2026-12-07T14:00", "hour")).toBe("7/12 14:00");
    expect(bucketName("2026-12-07T14:00", "hour")).toBe("2026-12-07 14:00");
    expect(bucketRange("2026-12-01T09:00", "2026-12-03T18:00", "day")).toEqual(["2026-12-01", "2026-12-02", "2026-12-03"]);
  });

  it("words and links a period", () => {
    expect(periodLabel({ kind: "preset", days: 1095 })).toBe("the last 3 years");
    expect(periodLabel({ kind: "custom", from: "2026-12-01T09:00", to: "2026-12-07T18:30" })).toBe("2026-12-01 09:00 to 2026-12-07 18:30");
    expect(withQuery("/trends", { ...periodQuery({ kind: "custom", from: "2026-12-01T09:00", to: "2026-12-07T18:30" }), by: "channel", kind: undefined }))
      .toBe("/trends?from=2026-12-01T09%3A00&to=2026-12-07T18%3A30&by=channel");
    expect(withQuery("/usage", { days: "7", kind: "" })).toBe("/usage?days=7");
    expect(withQuery("/usage", {})).toBe("/usage");
  });
});

describe("pages", () => {
  it("shows the first, the last and two either side of the current page", () => {
    expect(pageWindow(1, 1)).toEqual([1]);
    expect(pageWindow(1, 5)).toEqual([1, 2, 3, 4, 5]);
    expect(pageWindow(8, 40)).toEqual([1, null, 6, 7, 8, 9, 10, null, 40]);
    expect(pageWindow(4, 40)).toEqual([1, 2, 3, 4, 5, 6, null, 40]);
    expect(pageWindow(40, 40)).toEqual([1, null, 38, 39, 40]);
  });

  it("reads a page number up to 100,000", () => {
    expect(pageParam("12345")).toBe(12345);
    expect(pageParam("0")).toBe(1);
    expect(pageParam("9999999")).toBe(1);
    expect(pageParam("x")).toBe(1);
  });
});
