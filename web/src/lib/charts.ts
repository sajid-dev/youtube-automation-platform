// Pure chart helpers (no React, no DOM) so they can be unit-tested. Charts are drawn as SVG by
// src/components/charts.tsx; colours come from CSS classes .sN / .lN (globals.css), validated for
// both themes with the dataviz palette validator.

export const MAX_SERIES = 8; // categorical slots; more series fold into "Other"
export const RANGES = [7, 30, 90] as const;
export type Range = (typeof RANGES)[number];

export type Row = { day: string; key: string; value: number };
export type Series = { key: string; slot: number; values: number[] };
export type Matrix = { days: string[]; series: Series[] };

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
export function toMatrix(rows: Row[], days: string[]): Matrix {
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
  return { days, series };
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
