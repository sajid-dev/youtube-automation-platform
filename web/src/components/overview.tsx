import type { ComponentProps, ReactNode } from "react";

import { StatusBadge, statusTone, type Tone } from "@/components/status-badge";
import { formatUsd, label } from "@/lib/format";
import { cn } from "@/lib/utils";

// Building blocks of the Overview page: a titled panel, today's videos as one bar by status, and the
// daily budget as a meter.

/** A card with a title row (title, optional description and actions) and a body. */
export function Panel({ title, description, actions, children, className, ...props }:
  Omit<ComponentProps<"section">, "title"> & { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return (
    <section className={cn("flex min-w-0 flex-col rounded-xl border bg-card text-card-foreground shadow-xs", className)} {...props}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 border-b px-5 py-4">
        <div className="flex min-w-0 flex-col gap-1">
          <h2 className="text-sm font-semibold leading-none">{title}</h2>
          {description ? <div className="text-sm text-muted-foreground">{description}</div> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-3 text-sm">{actions}</div> : null}
      </div>
      <div className="flex flex-1 flex-col">{children}</div>
    </section>
  );
}

/** A list of rows inside a Panel. */
export function PanelList({ className, ...props }: ComponentProps<"ul">) {
  return <ul className={cn("divide-y", className)} {...props} />;
}

/** The empty state inside a Panel. */
export function PanelEmpty({ children }: { children: ReactNode }) {
  return <p className="flex flex-1 items-center justify-center px-5 py-10 text-center text-sm text-muted-foreground">{children}</p>;
}

// The bars are SVG: the Content-Security-Policy drops inline styles, and x/width attributes are not styles.
const FILL: Record<Tone, string> = {
  ok: "fill-success", warn: "fill-warning", bad: "fill-destructive", busy: "fill-info", attention: "fill-attention",
  neutral: "fill-muted-foreground/45",
};

/** Today's videos as one bar split by status, with a legend that carries the counts. */
export function StatusBar({ items }: { items: { status: string; count: number }[] }) {
  const total = items.reduce((s, i) => s + i.count, 0);
  if (total === 0) return null;
  return (
    <div className="flex flex-col gap-3" data-testid="status-bar">
      <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted" aria-hidden="true">
        <svg className="block size-full">
          {items.map((i, n) => {
            const before = items.slice(0, n).reduce((s, x) => s + x.count, 0);
            return (
              // The card-coloured stroke is the gap between two segments.
              <rect key={i.status} className={cn("stroke-card stroke-2", FILL[statusTone(i.status)])} y="-1" height="12"
                x={`${(100 * before) / total}%`} width={`${(100 * i.count) / total}%`}>
                <title>{`${label(i.status)}: ${i.count}`}</title>
              </rect>
            );
          })}
        </svg>
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-2 text-sm">
        {items.map((i) => (
          <li key={i.status} className="inline-flex items-center gap-1.5 whitespace-nowrap" data-status={i.status} data-count={i.count}>
            <StatusBadge value={i.status} /><span className="font-medium tabular-nums">{i.count}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Spent and reserved against the daily cap. */
export function BudgetMeter({ cap, spent, reserved }: { cap: number; spent: number; reserved: number }) {
  const pct = (v: number) => (cap > 0 ? Math.min(100, Math.max(0, (100 * v) / cap)) : 0);
  const used = pct(spent + reserved);
  const tone = used >= 100 ? "fill-destructive" : used >= 80 ? "fill-warning" : "fill-success";
  return (
    <div className="flex flex-col gap-2">
      <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-muted" role="meter" aria-label="Daily budget used"
        aria-valuemin={0} aria-valuemax={cap} aria-valuenow={Number((spent + reserved).toFixed(2))}
        aria-valuetext={`${formatUsd(spent + reserved)} of ${formatUsd(cap)}`}>
        <svg className="block size-full" aria-hidden="true">
          <rect className={tone} height="100%" width={`${pct(spent)}%`} />
          <rect className={cn("opacity-40", tone)} height="100%" x={`${pct(spent)}%`} width={`${Math.max(0, used - pct(spent))}%`} />
        </svg>
      </div>
      <div className="flex justify-between text-xs text-muted-foreground tabular-nums">
        <span>{Math.round(used)}% used</span><span>cap {formatUsd(cap)}</span>
      </div>
    </div>
  );
}
