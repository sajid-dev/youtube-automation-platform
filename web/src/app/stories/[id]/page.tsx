import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ActionButton } from "@/components/action-button";
import { AutoRefresh } from "@/components/auto-refresh";
import { StoryDecision } from "@/components/story-forms";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Empty, Facts, Page, PageHeader, Section, Toolbar } from "@/components/ui/page";
import { Table } from "@/components/ui/table";
import { formatUsd, intParam, label } from "@/lib/format";
import { scriptBlocks, STORY_STATE_LABEL, storyState, storySteps } from "@/lib/story";
import { parseResearchSources, videoContent } from "@/server/queries/content";
import { RECOVERABLE_STATUSES } from "@/server/queries/history";
import { storyDetail } from "@/server/queries/stories";

export const metadata: Metadata = { title: "Story" };
export const dynamic = "force-dynamic";

// Generated text is shown as plain text only: React escapes it (as on the content page).
export default async function StoryPage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  const [detail, content] = await Promise.all([storyDetail(id), videoContent(id)]);
  if (!detail || !content) notFound();
  const { story, runs, notes, check } = detail;
  const state = storyState(story);
  // Retry on a failed script check writes the script again with the checker's findings (video_restart).
  const fixable = story.status === "failed" && story.current_stage === "script_check";
  const steps = storySteps(story, runs);
  const sources = parseResearchSources(content.texts.research_sources?.text ?? null);
  const script = content.texts.script?.text ?? null;

  return (
    <Page>
      <PageHeader title={story.title ?? `Story ${story.id}`} actions={state === "writing" ? <AutoRefresh seconds={10} /> : null}
        description={<><Link href={`/stories?channel=${story.channel_id}`}>Back to stories</Link> · {story.channel_name} · {story.format} · {formatUsd(story.spent_usd)} spent</>} />
      <Card className="gap-3 px-5" data-testid="story-state">
        <span className="font-medium" role="status">{STORY_STATE_LABEL[state]}</span>
        <ol className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
          {steps.map((s, i) => (
            <li key={s.stage} data-stage={s.stage} data-state={s.state}>
              <a href={`#step-${s.stage}`}>{i + 1}. {s.name}</a> <span className="text-muted-foreground">{label(s.state)}</span>
            </li>
          ))}
        </ol>
        {story.failure_reason ? <p className="text-sm text-destructive">{story.failure_reason}</p> : null}
        {fixable ? <p className="text-sm">Fix script writes a new version using the findings under <a href="#step-script_check">Script check</a>. It is a paid AI step.</p> : null}
        {story.skip_reason ? <p className="text-sm text-muted-foreground">{story.skip_reason}</p> : null}
      </Card>
      {state === "waiting_approval" ? <StoryDecision videoId={story.id} /> : null}
      <Toolbar>
        {state === "approved" ? <Link href={`/videos/${story.id}`}>See the video&apos;s progress</Link> : null}
        {state === "stopped" && RECOVERABLE_STATUSES.has(story.status) ? (
          <>
            <ActionButton body={{ action: "retry_video", subject_id: story.id }} label={fixable ? "Fix script" : "Retry"} />
            <ActionButton body={{ action: "abandon_video", subject_id: story.id }} label="Abandon" secondary confirm="Abandon this story?" />
          </>
        ) : null}
      </Toolbar>

      <Section title="1. Topic" id="step-topic_select">
        {story.title ? (
          <Facts data-testid="story-topic">
            <dt>Title</dt><dd>{story.title}</dd>
            <dt>Summary</dt><dd>{story.summary ?? "—"}</dd>
            <dt>Content pillar</dt><dd>{label(story.pillar_key)}</dd>
          </Facts>
        ) : <Empty>No topic yet.</Empty>}
      </Section>

      <Section title="2. Research" id="step-research">
        {sources ? (
          <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground" data-testid="sources">
            {sources.map((s, i) => (
              <li key={i}>{s.url ? <a href={s.url} target="_blank" rel="noreferrer noopener">{s.title}</a> : s.title}</li>
            ))}
          </ul>
        ) : <Empty>No research sources yet.</Empty>}
        {notes ? (
          <details className="rounded-xl border bg-card px-5 py-3 shadow-xs">
            <summary className="cursor-pointer text-sm font-medium">Research notes</summary>
            <p className="mt-3 whitespace-pre-wrap text-sm">{notes}</p>
          </details>
        ) : null}
      </Section>

      <Section title="3. Script" id="step-script_write">
        {script ? (
          <Card className="gap-3 px-5" data-asset-type="script">
            {scriptBlocks(script).map((b, i) => b.heading
              ? <h3 key={i} className="text-sm font-semibold">{b.text}</h3>
              : <p key={i} className="max-w-3xl text-sm leading-relaxed whitespace-pre-line">{b.text}</p>)}
          </Card>
        ) : <Empty>No script yet.</Empty>}
      </Section>

      <Section title="4. Script check" id="step-script_check">
        {check ? (
          <div className="flex flex-col gap-3" data-testid="story-check">
            <p className="flex flex-wrap items-center gap-2 text-sm">
              <Badge tone={check.passed ? "ok" : "warn"}>{check.passed ? "passed" : "not passed"}</Badge>
              {check.scores ? Object.entries(check.scores).map(([k, v]) => <span key={k} className="text-muted-foreground">{label(k)} {v}/5</span>) : null}
            </p>
            {check.issues.length ? (
              <ul className="list-disc space-y-1 pl-5 text-sm marker:text-muted-foreground">
                {check.issues.map((i, n) => <li key={n}><strong>{label(i.kind)}:</strong> {i.detail}</li>)}
              </ul>
            ) : null}
          </div>
        ) : <Empty>Not checked yet.</Empty>}
      </Section>

      <Section title="5. Storyboard" id="step-storyboard">
        {content.scenes.length === 0 ? <Empty>No storyboard yet.</Empty> : (
          <Table data-testid="scenes" className="min-w-[44rem] table-fixed">
            <thead><tr><th className="w-[5%]">#</th><th className="w-[34%]">Narration</th><th className="w-[9%]">Visual</th><th className="w-[32%]">Prompt</th><th className="w-[12%]">On-screen text</th><th className="w-[8%]">Time</th></tr></thead>
            <tbody>
              {content.scenes.map((s) => (
                <tr key={s.scene_no}>
                  <td>{s.scene_no}</td><td>{s.narration}</td><td>{label(s.visual_type)}</td><td>{s.visual_prompt ?? ""}</td>
                  <td>{s.onscreen_text ?? ""}</td>
                  <td>{s.planned_duration_ms !== null ? `${(s.planned_duration_ms / 1000).toFixed(1)}s` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Section>
    </Page>
  );
}
