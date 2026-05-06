import { ExternalLink, FileText, History, Presentation, StickyNote, Workflow } from "lucide-react";
import type { Artifact } from "../api/client";
import DocPreview from "./DocPreview";
import SlidePreview from "./SlidePreview";

const labels: Record<string, string> = {
  doc: "文档",
  slides: "PPT",
  whiteboard: "白板",
  speaker_notes: "讲稿",
  summary: "摘要"
};

function artifactIcon(type: string) {
  if (type === "slides") return <Presentation size={17} />;
  if (type === "whiteboard") return <Workflow size={17} />;
  if (type === "speaker_notes") return <StickyNote size={17} />;
  return <FileText size={17} />;
}

export default function ArtifactPanel({ artifacts }: { artifacts: Artifact[] }) {
  const doc = artifacts.find((a) => a.artifact_type === "doc");
  const slides = artifacts.find((a) => a.artifact_type === "slides");
  const whiteboard = artifacts.find((a) => a.artifact_type === "whiteboard");
  const notes = artifacts.find((a) => a.artifact_type === "speaker_notes");
  const summary = artifacts.find((a) => a.artifact_type === "summary");
  const isDev = typeof window !== "undefined" && ["localhost", "127.0.0.1"].includes(window.location.hostname);

  return (
    <section className="panel artifactPanel">
      <div className="panelTitle">
        <div>
          <h2>成果面板</h2>
          <p>文档、PPT、白板和讲稿</p>
        </div>
        <span>{artifacts.length}</span>
      </div>

      <div className="artifactLinks">
        {artifacts.map((artifact) => (
          <div className="artifactLink" key={artifact.artifact_id}>
            <a href={artifact.url} target="_blank" rel="noreferrer">
              {artifactIcon(artifact.artifact_type)}
              <span>{artifact.title}</span>
              <small>{labels[artifact.artifact_type] || artifact.artifact_type} v{artifact.version}</small>
              <ExternalLink size={15} />
            </a>
            <div className="artifactActions">
              {artifact.source_task_id && (
                <a className="historyLink" href={`/api/tasks/${artifact.source_task_id}/versions/${artifact.artifact_type}`} target="_blank" rel="noreferrer">
                  <History size={13} /> history
                </a>
              )}
              {artifact.artifact_type === "slides" && typeof artifact.metadata?.pptx_url === "string" && (
                <a className="historyLink" href={artifact.metadata.pptx_url} target="_blank" rel="noreferrer">pptx</a>
              )}
              {artifact.artifact_type === "slides" && typeof artifact.metadata?.deck_json_url === "string" && isDev && (
                <a className="historyLink" href={artifact.metadata.deck_json_url} target="_blank" rel="noreferrer">json</a>
              )}
            </div>
          </div>
        ))}
        {artifacts.length === 0 && <p className="empty">任务产物会在这里出现，包含可打开的飞书链接或本地预览。</p>}
      </div>

      {doc && <DocPreview artifact={doc} />}
      {slides && <SlidePreview artifact={slides} />}
      {whiteboard && <div className="preview"><h3>白板预览</h3><a href={whiteboard.url} target="_blank" rel="noreferrer">{whiteboard.title}</a><pre>{whiteboard.preview}</pre></div>}
      {notes && <div className="preview"><h3>讲稿摘要</h3><pre>{notes.preview}</pre></div>}
      {summary && <div className="preview"><h3>交付摘要</h3><pre>{summary.preview}</pre></div>}
    </section>
  );
}
