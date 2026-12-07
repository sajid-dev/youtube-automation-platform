import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { SettingsForm, type SettingsField } from "@/components/settings-form";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Empty, Page, PageHeader, Section } from "@/components/ui/page";
import { EDITABLE_SETTINGS, SETTING_GROUPS, settingsPage } from "@/server/queries/settings";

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

const sectionLink =
  "block rounded-md px-3 py-1.5 text-sm text-muted-foreground no-underline transition-colors hover:bg-accent hover:text-foreground hover:no-underline";

// One row of a settings card: name and hint on the left, the control on the right.
function Row({ title, keyName, hint, children, ...props }: { title: string; keyName?: string; hint?: string; children: ReactNode } & Record<`data-${string}`, string>) {
  return (
    <div className="grid grid-cols-1 gap-3 px-5 py-4 md:grid-cols-[minmax(0,18rem)_minmax(0,1fr)] md:items-center md:gap-8" {...props}>
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="font-medium">{title}</span>
        {hint ? <span className="text-muted-foreground">{hint}</span> : null}
        {keyName ? <span className="font-mono text-xs text-muted-foreground">{keyName}</span> : null}
      </div>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export default async function SettingsPage() {
  const { values, channels } = await settingsPage();
  const sections = [...SETTING_GROUPS.map((g) => ({ id: g.id, title: g.title })), { id: "channel-budgets", title: "Channel budgets" },
    { id: "providers", title: "Providers" }];
  return (
    <Page>
      <PageHeader title="Settings"
        description="Changes apply to steps that have not started yet. API keys and sign-ins are entered only in the n8n credentials, never here." />
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[11rem_minmax(0,1fr)]">
        <nav aria-label="Settings sections" className="lg:sticky lg:top-20 lg:self-start">
          <ul className="scroll-row -mx-1 flex gap-1 overflow-x-auto px-1 lg:mx-0 lg:flex-col lg:overflow-visible lg:px-0">
            {sections.map((s) => <li key={s.id} className="shrink-0"><a className={sectionLink} href={`#${s.id}`}>{s.title}</a></li>)}
          </ul>
        </nav>

        <div className="flex min-w-0 flex-col gap-10" data-testid="settings">
          {SETTING_GROUPS.map((g) => (
            <Section key={g.id} id={g.id} title={g.title} description={g.description} className="scroll-mt-20">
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
          ))}

          <Section id="channel-budgets" title="Channel budgets" className="scroll-mt-20"
            description="A daily budget per channel. Empty means no allocation of its own. Together they cannot exceed the daily cap.">
            {channels.length === 0 ? <Empty>No channels yet.</Empty> : (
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

          <Section id="providers" title="Providers" className="scroll-mt-20"
            description="Which provider and model each capability uses, their prices and the YouTube quotas."
            actions={<Link className={buttonVariants({ variant: "outline" })} href="/settings/providers">Providers, prices and quotas</Link>} />
        </div>
      </div>
    </Page>
  );
}
