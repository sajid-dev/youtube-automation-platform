// Pure chart helpers (no React, no DOM) so they can be unit-tested. Charts are drawn as SVG by
// src/components/charts.tsx; colours come from CSS classes .sN / .lN (globals.css), validated for
// both themes with the dataviz palette validator.

export const MAX_SERIES = 8; // categorical slots; more series fold into "Other"
// Ranges in days, up to three years (operator request 2026-12-07). Each ends today (budget day).
export const RANGES = [7, 30, 90, 365, 1095] as const;
export type Range = (typeof RANGES)[number];

export type Row = { day: string; key: string; value: number };
export type Series = { key: string; slot: number; values: number[] };
// days: the bucket starts (YYYY-MM-DD); grain: how long a bucket is (a day unless said otherwise).
export type Matrix = { days: string[]; series: Series[]; grain?: Grain };

/** "7 days", "1 year", "3 years"; 1 is "Today". */
export function rangeLabel(days: number): string {
  if (days === 1) return "Today";
  if (days % 365 === 0) return days === 365 ? "1 year" : `${days / 365} years`;
  return `${days} days`;
}

/** A range in a sentence: "today", "the last 7 days", "the last year", "the last 3 years". */
export function rangePhrase(days: number): string {
  return days === 1 ? "today" : days === 365 ? "the last year" : `the last ${rangeLabel(days)}`;
}

/** The ?days= value of a page, one of `allowed`, else `fallback`. */
export function rangeParam<T extends number, F extends T | undefined>(value: unknown, allowed: readonly T[], fallback: F): T | F {
  const n = typeof value === "string" && /^\d{1,4}$/.test(value) ? Number(value) : NaN;
  return (allowed as readonly number[]).includes(n) ? (n as T) : fallback;
}

// Charts add up hours over a short period, days up to 90 days, weeks (Monday first) up to a year and
// calendar months beyond, so a bar stays readable. Bucket keys are local times: "YYYY-MM-DDTHH:00" for an
// hour, "YYYY-MM-DD" otherwise.
export type Grain = "hour" | "day" | "week" | "month";

/** The grain for a period of `minutes`: hours up to 3 days, days up to 92, weeks up to 367, else months. */
export function grainFor(minutes: number): Grain {
  const days = minutes / 1440;
  return days <= 3 ? "hour" : days <= 92 ? "day" : days <= 367 ? "week" : "month";
}

/** The grain for the last `days` days (a preset). */
export function grainOf(days: number): Grain {
  return grainFor(days * 1440);
}

function parseLocal(local: string): Date {
  return new Date(`${local.length === 10 ? `${local}T00:00` : local.slice(0, 16)}:00Z`);
}

/** The start of the bucket holding `local` (a date, or a date and time): its hour, the day itself, its
 * week's Monday, or the 1st of its month. */
export function bucketStart(local: string, grain: Grain): string {
  const d = parseLocal(local);
  if (grain === "hour") return `${d.toISOString().slice(0, 13)}:00`;
  if (grain === "week") d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  if (grain === "month") d.setUTCDate(1);
  return d.toISOString().slice(0, 10);
}

