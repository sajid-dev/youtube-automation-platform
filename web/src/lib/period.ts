// The period a page shows (FR-1702, FR-1714, FR-1716, FR-1412; Operator decisions 2026-12-07): one of the
// preset ranges (the last N budget days, today included) or a date and time range the Operator enters,
// read in the production timezone, at most three years long. Pure functions, shared with the tests.

import { grainFor, type Grain, rangeParam, rangePhrase } from "@/lib/charts";

// Three years: a date to the same date three years on, both whole days and a leap day included.
export const MAX_PERIOD_DAYS = 1097;

export type PeriodChoice = { kind: "preset"; days: number } | { kind: "custom"; from: string; to: string };

/** A period as the server resolved it: local start and end (minutes, end included) and the instants
 * they stand for (end excluded). */
export type Period = {
  choice: PeriodChoice; from: string; to: string; start: Date; end: Date; grain: Grain; label: string;
};

/** "2026-12-07T14:30" from a date and time (datetime-local) or a date: a date alone is 00:00 for a start
 * and 23:59 for an end. Anything else, or a day that does not exist, is undefined. */
export function dateTimeParam(value: unknown, end = false): string | undefined {
  if (typeof value !== "string") return undefined;
  const m = /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d{1,3})?)?)?$/.exec(value.trim());
  if (!m) return undefined;
  const out = `${m[1]}T${m[2] ?? (end ? "23" : "00")}:${m[3] ?? (end ? "59" : "00")}`;
  const d = new Date(`${out}:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 16) === out ? out : undefined;
}

/** Minutes from one local time to another, the end minute included. */
export function periodMinutes(from: string, to: string): number {
  return (Date.parse(`${to}:00Z`) - Date.parse(`${from}:00Z`)) / 60000 + 1;
}

const given = (v: unknown) => typeof v === "string" && v.trim() !== "";

/** The period of the query string: ?from=&to= (a date and time range) wins over ?days= (a preset).
 * A range that cannot be used falls back to the default preset, with the reason. */
export function periodChoice(
  sp: Record<string, unknown>, presets: readonly number[], fallback: number,
): { choice: PeriodChoice; error?: string } {
  if (!given(sp.from) && !given(sp.to)) return { choice: { kind: "preset", days: rangeParam(sp.days, presets, fallback) } };
  const back = { kind: "preset", days: fallback } as const;
  const from = dateTimeParam(sp.from);
  const to = dateTimeParam(sp.to, true);
  if (!from || !to) return { choice: back, error: "Enter both a start and an end, each a date and a time." };
  if (from > to) return { choice: back, error: "The start must not be after the end." };
  if (periodMinutes(from, to) > MAX_PERIOD_DAYS * 1440) return { choice: back, error: "A period can be at most 3 years long." };
  return { choice: { kind: "custom", from, to } };
}

/** The query parameters that select this period again (for links that change something else). */
export function periodQuery(choice: PeriodChoice): Record<string, string> {
  return choice.kind === "preset" ? { days: String(choice.days) } : { from: choice.from, to: choice.to };
}

/** The grain of a period's charts. */
export function periodGrain(from: string, to: string): Grain {
  return grainFor(periodMinutes(from, to));
}

/** A period in words: "the last 30 days", "today", or "2026-12-01 09:00 to 2026-12-07 18:30". */
export function periodLabel(choice: PeriodChoice): string {
  return choice.kind === "preset" ? rangePhrase(choice.days) : `${choice.from.replace("T", " ")} to ${choice.to.replace("T", " ")}`;
}

/** A URL path with the given query parameters (empty ones left out). */
export function withQuery(path: string, params: Record<string, string | undefined>): string {
  const q = new URLSearchParams(Object.entries(params).filter((e): e is [string, string] => typeof e[1] === "string" && e[1] !== ""));
  const s = q.toString();
  return s ? `${path}?${s}` : path;
}

