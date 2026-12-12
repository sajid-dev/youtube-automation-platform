import type { Metadata } from "next";
import Link from "next/link";

import { Markdown } from "@/components/markdown";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Empty, Page, PageHeader, Section } from "@/components/ui/page";
import { overall, setupDoc, setupHref, SETUP_DOCS, type CheckState, type SetupCheck } from "@/lib/setup-docs";
import { cn } from "@/lib/utils";
import { readRunbook, setupChecks } from "@/server/queries/setup";

export const metadata: Metadata = { title: "Setup" };
export const dynamic = "force-dynamic";

const STATE: Record<CheckState, { tone: "ok" | "warn" | "neutral"; text: string; dot: string }> = {
  ok: { tone: "ok", text: "Done", dot: "bg-success" },
  warn: { tone: "warn", text: "Check", dot: "bg-warning" },
  todo: { tone: "neutral", text: "To do", dot: "border border-muted-foreground/60 bg-transparent" },
};

function CheckRow({ check }: { check: SetupCheck }) {
  const s = STATE[check.state];
  const external = check.href?.startsWith("http");
  return (
    <li data-check={check.id} data-state={check.state} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
      <Badge tone={s.tone} className="w-14 justify-center">{s.text}</Badge>
      <span className="font-medium">{check.label}</span>
      <span className="min-w-0 break-words text-muted-foreground">{check.detail}</span>
      {check.href ? (
        external
          ? <a className="ml-auto text-sm" href={check.href} target="_blank" rel="noreferrer noopener">Open ↗</a>
          : <Link className="ml-auto text-sm" href={check.href}>Open</Link>
      ) : null}
    </li>
  );
}

type Search = Promise<Record<string, string | string[] | undefined>>;

export default async function SetupPage({ searchParams }: { searchParams: Search }) {
  const sp = await searchParams;
  const doc = setupDoc(typeof sp.doc === "string" ? sp.doc : undefined);
  const index = SETUP_DOCS.findIndex((d) => d.id === doc.id);
  const [checks, source] = await Promise.all([setupChecks(), readRunbook(doc.id)]);
  const prev = SETUP_DOCS[index - 1];
  const next = SETUP_DOCS[index + 1];
  const mine = checks[doc.id];

  return (
    <Page>
      <PageHeader title="Setup"
        description="The runbooks in the order an installation needs them, each with what the stack can already confirm. Steps in Google Cloud and the n8n editor are confirmed by following the guide." />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-8">
        <nav aria-label="Setup guides"
          className="scroll-row -mx-1 flex gap-1 overflow-x-auto px-1 lg:sticky lg:top-20 lg:mx-0 lg:flex-col lg:self-start lg:overflow-visible lg:px-0">
          {SETUP_DOCS.map((d, i) => {
            const current = d.id === doc.id;
            const state = overall(checks[d.id]);
            return (
              <Link key={d.id} href={setupHref(d.id)} aria-current={current ? "page" : undefined} data-doc={d.id} data-state={state}
                className={cn("flex shrink-0 items-center gap-2.5 whitespace-nowrap rounded-md px-3 py-1.5 lg:whitespace-normal text-sm font-medium no-underline transition-colors hover:no-underline",
                  current ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:bg-accent/60 hover:text-foreground")}>
                <span className="w-4 text-right text-xs tabular-nums text-muted-foreground">{i + 1}</span>
                <span className="min-w-0 flex-1 break-words">{d.title}</span>
                <span aria-label={STATE[state].text} title={STATE[state].text} className={cn("size-2 shrink-0 rounded-full", STATE[state].dot)} />
              </Link>
            );
          })}
        </nav>

        <div className="flex min-w-0 flex-col gap-6" data-testid="setup-doc" data-doc={doc.id}>
          <div className="flex flex-col gap-1">
            <p className="text-xs font-medium text-muted-foreground">Step {index + 1} of {SETUP_DOCS.length}</p>
            <h2 className="text-lg font-semibold tracking-tight">{doc.title}</h2>
            <p className="text-sm text-muted-foreground">{doc.summary}</p>
          </div>

          {mine.length > 0 ? (
            <Section title="What the stack can see" description="Live, read only. Open goes to the page where the step is done.">
              <Card className="gap-0 py-0">
                <ul className="flex flex-col divide-y" data-testid="setup-checks">
                  {mine.map((c) => <CheckRow key={c.id} check={c} />)}
                </ul>
              </Card>
            </Section>
          ) : null}

          <Card className="px-6 py-5">
            {source === null
              ? <Empty>The runbook docs/runbooks/{doc.id}.md is not available here. The web service reads it from the read-only mount of docs/runbooks (DOCS_DIR).</Empty>
              : <Markdown source={source} />}
          </Card>

          <div className="flex flex-wrap justify-between gap-2">
            {prev ? <Link className={buttonVariants({ variant: "outline" })} href={setupHref(prev.id)}>← {index}. {prev.title}</Link> : <span />}
            {next ? <Link className={buttonVariants({ variant: "outline" })} href={setupHref(next.id)}>{index + 2}. {next.title} →</Link> : null}
          </div>
        </div>
      </div>
    </Page>
  );
}
