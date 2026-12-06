import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";

// Previous / next links that keep every other query parameter.
export function Pager({ path, params, page, more }: { path: string; params: Record<string, string | undefined>; page: number; more: boolean }) {
  const href = (p: number) => {
    const q = new URLSearchParams(Object.entries({ ...params, page: p > 1 ? String(p) : undefined })
      .filter((e): e is [string, string] => typeof e[1] === "string" && e[1] !== ""));
    const s = q.toString();
    return s ? `${path}?${s}` : path;
  };
  if (page === 1 && !more) return null;
  const button = buttonVariants({ variant: "outline", size: "sm" });
  return (
    <nav className="flex items-center justify-end gap-3" aria-label="Pages">
      <span className="mr-auto text-sm text-muted-foreground">Page {page}</span>
      {page > 1 ? <Link className={button} href={href(page - 1)} rel="prev">Previous</Link> : <span className={button} aria-disabled="true">Previous</span>}
      {more ? <Link className={button} href={href(page + 1)} rel="next">Next</Link> : <span className={button} aria-disabled="true">Next</span>}
    </nav>
  );
}
