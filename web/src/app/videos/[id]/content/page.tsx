import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { intParam, label } from "@/lib/format";
import { driveLink, parseResearchSources, videoContent, type TextAsset } from "@/server/queries/content";
import { Empty, Page, PageHeader, Section, TextBlock } from "@/components/ui/page";
import { Table } from "@/components/ui/table";

export const metadata: Metadata = { title: "Video content" };
export const dynamic = "force-dynamic";

// Generated text is shown as plain text only: React escapes it, and nothing here renders HTML or
// Markdown from generated content. Review of script and storyboard is view-only.
function FileText({ item, empty }: { item: TextAsset | undefined; empty: string }) {
  if (!item) return <p className="text-muted-foreground">{empty}</p>;
  if (item.text === null) {
    const drive = driveLink(item.asset.drive_file_id);
    return (
      <p className="text-muted-foreground">
        The local copy is not available.{" "}
        {drive ? <a href={drive} target="_blank" rel="noreferrer noopener">Open in Google Drive</a> : null}
      </p>
    );
  }
  return <TextBlock data-asset-type={item.asset.asset_type}>{item.text}</TextBlock>;
}

export default async function VideoContentPage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  const content = await videoContent(id);
  if (!content) notFound();
  const { video, scenes, texts, assets } = content;
  const sources = parseResearchSources(texts.research_sources?.text ?? null);

  return (
    <Page>
      <PageHeader title={<>{video.title ?? `Video ${video.id}`}: content</>}
        description={<><Link href={`/videos/${video.id}`}>Back to history</Link> · {video.channel_slug} · {label(video.status)}</>} />
      <Section title="Research sources">
      {sources ? (
        <ul className="list-disc space-y-1 pl-5 marker:text-muted-foreground" data-testid="sources">
          {sources.map((s, i) => (
            <li key={i}>
              {s.url ? <a href={s.url} target="_blank" rel="noreferrer noopener">{s.title}</a> : s.title}
              {s.note ? <span className="text-muted-foreground"> — {s.note}</span> : null}
            </li>
          ))}
        </ul>
      ) : <FileText item={texts.research_sources} empty="No research sources yet." />}
      </Section>

      <Section title="Script">
      <FileText item={texts.script} empty="No script yet." />
      </Section>

      <Section title="Storyboard">
      {scenes.length === 0 ? <Empty>No scenes yet.</Empty> : (
        <Table data-testid="scenes">
            <thead><tr><th>#</th><th>Narration</th><th>Visual</th><th>Prompt</th><th>Motion</th><th>On-screen text</th><th>Planned</th><th>Audio</th></tr></thead>
            <tbody>
              {scenes.map((s) => (
                <tr key={s.scene_no}>
                  <td>{s.scene_no}</td><td>{s.narration}</td><td>{label(s.visual_type)}</td><td>{s.visual_prompt ?? ""}</td>
                  <td>{s.motion ?? ""}</td><td>{s.onscreen_text ?? ""}</td>
                  <td>{s.planned_duration_ms !== null ? `${(s.planned_duration_ms / 1000).toFixed(1)}s` : "—"}</td>
                  <td>{s.audio_duration_ms !== null ? `${(s.audio_duration_ms / 1000).toFixed(1)}s` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </Table>
      )}
      </Section>

      <Section title="Captions">
      <FileText item={texts.captions_vtt ?? texts.captions_srt} empty="No captions yet." />
      </Section>

      <Section title="Metadata">
      <FileText item={texts.metadata} empty="No metadata yet." />
      </Section>

      <Section title="All files">
      {assets.length === 0 ? <Empty>No files recorded.</Empty> : (
        <Table data-testid="assets">
            <thead><tr><th>Type</th><th>Path</th><th>Version</th><th>Local</th><th>Drive</th></tr></thead>
            <tbody>
              {assets.map((a) => {
                const drive = driveLink(a.drive_file_id);
                return (
                  <tr key={a.id}>
                    <td>{label(a.asset_type)}</td><td><code>{a.relative_path}</code></td><td>{a.version ?? "—"}</td>
                    <td>{a.mime_type ? <a href={`/api/assets/${a.id}/file`}>open</a> : "—"}</td>
                    <td>{drive ? <a href={drive} target="_blank" rel="noreferrer noopener">Drive</a> : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
      )}
      </Section>
    </Page>
  );
}
