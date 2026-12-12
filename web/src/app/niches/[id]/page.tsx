import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ActionButton } from "@/components/action-button";
import { ChannelNameForm } from "@/components/channel-name-form";
import { RefreshWhile } from "@/components/custom-niche-form";
import { Icon } from "@/components/icons";
import { SuggestNamesButton } from "@/components/suggest-names-button";
import { DecisionButtons } from "@/components/decision-buttons";
import { StatusBadge } from "@/components/status-badge";
import { deciderLabel } from "@/lib/actor";
import { formatDateTime, intParam, label } from "@/lib/format";
import { type NicheDetail, nicheDetail, safeUrl, scoreList } from "@/server/queries/niches";
import { Empty, Facts, Page, PageHeader, Section, Toolbar } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { Button, buttonVariants } from "@/components/ui/button";
import { Can } from "@/components/viewer";
import { config } from "@/server/config";
import { n8nUrl, onboardingFormUrl } from "@/server/queries/channels";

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
        {n.advice ? (
          <><dt>AI advice</dt>
            <dd data-testid="niche-advice" data-recommends={String(n.ai_recommends)}>
              <strong>{n.ai_recommends ? "Recommended." : "Not recommended."}</strong> {n.advice}
            </dd></>
        ) : null}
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
              <div data-testid="channel-name-suggestions">
                {/* Keyed by the number of names, so new suggestions start with one selected. */}
                <DecisionButtons key={n.channel_name_suggestions.length} open subjectType="niche" subjectId={n.id}
                  channelNames={{ suggestions: n.channel_name_suggestions, current: n.channel_name }} />
              </div>
              <SuggestNamesButton nicheId={n.id} request={n.name_request} />
            </dd></>
        ) : null}
        <dt>Discovery run</dt><dd><code>{n.discovery_run_key}</code>, {formatDateTime(n.created_at)}</dd>
        <dt>Decision</dt>
        <dd data-decision={n.decision?.decision ?? "none"}>
          {n.decision ? <>{label(n.decision.decision)} by {deciderLabel(n.decision)}, {formatDateTime(n.decision.decided_at)}
            {n.decision.reason ? <> — {n.decision.reason}</> : null}</> : "not decided"}
        </dd>
      </Facts>
      {n.status === "recommended" && n.channel ? (
        <Toolbar data-testid="niche-actions">
          <DecisionButtons subjectType="niche" subjectId={n.id}
            channelNames={{ suggestions: n.channel_name_suggestions, current: n.channel_name }} />
        </Toolbar>
      ) : null}
      {n.status === "approved" || n.image_path ? <NicheImage n={n} /> : null}
      {n.status === "approved" ? <NicheChannel n={n} editorUrl={config().N8N_EDITOR_URL} /> : null}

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

// The niche's image (spec 027, FR-2705): made after approval; the button covers a failed or earlier one.
function NicheImage({ n }: { n: NicheDetail }) {
  const request = n.image_request;
  return (
    <Section title="Image" data-testid="niche-image" data-state={request?.state ?? "none"}>
      {n.image_path ? (
        // eslint-disable-next-line @next/next/no-img-element -- a session-checked local file, not optimisable
        <img src={`/api/niches/${n.id}/image`} alt={`Picture for the niche ${n.name}`} width={640} height={360}
          className="h-auto w-full max-w-2xl rounded-xl border" />
      ) : request?.state === "running" ? (
        <p role="status" className="text-sm text-muted-foreground">Making the image…</p>
      ) : (
        <div className="flex flex-col items-start gap-2">
          {request?.state === "failed" ? <p className="text-sm text-destructive">The last request failed: {request.error ?? "unknown error"}.</p> : null}
          <ActionButton label="Generate image" body={{ action: "generate_niche_image", subject_id: n.id }} />
        </div>
      )}
      <RefreshWhile running={!n.image_path && request?.state === "running"} />
    </Section>
  );
}

