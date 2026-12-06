import type { Metadata } from "next";
import Link from "next/link";

import { SettingsForm, type SettingsField } from "@/components/settings-form";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Page, PageHeader, Section } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { providersPage } from "@/server/queries/settings";

export const metadata: Metadata = { title: "Providers" };
export const dynamic = "force-dynamic";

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

export default async function ProvidersPage() {
  const { configs, prices, quotas } = await providersPage();
  return (
    <Page>
      <PageHeader title="Providers" description={<>
        <Link href="/settings">Back to settings</Link>. API keys are entered only in the n8n credentials; no field here
        accepts one. A fallback is a configuration saved with &quot;active&quot; false and &quot;fallback for&quot; set to the
        configuration it replaces when a video does not fit its budget.
      </>} />

      <Section title="Configurations">
        <Table data-testid="provider-configs">
          <thead><tr><th>#</th><th>Capability</th><th>Route</th><th>Channel</th><th>Configuration</th></tr></thead>
          <tbody>
            {configs.map((c) => (
              <tr key={c.id} data-config-id={c.id}>
                <td className="text-muted-foreground">{c.id}</td><td><code>{c.capability}</code></td><td>{c.route}</td><td>{c.channel_slug ?? "all"}</td>
                <td><SettingsForm kind="provider_config" testId={`config-${c.id}`} fields={CONFIG_FIELDS}
                  fixed={{ id: c.id, capability: c.capability, route: c.route, channel_id: c.channel_id }}
                  initial={{ provider: c.provider, model: c.model, params: c.params, is_active: c.is_active, fallback_for: c.fallback_for }} /></td>
              </tr>
            ))}
          </tbody>
        </Table>
        <Card>
          <CardHeader><CardTitle>Add a configuration</CardTitle></CardHeader>
          <CardContent>
            <SettingsForm kind="provider_config" testId="config-new" fields={NEW_CONFIG_FIELDS} submitLabel="Add"
              initial={{ route: "default", params: {}, is_active: false }} />
          </CardContent>
        </Card>
      </Section>

      <Section title="Prices" description="Prices are added with a start date and never edited, so earlier costs keep their price.">
        <Card>
          <CardHeader><CardTitle>Add a price</CardTitle><CardDescription>It applies from its start date on.</CardDescription></CardHeader>
          <CardContent>
            <SettingsForm kind="provider_pricing" testId="price-new" fields={PRICE_FIELDS} submitLabel="Add price" />
          </CardContent>
        </Card>
        <Table data-testid="prices">
          <thead><tr><th>Provider</th><th>Model</th><th>Unit</th><th className="num">USD</th><th>From</th></tr></thead>
          <tbody>
            {prices.map((p) => (
              <tr key={p.id}><td>{p.provider}</td><td>{p.model}</td><td><code>{p.unit}</code></td><td className="num">{p.usd_per_unit}</td><td className="whitespace-nowrap">{p.effective_from}</td></tr>
            ))}
          </tbody>
        </Table>
      </Section>

      <Section title="Quotas" description="Mark a row confirmed once the numbers match the Google Cloud Console.">
        <Table data-testid="quotas">
          <thead><tr><th>Provider</th><th>Bucket</th><th>Method</th><th>Values</th></tr></thead>
          <tbody>
            {quotas.map((q) => (
              <tr key={q.id} data-method={q.method}>
                <td>{q.provider}</td><td>{q.bucket}</td><td><code>{q.method}</code></td>
                <td><SettingsForm kind="provider_quota" testId={`quota-${q.id}`} fields={QUOTA_FIELDS}
                  fixed={{ provider: q.provider, bucket: q.bucket, method: q.method }}
                  initial={{ unit_cost: q.unit_cost, daily_limit: q.daily_limit, confirmed: q.confirmed }} /></td>
              </tr>
            ))}
          </tbody>
        </Table>
      </Section>
    </Page>
  );
}
