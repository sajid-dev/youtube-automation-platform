import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { rangeLabel } from "@/lib/charts";
import { type Period, withQuery } from "@/lib/period";
import { cn } from "@/lib/utils";

// A period chooser: the preset ranges and Custom as tabs. Custom opens From / To date and time fields (a GET
// form, so the page works without scripts), starting from the period shown. `keep` holds the page's other
// query parameters, kept on every choice.
export function RangePicker({ path, presets, period, keep = {}, error, className }: {
  path: string; presets: readonly number[]; period: Period; keep?: Record<string, string | undefined>; error?: string;
  className?: string;
}) {
  const custom = period.choice.kind === "custom";
  const current = period.choice.kind === "preset" ? period.choice.days : null;
  return (
    <div className={cn("flex flex-col gap-2", className)} data-testid="range-picker">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Segmented label="Range" items={[
          ...presets.map((d) => ({ href: withQuery(path, { ...keep, days: String(d) }), label: rangeLabel(d), current: d === current })),
          { href: withQuery(path, { ...keep, from: period.from, to: period.to }), label: "Custom", current: custom },
        ]} />
        {custom ? (
          // keyed by the range, so the fields show the range in use after every change
          <form key={`${period.from}|${period.to}`} method="get" action={path} aria-label="Custom date and time range"
            className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            {Object.entries(keep).map(([k, v]) => (v ? <input key={k} type="hidden" name={k} value={v} /> : null))}
            <label className="inline-flex items-center gap-2">From
              <Input type="datetime-local" name="from" defaultValue={period.from} required className="w-auto text-sm" /></label>
            <label className="inline-flex items-center gap-2">to
              <Input type="datetime-local" name="to" defaultValue={period.to} required className="w-auto text-sm" /></label>
            <Button type="submit">Apply</Button>
          </form>
        ) : null}
      </div>
      {error ? <p role="alert" className="text-sm text-destructive" data-testid="range-error">{error}</p> : null}
    </div>
  );
}
