import type { ComponentProps } from "react";

import { Icon } from "@/components/icons";
import { cn } from "@/lib/utils";

// Input and native select drawn the same way (no Radix: the CSP drops inline styles), in the shadcn admin
// style: a transparent field with a thin input-coloured border and a faint shadow; focus turns the border
// and a 1px ring to the theme colour. 16px text on small screens so phones do not zoom into a focused field.
const field =
  "h-9 min-w-0 rounded-md border border-input bg-transparent px-3 py-1 text-base text-foreground shadow-xs " +
  "transition-[color,border-color,box-shadow] placeholder:text-muted-foreground " +
  "focus-visible:border-ring focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring " +
  "disabled:cursor-not-allowed disabled:opacity-50 " +
  "aria-invalid:border-destructive aria-invalid:ring-destructive/40 md:text-sm";

export function Input({ className, type = "text", ...props }: ComponentProps<"input">) {
  return <input type={type} className={cn(field, "w-full", className)} {...props} />;
}

export function NativeSelect({ className, ...props }: ComponentProps<"select">) {
  return (
    <span className={cn("relative inline-flex w-full", className)}>
      {/* the open list is drawn by the browser: its options get the card colours so dark themes stay readable */}
      <select className={cn(field, "w-full cursor-pointer appearance-none pr-8 [&_option]:bg-card [&_option]:text-foreground")} {...props} />
      <span className="pointer-events-none absolute inset-y-0 right-2.5 flex items-center text-muted-foreground">
        <Icon name="chevron" size={14} />
      </span>
    </span>
  );
}

/** Checkbox or radio drawn like the admin kit: a bordered box (circle for a radio) that fills with the theme
 * colour and shows a check mark (a dot for a radio) when checked. The native input stays the control. */
export function Check({ className, type = "checkbox", ...props }: ComponentProps<"input">) {
  const radio = type === "radio";
  return (
    <span className={cn("relative inline-flex size-4 shrink-0", className)}>
      <input type={type} className={cn(
        "peer size-4 shrink-0 cursor-pointer appearance-none border border-primary bg-transparent shadow-xs transition-[background-color,box-shadow]",
        "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background",
        "disabled:cursor-not-allowed disabled:opacity-50",
        radio ? "rounded-full" : "rounded-[4px] checked:bg-primary")} {...props} />
      {radio ? (
        <span aria-hidden className="pointer-events-none absolute inset-0 m-auto hidden size-2 rounded-full bg-primary peer-checked:block" />
      ) : (
        <svg aria-hidden viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"
          className="pointer-events-none absolute inset-0 m-auto hidden size-3 text-primary-foreground peer-checked:block">
          <path d="M3.5 8.5l3 3 6-7" />
        </svg>
      )}
    </span>
  );
}

export function Label({ className, ...props }: ComponentProps<"label">) {
  return <label className={cn("flex flex-col gap-1.5 text-sm font-medium", className)} {...props} />;
}
