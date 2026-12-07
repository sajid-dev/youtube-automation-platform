import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ChannelNameForm } from "@/components/channel-name-form";
import { Icon } from "@/components/icons";
import { SuggestNamesButton } from "@/components/suggest-names-button";
import { DecisionButtons } from "@/components/decision-buttons";
import { StatusBadge } from "@/components/status-badge";
import { formatDateTime, intParam, label } from "@/lib/format";
import { nicheDetail, safeUrl, scoreList } from "@/server/queries/niches";
import { Empty, Facts, Page, PageHeader, Section, Toolbar } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { buttonVariants } from "@/components/ui/button";
import { config } from "@/server/config";
import { onboardingFormUrl } from "@/server/queries/channels";

export const metadata: Metadata = { title: "Niche" };
export const dynamic = "force-dynamic";

function metricText(m: Record<string, unknown>): string {
  const parts: string[] = [];
  if (typeof m.view_count === "number") parts.push(`${m.view_count.toLocaleString("en-GB")} views`);
  if (typeof m.like_count === "number") parts.push(`${m.like_count.toLocaleString("en-GB")} likes`);
  if (typeof m.channel_title === "string") parts.push(m.channel_title);
  if (typeof m.query === "string") parts.push(`search "${m.query}"`);
  return parts.join(", ");
}

