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
  const n = typeof value === "string" && /^\d{1,4}$/.test(value) ? Number(value) : 1;
  return Math.min(Math.max(n, 1), 1000);
}
