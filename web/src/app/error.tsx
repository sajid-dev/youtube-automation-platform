"use client";

import { Button } from "@/components/ui/button";

// Shown for any error thrown while rendering a page. It never shows the error message, stack, or
// SQL: Next.js passes only a digest to the browser in production, and this page does not print the
// message even in development.
export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <section aria-labelledby="error-title" className="flex max-w-xl flex-col items-start gap-3 rounded-xl border border-destructive/30 bg-card p-6 shadow-xs">
      <h1 id="error-title" className="text-xl font-semibold tracking-tight">Something went wrong</h1>
      <p>The page could not be shown. Try again; if it keeps failing, check the `web` service logs.</p>
      {error.digest ? <p className="text-muted-foreground">Reference: {error.digest}</p> : null}
      <Button className="mt-1" onClick={() => reset()}>
        Try again
      </Button>
    </section>
  );
}
