import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

export const badgeVariants = cva(
  "inline-flex w-fit shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium",
  {
    variants: {
      tone: {
        neutral: "border-border bg-secondary text-secondary-foreground",
        ok: "border-success/25 bg-success/10 text-success",
        warn: "border-warning/25 bg-warning/10 text-warning",
        bad: "border-destructive/25 bg-destructive/10 text-destructive",
        busy: "border-info/25 bg-info/10 text-info",
        attention: "border-attention/25 bg-attention/10 text-attention",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export function Badge({ className, tone, ...props }: ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
