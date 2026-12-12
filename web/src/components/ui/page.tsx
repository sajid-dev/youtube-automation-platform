import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

import { Icon, type IconName } from "@/components/icons";
import { cn } from "@/lib/utils";
import { TONE, type Tone } from "@/components/ui/tone";

// Page building blocks so every page has the same title row, section spacing, fact list and empty state.

export function Page({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("flex flex-col gap-8", className)} {...props} />;
}

export function PageHeader({ title, description, actions }: { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div className="flex min-w-0 flex-col gap-1">
        <h1 className="text-2xl font-semibold tracking-tight text-balance">{title}</h1>
        {description ? <div className="text-sm text-muted-foreground">{description}</div> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

export function Section({ title, description, actions, children, className, ...props }:
  Omit<ComponentProps<"section">, "title"> & { title: ReactNode; description?: ReactNode; actions?: ReactNode }) {
  return (
    <section className={cn("flex flex-col gap-3", className)} {...props}>
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
        <div className="flex flex-col gap-1">
          <h2 className="text-base font-semibold tracking-tight">{title}</h2>
          {description ? <p className="text-sm text-muted-foreground">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {children}
    </section>
  );
}

/** A list of label / value pairs in a card. */
export function Facts({ className, ...props }: ComponentProps<"dl">) {
  return (
    <dl className={cn("grid grid-cols-1 gap-x-8 gap-y-1 rounded-xl border bg-card p-5 text-sm shadow-xs sm:grid-cols-[minmax(8rem,max-content)_1fr] sm:gap-y-3 [&_dd]:min-w-0 [&_dd]:break-words [&_dt]:text-muted-foreground max-sm:[&_dd]:mb-2", className)} {...props} />
  );
}

export function Empty({ className, ...props }: ComponentProps<"p">) {
  return <p className={cn("rounded-xl border border-dashed px-4 py-6 text-center text-sm text-muted-foreground", className)} {...props} />;
}

/** A row of buttons. */
export function Toolbar({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("flex flex-wrap items-center gap-2", className)} {...props} />;
}

/** Long text such as a script or a description. */
export function TextBlock({ className, ...props }: ComponentProps<"pre">) {
  return <pre className={cn("max-h-[40rem] overflow-auto whitespace-pre-wrap break-words rounded-xl border bg-card p-4 font-mono text-[0.8125rem] leading-relaxed shadow-xs", className)} {...props} />;
}

/** One headline number, with an optional tinted icon. With `href` the whole card is a link. */
export function Stat({ label, value, detail, href, testId, icon, tone = "blue" }: {
  label: ReactNode; value: ReactNode; detail?: ReactNode; href?: string; testId?: string; icon?: IconName; tone?: Tone;
}) {
  const body = (
    <>
      <span className="flex items-center gap-2.5">
        {icon ? <span className={cn("flex size-7 shrink-0 items-center justify-center rounded-md", TONE[tone])}><Icon name={icon} size={15} /></span> : null}
        <span className="text-sm font-medium text-muted-foreground">{label}</span>
      </span>
      <span className="mt-2 text-3xl font-semibold tabular-nums tracking-tight text-foreground" data-testid={testId}>{value}</span>
      {detail ? <span className="text-xs text-muted-foreground">{detail}</span> : null}
    </>
  );
  const box = "flex flex-col gap-1 rounded-xl border bg-card p-5 shadow-xs";
  return href
    ? <Link href={href} className={cn(box, "no-underline transition-colors hover:border-input hover:bg-accent/40 hover:no-underline")}>{body}</Link>
    : <div className={box}>{body}</div>;
}

/** Several figures side by side in one card: lighter than a row of Stat cards, for secondary totals. */
export function Figures({ items, className }: {
  items: { label: ReactNode; value: ReactNode; detail?: ReactNode; testId?: string }[]; className?: string;
}) {
  return (
    <dl className={cn("flex flex-wrap gap-px overflow-hidden rounded-xl border bg-border shadow-xs", className)}>
      {items.map((f, i) => (
        <div key={i} className="flex min-w-32 flex-1 basis-32 flex-col gap-0.5 bg-card px-4 py-3">
          <dt className="text-xs font-medium text-muted-foreground">{f.label}</dt>
          <dd className="text-xl font-semibold tabular-nums tracking-tight" data-testid={f.testId}>{f.value}</dd>
          {f.detail ? <dd className="text-xs text-muted-foreground">{f.detail}</dd> : null}
        </div>
      ))}
    </dl>
  );
}

export function Stats({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4", className)} {...props} />;
}
