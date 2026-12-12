import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

// shadcn/ui table in a bordered card. The header and body cells are styled by `.data-table` in
// globals.css, so plain <tr>/<th>/<td> markup inside it needs no classes of its own.
export function Table({ className, ...props }: ComponentProps<"table">) {
  return (
    <div className="relative w-full overflow-x-auto rounded-xl border bg-card shadow-xs">
      <table className={cn("data-table", className)} {...props} />
    </div>
  );
}