// An approved niche's channel (FR-209, FR-210): its name, then its YouTube adapter workflow in n8n, then
// registration. The name is free until the workflow exists; after that only Force change name renames it,
// which makes a new workflow for the new slug and archives the old one.
function NicheChannel({ n, editorUrl }: { n: NicheDetail; editorUrl: string }) {
  const name = n.channel?.display_name ?? n.channel_name;
  const slug = n.channel?.slug ?? n.adapter?.slug ?? n.channel_slug;
  const locked = n.adapter !== null || n.channel !== null;
  const fold = "group rounded-xl border bg-card shadow-xs";
  const summary = "flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-3 text-sm text-muted-foreground hover:text-foreground";
  return (
    <Section title="Channel" data-testid="niche-channel"
      description={locked ? "The channel name is locked because the channel workflow exists. Force change name renames it anyway."
        : "The name the niche's channel gets. You can change it until the channel workflow is created."}>
      {name ? (
        <p className="text-sm" data-testid="approved-channel-name" data-locked={locked}>
          <span className="font-medium">{name}</span> <span className="text-muted-foreground">(<code>{slug}</code>)</span>
          {locked ? <span className="ml-2 inline-flex items-center gap-1 align-middle text-muted-foreground"><Icon name="lock" size={12} /> locked</span> : null}
        </p>
      ) : null}
      {!locked ? (
        // The other suggestions stay out of sight: changing the name (FR-209) is folded away until wanted.
        <details className={fold} data-testid="change-channel-name" open={!n.channel_name}>
          <summary className={summary}>
            {n.channel_name ? "Change the name" : "Choose a name"}
            <span className="transition-transform group-open:rotate-180"><Icon name="chevron" size={14} /></span>
          </summary>
          <div className="flex flex-col gap-4 border-t px-5 py-4">
            <ChannelNameForm nicheId={n.id} suggestions={n.channel_name_suggestions} current={n.channel_name} />
            <SuggestNamesButton nicheId={n.id} request={n.name_request} />
          </div>
        </details>
      ) : null}

      <div className="flex flex-col gap-3" data-testid="channel-workflow" data-workflow={n.adapter?.workflow_id ?? ""}>
        <h3 className="text-sm font-medium">Channel workflow</h3>
        {n.adapter ? (
          <>
            <span className="flex flex-wrap items-center gap-3">
              <Button disabled data-testid="workflow-created">Workflow created</Button>
              <code>{n.adapter.workflow_id}</code>
              <a className="text-sm" target="_blank" rel="noreferrer noopener" title="Opens n8n in a new tab"
                href={n8nUrl(editorUrl, `workflow/${n.adapter.workflow_id}`)}>Open in n8n ↗</a>
            </span>
            <p className="text-sm text-muted-foreground">
              <code>int-youtube-adapter--{n.adapter.slug}</code>, published{n.adapter.created_at ? <> {formatDateTime(n.adapter.created_at)}</> : null}.
              {n.adapter.credential_id ? (
                <> Before registering, sign in its YouTube credential{" "}
                  <a target="_blank" rel="noreferrer noopener" href={n8nUrl(editorUrl, `home/credentials/${n.adapter.credential_id}`)}>
                    <code>{n.adapter.credential_name}</code> ↗</a> with the channel&apos;s Google account (client ID and secret, then
                  Sign in with Google).</>
              ) : null}
            </p>
          </>
        ) : n.channel ? (
          <p className="text-sm text-muted-foreground">The registered channel has no channel workflow recorded. Force change name
            creates one, with a new YouTube sign-in credential.</p>
        ) : n.channel_name ? (
          <>
            <p className="text-sm text-muted-foreground">
              Creates the YouTube sign-in credential <code>youtube-{n.channel_slug}</code> and the workflow{" "}
              <code>int-youtube-adapter--{n.channel_slug}</code> in n8n, and publishes it. The channel name is then locked.
            </p>
            <span data-testid="create-channel-workflow">
              <ActionButton label="Create workflow" body={{ action: "create_channel_workflow", subject_id: n.id }}
                confirm={`Create the channel workflow for "${n.channel_name}" in n8n? The channel name is locked afterwards.`} />
            </span>
          </>
        ) : (
          <span className="flex flex-wrap items-center gap-3">
            <Button disabled data-testid="create-channel-workflow-disabled">Create workflow</Button>
            <span className="text-sm text-muted-foreground">Choose the channel name first.</span>
          </span>
        )}
      </div>

      {!n.channel && n.channel_name ? (
        <Can permission="manage_channels">
        <div className="flex flex-col gap-3" data-testid="register-niche-channel">
          <h3 className="text-sm font-medium">Register the channel</h3>
          {/* Registration stays in n8n (brand uploads, Drive folders); the form asks for its own sign-in and
              takes this niche's workflow by itself (docs/runbooks/channel-onboarding.md, "Add a channel"). */}
          {n.adapter ? (
            <a className={buttonVariants({ className: "self-start" })} target="_blank" rel="noreferrer noopener" data-testid="register-niche-channel-link"
              title="Opens the n8n form in a new tab"
              href={onboardingFormUrl(editorUrl, { id: n.id, channel_name: n.channel_name, channel_slug: n.adapter.slug,
                adapter_workflow_id: n.adapter.workflow_id })}>
              Register the channel (n8n form) ↗
            </a>
          ) : (
            <span className="flex flex-wrap items-center gap-3">
              <Button disabled data-testid="register-niche-channel-disabled">Register the channel (n8n form)</Button>
              <span className="text-sm text-muted-foreground">Create the channel workflow first.</span>
            </span>
          )}
        </div>
        </Can>
      ) : null}

      {locked ? (
        <details className={fold} data-testid="force-channel-name">
          <summary className={summary}>
            Force change name…
            <span className="transition-transform group-open:rotate-180"><Icon name="chevron" size={14} /></span>
          </summary>
          <div className="flex flex-col gap-3 border-t px-5 py-4">
            <p className="text-sm text-muted-foreground">
              {n.channel ? "The niche and its channel get" : "The niche gets"} the new name and slug. A new channel workflow is created for
              the new slug and published{n.channel ? ", and the channel uses it" : ""}; the old one
              {n.adapter ? <> (<code>{n.adapter.workflow_id}</code>)</> : null} is archived. The YouTube sign-in credential is
              kept, so no new sign-in is needed; Drive folders keep their names. Not possible while a video of the channel
              is in production or waiting to publish.
            </p>
            <ChannelNameForm nicheId={n.id} suggestions={n.channel_name_suggestions} current={name} force />
          </div>
        </details>
      ) : null}
    </Section>
  );
}