export default async function NichePage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  const detail = await nicheDetail(id);
  if (!detail) notFound();
  const { niche: n, evidence, links } = detail;
  return (
    <Page>
      <PageHeader title={n.name} description="Niche recommendation" />
      <Facts data-testid="niche-facts">
        <dt>Status</dt><dd data-status={n.status}><StatusBadge value={n.status} /></dd>
        <dt>Overall score</dt><dd>{n.overall_score.toFixed(1)} of 10</dd>
        <dt>Risk flags</dt><dd>{n.risk_flags.length ? n.risk_flags.map(label).join(", ") : "none"}</dd>
        <dt>Channel name</dt>
        <dd data-channel-name={n.channel?.display_name ?? n.channel_name ?? ""}>
          {n.channel ? <><Link href={`/channels/${n.channel.id}`}>{n.channel.display_name}</Link> (<code>{n.channel.slug}</code>, {label(n.channel.status)})</>
            : n.channel_name ? <>{n.channel_name} (<code>{n.channel_slug}</code>)</>
            : n.status === "recommended" ? "chosen when you approve the niche" : "not chosen"}
        </dd>
        {/* Suggestions matter only until a name is approved: an approved niche shows its chosen name alone. */}
        {n.status === "recommended" && !n.channel ? (
          <><dt>Suggested names</dt>
            <dd className="flex flex-col items-start gap-2">
              <span data-testid="channel-name-suggestions">{n.channel_name_suggestions.length ? n.channel_name_suggestions.join(" · ") : "none yet"}</span>
              <SuggestNamesButton nicheId={n.id} request={n.name_request} />
            </dd></>
        ) : null}
        <dt>Discovery run</dt><dd><code>{n.discovery_run_key}</code>, {formatDateTime(n.created_at)}</dd>
        <dt>Decision</dt>
        <dd data-decision={n.decision?.decision ?? "none"}>
          {n.decision ? <>{label(n.decision.decision)} by {n.decision.reviewer}, {formatDateTime(n.decision.decided_at)}
            {n.decision.reason ? <> — {n.decision.reason}</> : null}</> : "not decided"}
        </dd>
      </Facts>
      {n.status === "recommended" ? (
        <Toolbar data-testid="niche-actions">
          <DecisionButtons subjectType="niche" subjectId={n.id}
            channelNames={{ suggestions: n.channel_name_suggestions, current: n.channel_name }} />
        </Toolbar>
      ) : null}
      {n.status === "approved" && !n.channel ? (
        <Section title="Channel" data-testid="niche-channel"
          description="The name the niche's channel gets. You can change it until the channel is registered.">
          {n.channel_name ? (
            <p className="text-sm" data-testid="approved-channel-name">
              <span className="font-medium">{n.channel_name}</span> <span className="text-muted-foreground">(<code>{n.channel_slug}</code>)</span>
            </p>
          ) : null}
          {/* The other suggestions stay out of sight: changing the name (FR-209) is folded away until wanted. */}
          <details className="group rounded-xl border bg-card shadow-xs" data-testid="change-channel-name" open={!n.channel_name}>
            <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-3 text-sm text-muted-foreground hover:text-foreground">
              {n.channel_name ? "Change the name" : "Choose a name"}
              <span className="transition-transform group-open:rotate-180"><Icon name="chevron" size={14} /></span>
            </summary>
            <div className="flex flex-col gap-4 border-t px-5 py-4">
              <ChannelNameForm nicheId={n.id} suggestions={n.channel_name_suggestions} current={n.channel_name} />
              <SuggestNamesButton nicheId={n.id} request={n.name_request} />
            </div>
          </details>
          {n.channel_name && n.channel_slug ? (
            <div className="flex flex-col gap-3" data-testid="register-niche-channel">
              <p className="text-sm text-muted-foreground">
                Next: <code>scripts/new-channel-adapter.sh {n.channel_slug}</code>, sign in its credential, then register the
                channel. The form opens with this niche and its name filled in (docs/runbooks/channel-onboarding.md,
                &quot;Add a channel&quot;).
              </p>
              {/* Registration stays in n8n (brand uploads, Drive folders); the form asks for its own sign-in. */}
              <a className={buttonVariants({ className: "self-start" })} target="_blank" rel="noreferrer noopener" data-testid="register-niche-channel-link"
                title="Opens the n8n form in a new tab"
                href={onboardingFormUrl(config().N8N_EDITOR_URL,
                  { id: n.id, channel_name: n.channel_name, channel_slug: n.channel_slug })}>
                Register the channel (n8n form) ↗
              </a>
            </div>
          ) : null}
        </Section>
      ) : null}

      <Section title="Scores">
      <Table data-testid="niche-scores">
          <thead><tr><th>Criterion</th><th>Score</th><th>Rationale</th></tr></thead>
          <tbody>
            {scoreList(n.scores).map((s) => (
              <tr key={s.key} data-score={s.key}><td>{label(s.key)}</td><td>{s.score ?? "—"}</td><td>{s.rationale}</td></tr>
            ))}
          </tbody>
        </Table>
      </Section>

      <Section title="Content pillars">
      <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground" data-testid="niche-pillars">
        {n.content_pillars.map((p) => (
          <li key={p.key}><strong>{p.name}</strong> <code>{p.key}</code>{p.description ? <> — {p.description}</> : null}</li>
        ))}
      </ul>
      </Section>

      <Section title="Example topics">
      <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground" data-testid="niche-examples">{n.example_topics.map((t) => <li key={t}>{t}</li>)}</ul>
      </Section>

      <Section title="Evidence">
      {evidence.length === 0 ? <Empty>No evidence stored.</Empty> : (
        <Table data-testid="niche-evidence">
            <thead><tr><th>Source</th><th>Kind</th><th>Details</th><th>Retrieved</th></tr></thead>
            <tbody>
              {evidence.map((e) => {
                const href = safeUrl(e.url);
                return (
                  <tr key={e.id}>
                    <td>{href ? <a href={href} rel="noreferrer noopener" target="_blank">{e.title || e.url}</a> : (e.title || e.url)}</td>
                    <td>{label(e.source_type)}</td><td>{metricText(e.metrics)}</td>
                    <td className="whitespace-nowrap">{formatDateTime(e.retrieved_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title="Channel links waiting for a decision">
      {links.length === 0 ? <Empty>None.</Empty> : (
        <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground" data-testid="niche-links">
          {links.map((l) => (
            <li key={l.channel_id}>
              <Link href={`/channels/${l.channel_id}`}>{l.channel_name}</Link> ({label(l.channel_status)}){" "}
              <DecisionButtons subjectType="channel_link" subjectId={l.channel_id} approveLabel="Approve link" />
            </li>
          ))}
        </ul>
      )}
      </Section>
    </Page>
  );
}
