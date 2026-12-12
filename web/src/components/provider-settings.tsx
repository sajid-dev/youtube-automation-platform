import { Icon } from "@/components/icons";
import { ProviderChoice } from "@/components/provider-choice";
import { SettingsForm, type SettingsField } from "@/components/settings-form";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, Section } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import type { SettingsTab } from "@/components/settings-tabs";
import { choiceOptions, isChoice } from "@/lib/provider-choice";
import type { PriceRow, ProviderConfigRow, QuotaRow, VoiceRow } from "@/server/queries/settings";

// The provider tabs (one per capability), Prices and Quotas of the settings page (FR-1405, FR-1406). Saving goes through
// POST /api/settings to n8n ui-settings like every other setting; no field accepts an API key (FR-1707).

const UNITS = ["input_mtok", "output_mtok", "cache_read_mtok", "cache_write_mtok", "web_search_1k", "image",
  "video_second", "tts_1k_chars", "embed_mtok"];

const CONFIG_FIELDS: SettingsField[] = [
  { name: "provider", label: "Provider", type: "text" },
  { name: "model", label: "Model", type: "text" },
  { name: "is_active", label: "Active", type: "bool" },
  { name: "fallback_for", label: "Fallback for #", type: "number", optional: true },
  { name: "params", label: "Params (JSON)", type: "json" },
];
const NEW_CONFIG_FIELDS: SettingsField[] = [
  { name: "capability", label: "Capability", type: "select", options: [] },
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

// What each capability does, in the order the tabs show them: pictures, video and audio each have their own tab.
const CAPABILITY_TABS: { id: string; title: string; capabilities: string[]; description: string }[] = [
  { id: "providers", title: "Language models", capabilities: ["llm"],
    description: "Writes and checks scripts, plans storyboards, writes titles and thumbnail text, evaluates niches and pulls facts out of research notes. Each step uses its own route; a step whose route has no configuration uses the default route." },
  { id: "providers-web-research", title: "Web research", capabilities: ["web_research"],
    description: "Searches the web for niche discovery and for each video's research. Search results are read by the model as input, the largest part of the AI cost." },
  { id: "providers-embedding", title: "Embeddings", capabilities: ["embedding"],
    description: "Turns topic and niche names into vectors so the vector database can recognise the same meaning: duplicate topics and niches, and earlier research a video can reuse. Without an active provider these checks are skipped." },
  { id: "providers-images", title: "Images", capabilities: ["image"],
    description: "Scene pictures and thumbnail backgrounds: fal.ai or ElevenLabs, each with its own models (Nano Banana Pro on either). A channel can have its own." },
  { id: "providers-video", title: "Video", capabilities: ["video_clip"],
    description: "The short AI clips used for motion scenes: fal.ai or ElevenLabs. A channel can have its own." },
  { id: "providers-audio", title: "Audio", capabilities: ["tts"],
    description: "The voiceover of every video: the provider and model in use, and the voice of each channel." },
];
const CAPABILITY_NAMES: Record<string, string> = { llm: "Language model", web_research: "Web research", embedding: "Embeddings",
  image: "Images", video_clip: "Video clips", tts: "Voice" };
const isMock = (c: ProviderConfigRow) => c.provider.startsWith("mock");
// Capabilities with a "Provider in use" choice (images, clips, voice): one save switches every channel's default.
const CHOICE_CAPABILITIES = new Set(["image", "video_clip", "tts"]);

function ConfigRow({ c }: { c: ProviderConfigRow }) {
  return (
    <div data-config-id={c.id} className="flex flex-col gap-4 px-5 py-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-medium">{c.route === "default" ? "Default route" : <>Route <code>{c.route}</code></>}</span>
        {c.is_active ? <Badge tone="ok">active</Badge> : <Badge>off</Badge>}
        {c.fallback_for ? <Badge tone="busy">fallback for #{c.fallback_for}</Badge> : null}
        <span className="text-sm text-muted-foreground">{c.channel_slug ? <>channel {c.channel_slug}</> : "all channels"}</span>
        <span className="ml-auto text-xs text-muted-foreground tabular-nums">#{c.id}</span>
      </div>
      {/* Remounted when the row is switched on or off, so a later Save does not send the old "active". */}
      <SettingsForm key={String(c.is_active)} kind="provider_config" testId={`config-${c.id}`} fields={CONFIG_FIELDS} layout="grid"
        fixed={{ id: c.id, capability: c.capability, route: c.route, channel_id: c.channel_id }}
        initial={{ provider: c.provider, model: c.model, params: c.params, is_active: c.is_active, fallback_for: c.fallback_for }} />
    </div>
  );
}

function CapabilityGroup({ capability, configs, showTitle }: { capability: string; configs: ProviderConfigRow[]; showTitle: boolean }) {
  const real = configs.filter((c) => !isMock(c))
    .sort((a, b) => Number(b.is_active) - Number(a.is_active) || Number(a.route !== "default") - Number(b.route !== "default") || a.route.localeCompare(b.route) || a.id - b.id);
  const mocks = configs.filter(isMock);
  const title = CAPABILITY_NAMES[capability] ?? capability;
  // With a provider choice, the default configurations are shown one at a time under it; only the others are listed.
  const choice = CHOICE_CAPABILITIES.has(capability);
  const options = choice ? choiceOptions(configs, capability) : [];
  const listed = choice ? real.filter((c) => !isChoice(c, capability)) : real;
  const warning = real.some((c) => c.is_active) ? null : (
    <p className="text-sm text-warning">No active provider: steps that need {title.toLowerCase()} fail or are skipped until one is active.</p>
  );
  return (
    <div className="flex flex-col gap-3" data-capability={capability}>
      {showTitle ? <h3 className="text-sm font-semibold">{title}</h3> : null}
      {choice ? (
        <>
          {warning}
          <ProviderChoice capability={capability} title={title} options={options}
            inUse={configs.find((c) => c.is_active && isChoice(c, capability))}
            panels={Object.fromEntries(options.map((o) => [o.id, <ConfigRow key={o.id} c={configs.find((c) => c.id === o.id)!} />]))} />
          {listed.length ? <h3 className="text-sm font-semibold">Channel overrides, other routes and fallbacks</h3> : null}
        </>
      ) : null}
      {!choice && real.length === 0 ? <Empty>No provider configured.</Empty> : null}
      {listed.length ? (
        <Card className="gap-0 divide-y py-0">
          {!choice && warning ? <div className="px-5 py-3">{warning}</div> : null}
          {listed.map((c) => <ConfigRow key={c.id} c={c} />)}
        </Card>
      ) : null}
      {mocks.length ? (
        <details className="group rounded-xl border bg-card shadow-xs">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-3 text-sm text-muted-foreground hover:text-foreground">
            Mock provider: zero-cost stand-in for the test stack and dry runs ({mocks.length})
            <span className="transition-transform group-open:rotate-180"><Icon name="chevron" size={14} /></span>
          </summary>
          <div className="divide-y border-t">{mocks.map((c) => <ConfigRow key={c.id} c={c} />)}</div>
        </details>
      ) : null}
    </div>
  );
}

/** The ElevenLabs voice of each channel; the voiceover stage is refused for a channel without one. */
function ChannelVoices({ voices }: { voices: VoiceRow[] }) {
  return (
    <div className="flex flex-col gap-3">
      <h3 className="text-sm font-semibold">Voice per channel</h3>
      {voices.length === 0 ? <Empty>No channel is registered yet.</Empty> : (
        <Card className="gap-0 divide-y py-0" data-testid="channel-voices">
          {voices.map((v) => (
            <div key={v.id} data-channel={v.slug} className="flex flex-col gap-3 px-5 py-4">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="font-medium">{v.display_name}</span>
                {v.voice_id ? <Badge tone="ok">voice set</Badge> : <Badge tone="warn">no voice</Badge>}
              </div>
              <SettingsForm kind="channel_voice" testId={`voice-${v.id}`} fixed={{ channel_id: v.id }}
                fields={[{ name: "voice_id", label: `ElevenLabs voice ID of ${v.display_name}`, type: "text", optional: true }]}
                initial={{ voice_id: v.voice_id }} />
            </div>
          ))}
        </Card>
      )}
      <p className="text-xs text-muted-foreground">Copy the ID from the voice library in ElevenLabs. It is not an API key.</p>
    </div>
  );
}

/** The provider tabs of the settings page, one per capability group (FR-1405): configurations, then a form to add one. */
export function providerTabs(configs: ProviderConfigRow[], voices: VoiceRow[]): SettingsTab[] {
  return CAPABILITY_TABS.map((t) => ({
    id: t.id, title: t.title, group: "Providers",
    content: (
      <Section title={t.title} data-testid={t.id === "providers" ? "provider-configs" : undefined}
        description={<>{t.description} API keys are entered only in the n8n credentials; no field here accepts one.</>}>
        {t.capabilities.map((cap) => (
          <CapabilityGroup key={cap} capability={cap} configs={configs.filter((c) => c.capability === cap)} showTitle={t.capabilities.length > 1} />
        ))}
        {t.capabilities.includes("tts") ? <ChannelVoices voices={voices} /> : null}
        <Card>
          <CardHeader>
            <CardTitle>Add a configuration</CardTitle>
            <CardDescription>A new route, a per-channel override, or a fallback: saved with &quot;active&quot; false and
              &quot;fallback for&quot; set to the configuration it replaces when a video does not fit its budget.</CardDescription>
          </CardHeader>
          <CardContent>
            <SettingsForm kind="provider_config" testId={`config-new-${t.id}`} layout="grid" submitLabel="Add"
              fields={t.capabilities.length > 1 ? NEW_CONFIG_FIELDS.map((f) => f.name === "capability" ? { ...f, options: t.capabilities } : f)
                : NEW_CONFIG_FIELDS.filter((f) => f.name !== "capability")}
              fixed={t.capabilities.length > 1 ? {} : { capability: t.capabilities[0] }}
              initial={{ capability: t.capabilities[0], route: "default", params: {}, is_active: false }} />
          </CardContent>
        </Card>
      </Section>
    ),
  }));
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
