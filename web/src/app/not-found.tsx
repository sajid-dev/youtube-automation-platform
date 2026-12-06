import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";

export default function NotFound() {
  return (
    <section aria-labelledby="nf-title" className="flex max-w-xl flex-col items-start gap-3 rounded-xl border bg-card p-6 shadow-xs">
      <h1 id="nf-title" className="text-xl font-semibold tracking-tight">Not found</h1>
      <p className="text-muted-foreground">There is nothing at this address.</p>
      <Link className={buttonVariants({ variant: "outline", className: "mt-1" })} href="/">Back to the overview</Link>
    </section>
  );
}
