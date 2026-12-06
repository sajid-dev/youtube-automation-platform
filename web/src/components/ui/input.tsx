import type { ComponentProps } from "react";

import { Icon } from "@/components/icons";
import { cn } from "@/lib/utils";

// shadcn/ui input and a native select drawn the same way (no Radix: the CSP drops inline styles).
// 16px text on small screens so phones do not zoom into a focused field.
const field =
  "h-9 min-w-0 rounded-md border border-input bg-card px-3 text-base text-foreground shadow-xs transition-colors " +
  "placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive md:text-sm";

export function Input({ className, type = "text", ...props }: ComponentProps<"input">) {
  return <input type={type} className={cn(field, "w-full", className)} {...props} />;
}

export function NativeSelect({ className, ...props }: ComponentProps<"select">) {
  return (
    <span className={cn("relative inline-flex w-full", className)}>
      <select className={cn(field, "w-full cursor-pointer appearance-none pr-8")} {...props} />
      <span className="pointer-events-none absolute inset-y-0 right-2.5 flex items-center text-muted-foreground">
        <Icon name="chevron" size={14} />
      </span>
    </span>
  );
}

/** Native checkbox or radio in the theme colour. */
export function Check({ className, type = "checkbox", ...props }: ComponentProps<"input">) {
  return <input type={type} className={cn("size-4 shrink-0 cursor-pointer accent-primary disabled:cursor-not-allowed", className)} {...props} />;
}

export function Label({ className, ...props }: ComponentProps<"label">) {
  return <label className={cn("flex flex-col gap-1.5 text-sm font-medium", className)} {...props} />;
}
