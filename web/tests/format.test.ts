import { afterEach, describe, expect, it } from "vitest";

import { budgetPerDay, displayTimeZone, formatBudget, formatDateTime, periodNow, setDisplayTimeZone } from "@/lib/format";

// The one time zone (2026-12-06): times are shown in settings.timezone, whatever the container runs in.
describe("display time zone", () => {
  afterEach(() => setDisplayTimeZone(null));

  it("shows times in the configured zone", () => {
    const t = new Date("2026-12-07T04:30:00Z");
    setDisplayTimeZone("America/Chicago");
    expect(formatDateTime(t)).toBe("6 Dec 2026, 22:30");
    setDisplayTimeZone("Europe/London");
    expect(formatDateTime(t)).toBe("7 Dec 2026, 04:30");
  });

  it("falls back to UTC when unset or unknown", () => {
    expect(setDisplayTimeZone(null)).toBe("UTC");
    expect(setDisplayTimeZone("Mars/Olympus")).toBe("UTC");
    expect(displayTimeZone()).toBe("UTC");
  });
});

// Channel budgets per day, month or year (FR-1411).
describe("channel budgets", () => {
  it("names the amount and its period", () => {
    expect(formatBudget(300, "month")).toBe("$300.00 a month");
    expect(formatBudget(12, "day")).toBe("$12.00 a day");
    expect(formatBudget(null, "day")).toBe("—");
    expect(periodNow("year")).toBe("this year");
  });

  it("counts a budget as its average per day, as the database compares it with the daily cap", () => {
    expect(budgetPerDay(300, "month")).toBe(10);
    expect(budgetPerDay(3650, "year")).toBe(10);
    expect(budgetPerDay(12, "day")).toBe(12);
    expect(budgetPerDay(null, "month")).toBe(0);
  });
});