/** Every bucket start from the one holding `from` to the one holding `to`, in order. */
export function bucketRange(from: string, to: string, grain: Grain): string[] {
  if (grain === "day") return dayRange(from.slice(0, 10), to.slice(0, 10));
  const out: string[] = [];
  const d = parseLocal(bucketStart(from, grain));
  const end = parseLocal(to);
  while (d <= end && out.length < 1200) {
    out.push(grain === "hour" ? `${d.toISOString().slice(0, 13)}:00` : d.toISOString().slice(0, 10));
    if (grain === "hour") d.setUTCHours(d.getUTCHours() + 1);
    else if (grain === "week") d.setUTCDate(d.getUTCDate() + 7);
    else d.setUTCMonth(d.getUTCMonth() + 1);
  }
  return out;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Axis label of a bucket: "7/12 14:00" for an hour, "7/12" for a day or week, "Dec 26" for a month. */
export function bucketTick(start: string, grain: Grain = "day"): string {
  if (grain === "hour") return `${shortDay(start.slice(0, 10))} ${start.slice(11, 16)}`;
  if (grain !== "month") return shortDay(start);
  const [y, m] = start.split("-");
  return `${MONTHS[Number(m) - 1]} ${y!.slice(2)}`;
}

/** A bucket in words: "2026-12-07 14:00", "2026-12-07", "Week of 2026-12-07", "Dec 2026". */
export function bucketName(start: string, grain: Grain = "day"): string {
  if (grain === "hour") return start.replace("T", " ");
  if (grain === "week") return `Week of ${start}`;
  if (grain === "month") return `${MONTHS[Number(start.slice(5, 7)) - 1]} ${start.slice(0, 4)}`;
  return start;
}

/** "an hour", "a day", "a week", "a month". */
export function aGrain(grain: Grain = "day"): string {
  return grain === "hour" ? "an hour" : `a ${grain}`;
}

/** Every day from `from` to `to` inclusive, as YYYY-MM-DD (UTC arithmetic on calendar dates). */
export function dayRange(from: string, to: string): string[] {
  const out: string[] = [];
  const d = new Date(`${from}T00:00:00Z`);
  const end = new Date(`${to}T00:00:00Z`);
  while (d <= end && out.length < 400) {
    out.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return out;
}

/** Rows to a day × series matrix. Series are ordered by total (largest first); past MAX_SERIES - 1 the
 * rest fold into "Other", so no generated colour is ever needed. Slots follow that order. Rows outside
 * `days` are ignored. */
export function toMatrix(rows: Row[], days: string[], grain: Grain = "day"): Matrix {
  const inRange = new Set(days);
  rows = rows.filter((r) => inRange.has(r.day));
  const totals = new Map<string, number>();
  for (const r of rows) totals.set(r.key, (totals.get(r.key) ?? 0) + r.value);
  let keys = [...totals.keys()].sort((a, b) => (totals.get(b)! - totals.get(a)!) || a.localeCompare(b));
  const folded = new Set<string>();
  if (keys.length > MAX_SERIES) {
    keys.slice(MAX_SERIES - 1).forEach((k) => folded.add(k));
    keys = [...keys.slice(0, MAX_SERIES - 1), "Other"];
  }
  const index = new Map(days.map((d, i) => [d, i]));
  const series = keys.map((key, i) => ({ key, slot: i + 1, values: days.map(() => 0) }));
  const byKey = new Map(series.map((s) => [s.key, s]));
  for (const r of rows) {
    const i = index.get(r.day);
    if (i === undefined) continue;
    const s = byKey.get(folded.has(r.key) ? "Other" : r.key);
    if (s) s.values[i] = (s.values[i] ?? 0) + r.value;
  }
  return { days, series, grain };
}

/** A clean axis maximum and its ticks (1, 2, 2.5 or 5 × 10^n steps; at least `min` so an empty chart
 * still has an axis). */
export function niceScale(max: number, ticks = 4, min = 1): { max: number; ticks: number[] } {
  const target = Math.max(max, min) / ticks;
  const pow = 10 ** Math.floor(Math.log10(target));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => s >= target) ?? 10 * pow;
  const top = Math.ceil(Math.max(max, min) / step - 1e-9) * step;
  const out: number[] = [];
  for (let v = 0; v <= top + step / 2; v += step) out.push(Number(v.toFixed(10)));
  return { max: top, ticks: out };
}

/** Per-day totals across series (stacked height). */
export function stackTotals(m: Matrix): number[] {
  return m.days.map((_, i) => m.series.reduce((sum, s) => sum + (s.values[i] ?? 0), 0));
}

export function formatTick(v: number, money: boolean): string {
  const text = Math.abs(v) >= 10_000 ? `${Math.round(v / 1000)}K` : Number.isInteger(v) ? v.toLocaleString("en-US") : v.toFixed(2);
  return money ? `$${text}` : text;
}

export function shortDay(day: string): string {
  const [, m, d] = day.split("-");
  return `${Number(d)}/${Number(m)}`;
}

/** Ratio as a percentage text, or "—" when nothing was decided. */
export function percent(part: number, whole: number): string {
  return whole > 0 ? `${Math.round((100 * part) / whole)}%` : "—";
}
