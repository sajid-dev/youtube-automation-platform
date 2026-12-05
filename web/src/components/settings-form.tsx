"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

export type SettingsField = {
  name: string; label: string; type: "text" | "number" | "json" | "bool" | "select"; options?: string[];
  optional?: boolean;
};

// One change through POST /api/settings (forwarded to n8n ui-settings). n8n validates against the
// database and answers with the refusal or warnings, shown as they come. No field takes a key or token.
export function SettingsForm({ kind, fields, initial = {}, fixed = {}, submitLabel = "Save", testId }: {
  kind: "settings" | "channel_allocation" | "provider_config" | "provider_pricing" | "provider_quota";
  fields: SettingsField[]; initial?: Record<string, unknown>; fixed?: Record<string, unknown>; submitLabel?: string;
  testId: string;
}) {
  const router = useRouter();
  const asText = (f: SettingsField) => {
    const v = initial[f.name];
    if (v === undefined || v === null) return f.type === "bool" ? "false" : f.type === "select" ? f.options?.[0] ?? "" : "";
    return f.type === "json" ? JSON.stringify(v) : String(v);
  };
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.name, asText(f)])));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  function changes(): Record<string, unknown> | string {
    const out: Record<string, unknown> = { ...fixed };
    for (const f of fields) {
      const raw = (values[f.name] ?? "").trim();
      if (raw === "") {
        if (!f.optional) return `${f.label} is empty.`;
        out[f.name] = null;
      } else if (f.type === "number") {
        if (!Number.isFinite(Number(raw))) return `${f.label} must be a number.`;
        out[f.name] = Number(raw);
      } else if (f.type === "bool") {
        out[f.name] = raw === "true";
      } else if (f.type === "json") {
        try {
          out[f.name] = JSON.parse(raw);
        } catch {
          return `${f.label} is not valid JSON.`;
        }
      } else {
        out[f.name] = raw;
      }
    }
    return out;
  }

  async function save() {
    const body = changes();
    if (typeof body === "string") {
      setMessage({ ok: false, text: body });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind, changes: body }),
      });
      const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string; warnings?: string[] };
      const ok = res.ok && data.ok !== false;
      setMessage({ ok, text: ok ? ["Saved.", ...(data.warnings ?? [])].join(" ") : data.message ?? `Failed (${res.status}).` });
      if (ok) router.refresh();
    } catch {
      setMessage({ ok: false, text: "The web application did not answer." });
    }
    setBusy(false);
  }

  const set = (name: string, value: string) => setValues((v) => ({ ...v, [name]: value }));
  return (
    <span className="action" data-testid={testId}>
      {fields.map((f) => (
        <label key={f.name}>
          <span className={fields.length === 1 ? "visually-hidden" : "muted"}>{f.label} </span>
          {f.type === "bool" || f.type === "select" ? (
            <select value={values[f.name]} onChange={(e) => set(f.name, e.target.value)}>
              {(f.type === "bool" ? ["true", "false"] : f.options ?? []).map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
          ) : (
            <input type="text" inputMode={f.type === "number" ? "decimal" : undefined} value={values[f.name]}
              autoComplete="off" onChange={(e) => set(f.name, e.target.value)} />
          )}
        </label>
      ))}
      <button type="button" onClick={save} disabled={busy}>{busy ? "Saving…" : submitLabel}</button>
      {message ? <span role="status" className={message.ok ? "ok-text" : "error-text"}>{message.text}</span> : null}
    </span>
  );
}
