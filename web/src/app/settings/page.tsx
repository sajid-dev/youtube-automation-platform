import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { ProviderPrices, ProviderQuotas, providerTabs } from "@/components/provider-settings";
import { SettingsForm, type SettingsField } from "@/components/settings-form";
import { SettingsTabs, type SettingsTab } from "@/components/settings-tabs";
import { Card } from "@/components/ui/card";
import { Empty, Page, PageHeader, Section } from "@/components/ui/page";
import { EDITABLE_SETTINGS, providersPage, SETTING_GROUPS, settingsPage } from "@/server/queries/settings";

export const metadata: Metadata = { title: "Settings" };
export const dynamic = "force-dynamic";

function fieldFor(key: string, value: unknown, text: boolean | undefined): SettingsField {
  if (text || typeof value === "string") return { name: key, label: key, type: "text" };
  if (typeof value === "boolean") return { name: key, label: key, type: "bool" };
  if (typeof value === "number") return { name: key, label: key, type: "number" };
  return { name: key, label: key, type: "json" };
}

const UNITS: Record<string, string> = { usd: "USD", s: "seconds", ms: "ms", gb: "GB" };

/** "daily_cap_usd" → "Daily cap (USD)". */
function settingTitle(key: string): string {
  const words = key.split("_");
  const unit = UNITS[words.at(-1) ?? ""];
  const text = (unit ? words.slice(0, -1) : words).join(" ");
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}${unit ? ` (${unit})` : ""}`;
}

// One row of a settings card: name and hint on the left, the control on the right. The two columns
// depend on the card's own width (a container query), not the window's: beside the app sidebar and the
// settings tabs a wide window can still leave a narrow card.
function Row({ title, keyName, hint, children, ...props }: { title: string; keyName?: string; hint?: string; children: ReactNode } & Record<`data-${string}`, string>) {
  return (
    <div className="@container" {...props}>
      <div className="grid grid-cols-1 gap-3 px-5 py-4 @2xl:grid-cols-[minmax(0,16rem)_minmax(0,1fr)] @2xl:items-center @2xl:gap-8">
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="font-medium">{title}</span>
          {hint ? <span className="text-muted-foreground">{hint}</span> : null}
          {keyName ? <span className="font-mono text-xs text-muted-foreground">{keyName}</span> : null}
        </div>
        <div className="min-w-0">{children}</div>
      </div>
    </div>
  );
}

type Search = Promise<Record<string, string | string[] | undefined>>;

export default async function SettingsPage({ searchParams }: { searchParams: Search }) {
  const [{ values, channels }, { configs, prices, quotas }, sp] = await Promise.all([settingsPage(), providersPage(), searchParams]);
  const cap = values.get("daily_cap_usd");
  const allocated = channels.reduce((sum, c) => sum + Number(c.daily_budget_usd ?? 0), 0);
  const tabs: SettingsTab[] = [
    ...SETTING_GROUPS.map((g) => ({
      id: g.id, title: g.title, group: "Operation",
      content: (
        <Section title={g.title} description={g.description}>
          <Card className="gap-0 divide-y py-0">
            {EDITABLE_SETTINGS.filter((s) => s.group === g.id).map((s) => {
              const value = values.get(s.key);
              return (
                <Row key={s.key} title={settingTitle(s.key)} keyName={s.key} hint={s.hint} data-setting={s.key}>
                  <SettingsForm kind="settings" testId={`setting-${s.key}`} fields={[fieldFor(s.key, value, s.text)]}
                    initial={{ [s.key]: value }} />
                </Row>
              );
            })}
          </Card>
        </Section>
      ),
    })),
    {
      id: "channel-budgets", title: "Channel budgets", group: "Operation",
      content: (
        <Section title="Channel budgets"
          description={<>A daily budget per channel. Empty means no allocation of its own. Together they cannot exceed the
            daily cap{typeof cap === "number" ? <> ({cap} USD; {allocated} USD allocated)</> : null}.</>}>
          {channels.length === 0 ? (
            <Empty data-testid="allocations-empty">
              No channel is registered yet. A channel appears here once it is registered for an approved niche
              (<Link href="/setup?doc=channel-onboarding">Setup → Google &amp; channels</Link>, then <Link href="/channels">Channels</Link>).
            </Empty>
          ) : (
            <Card className="gap-0 divide-y py-0" data-testid="allocations">
              {channels.map((c) => (
                <Row key={c.id} title={c.display_name} keyName={c.slug} data-channel={c.slug}>
                  <SettingsForm kind="channel_allocation" testId={`allocation-${c.id}`} fixed={{ channel_id: c.id }}
                    fields={[{ name: "daily_budget_usd", label: `Daily budget of ${c.display_name}`, type: "number", optional: true }]}
                    initial={{ daily_budget_usd: c.daily_budget_usd }} />
                </Row>
              ))}
            </Card>
          )}
        </Section>
      ),
    },
    ...providerTabs(configs),
    { id: "prices", title: "Prices", group: "Providers", content: <ProviderPrices prices={prices} /> },
    { id: "quotas", title: "Quotas", group: "Providers", content: <ProviderQuotas quotas={quotas} /> },
  ];
  return (
    <Page>
      <PageHeader title="Settings"
        description="Changes apply to steps that have not started yet. API keys and sign-ins are entered only in the n8n credentials, never here." />
      <SettingsTabs tabs={tabs} initial={typeof sp.section === "string" ? sp.section : "general"} />
    </Page>
  );
}
