import type { TaskState } from "../api/client";

export default function WorkspacePanel({ task }: { task: TaskState | null }) {
  const doc = task?.artifacts.find((artifact) => artifact.artifact_type === "doc");
  const slides = task?.artifacts.find((artifact) => artifact.artifact_type === "slides");
  return (
    <section className="panel workspacePanel">
      <div className="panelTitle"><h2>Current Workspace</h2><span>{task?.trigger_source ?? "ready"}</span></div>
      {task ? (
        <div className="workspaceGrid">
          <p><b>Workspace</b><span>{task.workspace_id?.slice(0, 10) ?? "local-only"}</span></p>
          <p><b>Chat</b><span>{task.chat_id?.slice(0, 12) ?? "-"}</span></p>
          <p><b>Doc</b><span>{doc ? `v${doc.version}` : "-"}</span></p>
          <p><b>PPT</b><span>{slides ? `v${slides.version}` : "-"}</span></p>
          <p><b>Checkpoint</b><span>{task.latest_checkpoint_id?.slice(0, 10) ?? "-"}</span></p>
        </div>
      ) : (
        <p className="empty">Workspace context will appear after a task starts.</p>
      )}
    </section>
  );
}
