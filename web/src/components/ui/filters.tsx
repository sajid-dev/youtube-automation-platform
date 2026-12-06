import Link from "next/link";
import type { ReactNode } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// A GET filter form: fields in one row of equal height, then Filter and Clear.
export function FilterBar({ label, clearHref, children }: { label: string; clearHref: string; children: ReactNode }) {
  return (
    <form className="flex flex-wrap items-end gap-3 rounded-xl border bg-card p-4 shadow-xs" method="get" role="search" aria-label={label}>
      {children}
      <div className="flex items-center gap-2">
        <Button type="submit">Filter</Button>
        <Link className={buttonVariants({ variant: "ghost" })} href={clearHref}>Clear</Link>
      </div>
    </form>
  );
}

export function FilterField({ label, className, children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <label className={cn("flex min-w-32 max-w-56 flex-1 flex-col gap-1.5 text-xs font-medium text-muted-foreground", className)}>
      {label}
      {children}
    </label>
  );
}
