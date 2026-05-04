import { Check, Clock, Loader2, X } from "lucide-react";
import type { StepStatus, TaskState } from "../api/client";

function icon(status: StepStatus) {
  if (status === "done") return <Check size={16} />;
  if (status === "running") return <Loader2 className="spin" size={16} />;
  if (status === "failed") return <X size={16} />;
  return <Clock size={16} />;
}

export default function TaskTimeline({ task }: { task: TaskState | null }) {
  return (
    <section className="panel timelinePanel">
      <div className="panelTitle">
        <h2>Agent 任务时间线</h2>
        <span>{task ? `${task.progress}%` : "等待启动"}</span>
      </div>
      <div className="progress"><i style={{ width: `${task?.progress ?? 0}%` }} /></div>
      <div className="steps">
        {(task?.steps ?? []).map((step) => (
          <div className={`step ${step.status}`} key={step.step_id}>
            <span className="stepIcon">{icon(step.status)}</span>
            <div>
              <b>{step.name}</b>
              <p>{step.tool}</p>
            </div>
          </div>
        ))}
        {!task && <p className="empty">输入指令后，Agent 会自动规划并执行完整办公流程。</p>}
      </div>
    </section>
  );
}
