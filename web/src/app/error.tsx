"use client";

// Shown for any error thrown while rendering a page. It never shows the error message, stack, or
// SQL: Next.js passes only a digest to the browser in production, and this page does not print the
// message even in development.
export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <section aria-labelledby="error-title" className="notice notice-error">
      <h1 id="error-title">Something went wrong</h1>
      <p>The page could not be shown. Try again; if it keeps failing, check the `web` service logs.</p>
      {error.digest ? <p className="muted">Reference: {error.digest}</p> : null}
      <button type="button" onClick={() => reset()}>
        Try again
      </button>
    </section>
  );
}
