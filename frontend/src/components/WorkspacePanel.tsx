import { FileText, MessageSquare, Presentation, Save, Waypoints } from "lucide-react";
import type { TaskState } from "../api/client";

export default function WorkspacePanel({ task }: { task: TaskState | null }) {
  const doc = task?.artifacts.find((artifact) => artifact.artifact_type === "doc");
  const slides = task?.artifacts.find((artifact) => artifact.artifact_type === "slides");
  return (
    <section className="panel workspacePanel">
      <div className="panelTitle">
        <div>
          <h2>当前工作区</h2>
          <p>{task?.intent || "等待群聊任务"}</p>
        </div>
        <span>{task?.trigger_source ?? "ready"}</span>
      </div>
      {task ? (
        <div className="workspaceGrid">
          <p><Waypoints size={15} /><b>Workspace</b><span>{task.workspace_id?.slice(0, 10) ?? "local-only"}</span></p>
          <p><MessageSquare size={15} /><b>Chat</b><span>{task.chat_id?.slice(0, 12) ?? "-"}</span></p>
          <p><FileText size={15} /><b>Doc</b><span>{doc ? `v${doc.version}` : "-"}</span></p>
          <p><Presentation size={15} /><b>PPT</b><span>{slides ? `v${slides.version}` : "-"}</span></p>
          <p className="wide"><Save size={15} /><b>Checkpoint</b><span>{task.latest_checkpoint_id?.slice(0, 14) ?? "-"}</span></p>
        </div>
      ) : (
        <p className="empty">启动任务后，这里会显示群聊、工作区、产物版本和 checkpoint。</p>
      )}
    </section>
  );
}
