"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useCan } from "@/components/viewer";
import type { ResearchRequest } from "@/server/queries/niches";

// Re-reads the page every few seconds while n8n works in the background on a request.
export function RefreshWhile({ running }: { running: boolean }) {
  const router = useRouter();
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => router.refresh(), 3000);
    return () => window.clearInterval(id);
  }, [running, router]);
  return null;
}

// A niche the Operator types (spec 027, FR-2701): POST /api/actions research_niche; main-niche-discovery
// researches it and it appears in the list as recommended.
export function CustomNicheForm({ request }: { request: ResearchRequest | null }) {
  const router = useRouter();
  const allowed = useCan("discover_niches");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const running = request?.state === "running";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!window.confirm(`Research the niche "${name.trim()}"? It uses the niche discovery budget.`)) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/actions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "research_niche", niche_name: name.trim() }),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
      if (res.ok && data.ok !== false) setName("");
      else setError(data.message ?? `Failed (${res.status}).`);
      router.refresh();
    } catch {
      setError("The web application did not answer.");
    }
    setBusy(false);
  }

  return (
    <div className="flex flex-col gap-2" data-testid="custom-niche" data-state={request?.state ?? "none"}>
      <RefreshWhile running={running} />
      {allowed ? (
        <form onSubmit={submit} className="flex max-w-xl flex-wrap items-center gap-2">
          <Input className="w-auto flex-1" aria-label="Your own niche" placeholder="Your own niche, for example: Deep sea animals"
            value={name} onChange={(e) => setName(e.target.value)} required minLength={3} maxLength={100} />
          <Button type="submit" disabled={busy || running || name.trim().length < 3}>{busy ? "Starting…" : "Research niche"}</Button>
        </form>
      ) : null}
      {request ? (
        <p role="status" className={request.state === "running" || request.state === "done" ? "text-sm text-muted-foreground" : "text-sm text-destructive"}>
          {request.state === "running" ? <>Researching “{request.niche}”…</>
            : request.state === "done" ? <>Researched “{request.niche}”.{request.niche_id ? <> <Link href={`/niches/${request.niche_id}`}>Open it</Link>.</> : null}</>
            : <>“{request.niche}” {request.state === "rejected" ? "was not saved" : "could not be researched"}: {request.error ?? "unknown error"}.</>}
        </p>
      ) : null}
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
    </div>
  );
}
