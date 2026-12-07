import { SettingsForm, type SettingsField } from "@/components/settings-form";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, Section } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import type { PriceRow, ProviderConfigRow, QuotaRow } from "@/server/queries/settings";

// The Providers, Prices and Quotas tabs of the settings page (FR-1405, FR-1406). Saving goes through
// POST /api/settings to n8n ui-settings like every other setting; no field accepts an API key (FR-1707).

const CAPABILITIES = ["llm", "web_research", "image", "video_clip", "tts", "embedding"];
const UNITS = ["input_mtok", "output_mtok", "cache_read_mtok", "cache_write_mtok", "web_search_1k", "image",
  "video_second", "tts_1k_chars", "embed_mtok"];

const CONFIG_FIELDS: SettingsField[] = [
  { name: "provider", label: "Provider", type: "text" },
  { name: "model", label: "Model", type: "text" },
  { name: "params", label: "Params (JSON)", type: "json" },
  { name: "is_active", label: "Active", type: "bool" },
  { name: "fallback_for", label: "Fallback for #", type: "number", optional: true },
];
const NEW_CONFIG_FIELDS: SettingsField[] = [
  { name: "capability", label: "Capability", type: "select", options: CAPABILITIES },
  { name: "route", label: "Route", type: "text" },
  { name: "channel_id", label: "Channel # (empty: all)", type: "number", optional: true },
  ...CONFIG_FIELDS,
];
const PRICE_FIELDS: SettingsField[] = [
  { name: "provider", label: "Provider", type: "text" },
  { name: "model", label: "Model", type: "text" },
  { name: "unit", label: "Unit", type: "select", options: UNITS },
  { name: "usd_per_unit", label: "USD per unit", type: "number" },
  { name: "effective_from", label: "From (YYYY-MM-DD)", type: "text" },
];
const QUOTA_FIELDS: SettingsField[] = [
  { name: "unit_cost", label: "Cost", type: "number" },
  { name: "daily_limit", label: "Daily limit", type: "number" },
  { name: "confirmed", label: "Confirmed", type: "bool" },
];

export function ProviderConfigs({ configs }: { configs: ProviderConfigRow[] }) {
  return (
    <Section title="Providers"
      description={<>Which provider and model each capability uses. API keys are entered only in the n8n credentials; no field
        here accepts one. A fallback is a configuration saved with &quot;active&quot; false and &quot;fallback for&quot; set to
        the configuration it replaces when a video does not fit its budget.</>}>
      {configs.length === 0 ? <Empty>No provider configuration yet.</Empty> : (
        <Card className="gap-0 divide-y py-0" data-testid="provider-configs">
          {configs.map((c) => (
            <div key={c.id} data-config-id={c.id} className="flex flex-col gap-3 px-5 py-4">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <span className="text-muted-foreground tabular-nums">#{c.id}</span>
                <code>{c.capability}</code>
                <span>route <span className="font-medium">{c.route}</span></span>
                <span className="text-muted-foreground">channel {c.channel_slug ?? "all"}</span>
                {c.is_active ? <Badge tone="ok">active</Badge> : null}
              </div>
              <SettingsForm kind="provider_config" testId={`config-${c.id}`} fields={CONFIG_FIELDS}
                fixed={{ id: c.id, capability: c.capability, route: c.route, channel_id: c.channel_id }}
                initial={{ provider: c.provider, model: c.model, params: c.params, is_active: c.is_active, fallback_for: c.fallback_for }} />
            </div>
          ))}
        </Card>
      )}
      <Card>
        <CardHeader><CardTitle>Add a configuration</CardTitle></CardHeader>
        <CardContent>
          <SettingsForm kind="provider_config" testId="config-new" fields={NEW_CONFIG_FIELDS} submitLabel="Add"
            initial={{ route: "default", params: {}, is_active: false }} />
        </CardContent>
      </Card>
    </Section>
  );
}

export function ProviderPrices({ prices }: { prices: PriceRow[] }) {
  return (
    <Section title="Prices" description="Prices are added with a start date and never edited, so earlier costs keep their price. A paid call without a price is refused.">
      <Card>
        <CardHeader><CardTitle>Add a price</CardTitle><CardDescription>It applies from its start date on.</CardDescription></CardHeader>
        <CardContent>
          <SettingsForm kind="provider_pricing" testId="price-new" fields={PRICE_FIELDS} submitLabel="Add price" />
        </CardContent>
      </Card>
      {prices.length === 0 ? <Empty>No prices yet.</Empty> : (
        <Table data-testid="prices">
          <thead><tr><th>Provider</th><th>Model</th><th>Unit</th><th className="num">USD</th><th>From</th></tr></thead>
          <tbody>
            {prices.map((p) => (
              <tr key={p.id}><td>{p.provider}</td><td>{p.model}</td><td><code>{p.unit}</code></td><td className="num">{p.usd_per_unit}</td><td className="whitespace-nowrap">{p.effective_from}</td></tr>
            ))}
          </tbody>
        </Table>
      )}
    </Section>
  );
}

export function ProviderQuotas({ quotas }: { quotas: QuotaRow[] }) {
  return (
    <Section title="Quotas" description="YouTube quota units per method and bucket. Mark a row confirmed once the numbers match the Google Cloud Console.">
      {quotas.length === 0 ? <Empty>No quotas yet.</Empty> : (
        <Card className="gap-0 divide-y py-0" data-testid="quotas">
          {quotas.map((q) => (
            <div key={q.id} data-method={q.method} className="flex flex-col gap-3 px-5 py-4">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <code>{q.method}</code>
                <span className="text-muted-foreground">{q.provider} · {q.bucket}</span>
                <Badge tone={q.confirmed ? "ok" : "warn"}>{q.confirmed ? "confirmed" : "not confirmed"}</Badge>
              </div>
              <SettingsForm kind="provider_quota" testId={`quota-${q.id}`} fields={QUOTA_FIELDS}
                fixed={{ provider: q.provider, bucket: q.bucket, method: q.method }}
                initial={{ unit_cost: q.unit_cost, daily_limit: q.daily_limit, confirmed: q.confirmed }} />
            </div>
          ))}
        </Card>
      )}
    </Section>
  );
}
