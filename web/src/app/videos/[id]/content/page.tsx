import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { intParam, label } from "@/lib/format";
import { driveLink, parseResearchSources, videoContent, type TextAsset } from "@/server/queries/content";

export const metadata: Metadata = { title: "Video content" };
export const dynamic = "force-dynamic";

// Generated text is shown as plain text only: React escapes it, and nothing here renders HTML or
// Markdown from generated content. Review of script and storyboard is view-only.
function FileText({ item, empty }: { item: TextAsset | undefined; empty: string }) {
  if (!item) return <p className="muted">{empty}</p>;
  if (item.text === null) {
    const drive = driveLink(item.asset.drive_file_id);
    return (
      <p className="muted">
        The local copy is not available.{" "}
        {drive ? <a href={drive} target="_blank" rel="noreferrer noopener">Open in Google Drive</a> : null}
      </p>
    );
  }
  return <pre className="text" data-asset-type={item.asset.asset_type}>{item.text}</pre>;
}

export default async function VideoContentPage({ params }: { params: Promise<{ id: string }> }) {
  const id = intParam((await params).id);
  if (id === undefined) notFound();
  const content = await videoContent(id);
  if (!content) notFound();
  const { video, scenes, texts, assets } = content;
  const sources = parseResearchSources(texts.research_sources?.text ?? null);

  return (
    <>
      <h1>{video.title ?? `Video ${video.id}`}: content</h1>
      <p><Link href={`/videos/${video.id}`}>Back to history</Link> · {video.channel_slug} · {label(video.status)}</p>

      <h2>Research sources</h2>
      {sources ? (
        <ul data-testid="sources">
          {sources.map((s, i) => (
            <li key={i}>
              {s.url ? <a href={s.url} target="_blank" rel="noreferrer noopener">{s.title}</a> : s.title}
              {s.note ? <span className="muted"> — {s.note}</span> : null}
            </li>
          ))}
        </ul>
      ) : <FileText item={texts.research_sources} empty="No research sources yet." />}

      <h2>Script</h2>
      <FileText item={texts.script} empty="No script yet." />

      <h2>Storyboard</h2>
      {scenes.length === 0 ? <p className="muted">No scenes yet.</p> : (
        <div className="table-wrap">
          <table data-testid="scenes">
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
          </table>
        </div>
      )}

      <h2>Captions</h2>
      <FileText item={texts.captions_vtt ?? texts.captions_srt} empty="No captions yet." />

      <h2>Metadata</h2>
      <FileText item={texts.metadata} empty="No metadata yet." />

      <h2>All files</h2>
      {assets.length === 0 ? <p className="muted">No files recorded.</p> : (
        <div className="table-wrap">
          <table data-testid="assets">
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
          </table>
        </div>
      )}
    </>
  );
}
