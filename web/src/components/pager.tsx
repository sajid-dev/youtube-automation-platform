import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { pageWindow } from "@/lib/format";
import { withQuery } from "@/lib/period";

// Numbered pages that keep every other query parameter: first, previous, the pages around the current
// one, next and last, and which rows of how many are shown. Nothing when everything fits on one page.
export function Pager({ path, params, page, pageSize, total, noun = "rows" }: {
  path: string; params: Record<string, string | undefined>; page: number; pageSize: number; total: number; noun?: string;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (pages === 1 && page === 1) return null;
  const href = (p: number) => withQuery(path, { ...params, page: p > 1 ? String(p) : undefined });
  const button = buttonVariants({ variant: "outline", size: "sm" });
  const first = total === 0 ? 0 : Math.min(total, (page - 1) * pageSize + 1);
  const last = Math.min(total, page * pageSize);
  const step = (p: number, text: string, rel?: string) => (p >= 1 && p <= pages && p !== page
    ? <Link className={button} href={href(p)} rel={rel}>{text}</Link>
    : <span className={button} aria-disabled="true">{text}</span>);
  return (
    <nav className="flex flex-wrap items-center justify-end gap-2" aria-label="Pages" data-testid="pager" data-page={page} data-pages={pages}>
      <span className="mr-auto text-sm text-muted-foreground tabular-nums">
        {first > last ? `Page ${page} of ${pages}` : `${first.toLocaleString("en-US")}–${last.toLocaleString("en-US")} of ${total.toLocaleString("en-US")} ${noun}`}
      </span>
      {step(1, "First")}
      {step(page - 1, "Previous", "prev")}
      {pageWindow(page, pages).map((p, i) => (p === null
        ? <span key={`gap-${i}`} className="px-1 text-muted-foreground" aria-hidden="true">…</span>
        : <Link key={p} href={href(p)} aria-current={p === page ? "page" : undefined}
            className={buttonVariants({ variant: p === page ? "default" : "ghost", size: "sm" })}>{p}</Link>))}
      {step(page + 1, "Next", "next")}
      {step(pages, "Last")}
    </nav>
  );
}
