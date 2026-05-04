import type { Artifact } from "../api/client";
import DocPreview from "./DocPreview";
import SlidePreview from "./SlidePreview";

export default function ArtifactPanel({ artifacts }: { artifacts: Artifact[] }) {
  const doc = artifacts.find((a) => a.artifact_type === "doc");
  const slides = artifacts.find((a) => a.artifact_type === "slides");
  const notes = artifacts.find((a) => a.artifact_type === "speaker_notes");
  const summary = artifacts.find((a) => a.artifact_type === "summary");
  return (
    <section className="panel artifactPanel">
      <div className="panelTitle"><h2>成果面板</h2><span>{artifacts.length}</span></div>
      <div className="artifactLinks">
        {artifacts.map((artifact) => (
          <div className="artifactLink" key={artifact.artifact_id}>
            <a href={artifact.url} target="_blank" rel="noreferrer">
              {artifact.title} <small>v{artifact.version}</small>
            </a>
            {artifact.source_task_id && (
              <a className="historyLink" href={`/api/tasks/${artifact.source_task_id}/versions/${artifact.artifact_type}`} target="_blank" rel="noreferrer">
                history
              </a>
            )}
          </div>
        ))}
        {artifacts.length === 0 && <p className="empty">文档、PPT 和讲稿会出现在这里。</p>}
      </div>
      {doc && <DocPreview artifact={doc} />}
      {slides && <SlidePreview artifact={slides} />}
      {notes && <div className="preview"><h3>讲稿摘要</h3><pre>{notes.preview}</pre></div>}
      {summary && <div className="preview"><h3>交付摘要</h3><pre>{summary.preview}</pre></div>}
    </section>
  );
}
