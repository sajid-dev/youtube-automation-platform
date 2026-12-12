import "server-only";

import { periodGrain, periodLabel, type Period, type PeriodChoice } from "@/lib/period";
import { queryOne } from "@/server/db";

// The production timezone, as the database reads it (budget days follow it: budget_today()).
export const TZ = `coalesce(setting('timezone') #>> '{}', 'UTC')`;

/** A preset or a date and time range, as local start and end and the instants they stand for. A preset of
 * N days runs from the start of the budget day N - 1 days ago to the end of today, so it holds exactly
 * the cost entries of those budget days. */
export async function resolvePeriod(choice: PeriodChoice): Promise<Period> {
  const preset = choice.kind === "preset";
  const row = await queryOne<{ from: string; to: string; start: Date; end: Date }>(
    `SELECT x.f AS from, x.t AS to, (x.f::timestamp AT TIME ZONE x.tz) AS start,
            ((x.t::timestamp + interval '1 minute') AT TIME ZONE x.tz) AS end
       FROM (SELECT CASE WHEN $1::int IS NULL THEN $2::text
                         ELSE to_char(budget_today() - ($1::int - 1), 'YYYY-MM-DD') || 'T00:00' END AS f,
                    CASE WHEN $1::int IS NULL THEN $3::text
                         ELSE to_char(budget_today(), 'YYYY-MM-DD') || 'T23:59' END AS t,
                    ${TZ} AS tz) x`,
    [preset ? choice.days : null, preset ? null : choice.from, preset ? null : choice.to]);
  const { from, to, start, end } = row!;
  return { choice, from, to, start, end, grain: periodGrain(from, to), label: periodLabel(choice) };
}

/** SQL: the bucket key of a timestamp column for the period's grain, as the charts expect it. */
export function bucketSql(column: string, grain: Period["grain"]): string {
  return grain === "hour"
    ? `to_char(date_trunc('hour', ${column} AT TIME ZONE ${TZ}), 'YYYY-MM-DD"T"HH24:00')`
    : `to_char(date_trunc('${grain}', ${column} AT TIME ZONE ${TZ})::date, 'YYYY-MM-DD')`;
}
