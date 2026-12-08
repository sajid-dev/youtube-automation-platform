"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/input";
import { useCan } from "@/components/viewer";
import { type ChoiceRow, choiceChange, choiceLabel } from "@/lib/provider-choice";
import { cn } from "@/lib/utils";

// "Provider in use" for one capability: a list of the configured providers and models, and Use. Saving goes
// through POST /api/settings (n8n ui-settings) like every other change; the database turns the previous one off.
export function ProviderChoice({ capability, title, options }: { capability: string; title: string; options: ChoiceRow[] }) {
  const router = useRouter();
  const allowed = useCan("edit_settings");
  const active = options.find((o) => o.is_active);
  const [chosen, setChosen] = useState<string>(String(active?.id ?? options[0]?.id ?? ""));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function use() {
    const row = options.find((o) => String(o.id) === chosen);
    if (!row) return;
    const change = choiceChange(row);
    if ("refuse" in change) {
      setMessage({ ok: false, text: change.refuse });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/settings", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: "provider_config", changes: change.changes }),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: ok ? `${choiceLabel(row)} is now in use.` : data.message ?? `Failed (${res.status}).` });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  return (
    <div className="flex flex-col gap-2 rounded-xl border bg-card px-5 py-4 shadow-xs" data-testid={`provider-choice-${capability}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="text-sm font-medium">{title}: provider in use</span>
        <span className="text-xs text-muted-foreground">{active ? choiceLabel(active) : "none"} · all channels</span>
      </div>
      {options.length === 0 ? <p className="text-sm text-muted-foreground">No provider configured.</p> : (
        <div className="flex flex-wrap items-center gap-2">
          <NativeSelect className="sm:max-w-md" aria-label={`${title} provider`} disabled={!allowed || busy} value={chosen}
            onChange={(e) => { setChosen(e.target.value); setMessage(null); }}>
            {options.map((o) => <option key={o.id} value={String(o.id)}>{choiceLabel(o)}{o.is_active ? " (in use)" : ""}</option>)}
          </NativeSelect>
          {allowed ? <Button size="sm" onClick={use} disabled={busy || chosen === String(active?.id ?? "")}>{busy ? "Saving…" : "Use"}</Button> : null}
        </div>
      )}
      {message ? <span role="status" className={cn("text-sm", message.ok ? "text-success" : "text-destructive")}>{message.text}</span> : null}
      <p className="text-xs text-muted-foreground">
        One channel can use another provider: add a configuration with its channel number below. The model of a configuration,
        and its price (Prices tab), are set before it can be used.
      </p>
    </div>
  );
}
