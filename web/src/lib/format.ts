// Display helpers. Times are shown in the one time zone, settings.timezone (2026-12-06), which the
// database layer passes to setDisplayTimeZone; UTC until it is known or when it is not a valid zone.
let displayZone = "UTC";
let dateTime = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: displayZone });

/** Sets the zone times are shown in; returns the zone in use (an unknown name keeps UTC). */
export function setDisplayTimeZone(zone: string | null | undefined): string {
  const next = zone && zone.trim() ? zone.trim() : "UTC";
  if (next === displayZone) return displayZone;
  try {
    dateTime = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: next });
    displayZone = next;
  } catch {
    dateTime = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
    displayZone = "UTC";
  }
  return displayZone;
}

export function displayTimeZone(): string {
  return displayZone;
}

export function formatDateTime(value: Date | string | null | undefined): string {
  if (!value) return "—";
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? "—" : dateTime.format(d);
}

export function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `$${value.toFixed(2)}`;
}

// Channel budgets cover a calendar day, month or year (channels.budget_period, FR-1411).
export const BUDGET_PERIODS = ["day", "month", "year"] as const;
export type BudgetPeriod = (typeof BUDGET_PERIODS)[number];
// Days a period counts for, as the database compares channel budgets with the daily cap (channel_budget_per_day()).
export const BUDGET_PERIOD_DAYS: Record<BudgetPeriod, number> = { day: 1, month: 30, year: 365 };
const PERIOD_NOW: Record<BudgetPeriod, string> = { day: "today", month: "this month", year: "this year" };

/** A channel budget such as "$300.00 a month"; "—" when the channel has none. */
export function formatBudget(amount: number | null | undefined, period: BudgetPeriod | null | undefined): string {
  if (amount === null || amount === undefined) return "—";
  return `${formatUsd(Number(amount))} a ${period ?? "day"}`;
}

/** The current period in words: "today", "this month" or "this year". */
export function periodNow(period: BudgetPeriod | null | undefined): string {
  return PERIOD_NOW[period ?? "day"];
}

/** A budget as its average per day (a month as 30 days, a year as 365). */
export function budgetPerDay(amount: number | null | undefined, period: BudgetPeriod | null | undefined): number {
  return amount === null || amount === undefined ? 0 : Number(amount) / BUDGET_PERIOD_DAYS[period ?? "day"];
}

export function formatDuration(from: Date | null, to: Date | null): string {
  if (!from || !to) return "—";
  const s = Math.max(0, Math.round((to.getTime() - from.getTime()) / 1000));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

export function label(value: string | null | undefined): string {
  return value ? value.replace(/_/g, " ") : "—";
}

// Search-parameter parsing for filter forms: anything unexpected is ignored, never passed to SQL.
export function intParam(value: unknown): number | undefined {
  return typeof value === "string" && /^\d{1,18}$/.test(value) ? Number(value) : undefined;
}
export function dateParam(value: unknown): string | undefined {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(value)) ? value : undefined;
}
export function enumParam<T extends string>(value: unknown, allowed: readonly T[]): T | undefined {
  return typeof value === "string" && (allowed as readonly string[]).includes(value) ? (value as T) : undefined;
}

/** Free-text search parameter: trimmed, at most 100 characters, or undefined. */
export function textParam(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  const t = value.trim().slice(0, 100);
  return t ? t : undefined;
}

/** Page number from the query string (1 when absent or invalid; at most 1000). */
export function pageParam(value: unknown): number {
  const n = typeof value === "string" && /^\d{1,6}$/.test(value) ? Number(value) : 1;
  return Math.min(Math.max(n, 1), 100_000);
}

/** The page numbers a pager shows: the first, the last, and two either side of the current one, with
 * null where pages are left out ([1, null, 6, 7, 8, 9, 10, null, 40]). */
export function pageWindow(page: number, pages: number): (number | null)[] {
  const keep = new Set([1, pages]);
  for (let p = page - 2; p <= page + 2; p++) if (p >= 1 && p <= pages) keep.add(p);
  const out: (number | null)[] = [];
  let prev = 0;
  for (const p of [...keep].sort((x, y) => x - y)) {
    if (p - prev === 2) out.push(p - 1);
    else if (p - prev > 2) out.push(null);
    out.push(p);
    prev = p;
  }
  return out;
}
