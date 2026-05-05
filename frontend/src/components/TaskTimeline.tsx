import { Check, Clock, Loader2, X } from "lucide-react";
import type { StepStatus, TaskState, TaskStep } from "../api/client";

const sceneLetters: Record<string, string> = {
  intent_entry: "A",
  understand_and_plan: "B",
  generate_doc: "C",
  edit_doc: "C",
  generate_whiteboard: "C",
  generate_slides: "D",
  rehearse_slides: "D",
  sync_multi_device: "E",
  deliver_summary: "F",
  clarify_requirement: "?"
};

function icon(status: StepStatus) {
  if (status === "done") return <Check size={16} />;
  if (status === "running") return <Loader2 className="spin" size={16} />;
  if (status === "failed") return <X size={16} />;
  return <Clock size={16} />;
}

function sceneKey(step: TaskStep) {
  return step.scene_id || "legacy";
}

function sceneName(step: TaskStep) {
  return step.scene_name || (step.metadata?.scene_name ? String(step.metadata.scene_name) : "Legacy Steps");
}

function groupSteps(steps: TaskStep[]) {
  const groups: Array<{ id: string; name: string; steps: TaskStep[] }> = [];
  for (const step of steps) {
    const id = sceneKey(step);
    const last = groups[groups.length - 1];
    if (last && last.id === id) {
      last.steps.push(step);
    } else {
      groups.push({ id, name: sceneName(step), steps: [step] });
    }
  }
  return groups;
}

function coverage(steps: TaskStep[]) {
  const letters = steps
    .map((step) => (step.scene_id ? sceneLetters[step.scene_id] : undefined))
    .filter(Boolean) as string[];
  return Array.from(new Set(letters));
}

export default function TaskTimeline({ task }: { task: TaskState | null }) {
  const groups = groupSteps(task?.steps ?? []);
  const covered = coverage(task?.steps ?? []);
  return (
    <section className="panel timelinePanel">
      <div className="panelTitle">
        <h2>Agent Timeline</h2>
        <span>{task ? `${task.progress}%` : "Waiting"}</span>
      </div>
      <div className="sceneCoverage">
        <span>本次编排覆盖</span>
        <b>{covered.length ? covered.join(" -> ") : "Legacy"}</b>
      </div>
      <div className="progress"><i style={{ width: `${task?.progress ?? 0}%` }} /></div>
      <div className="steps">
        {groups.map((group) => (
          <div className="sceneGroup" key={`${group.id}-${group.steps[0]?.step_id}`}>
            <div className="sceneHeader">
              <span>{sceneLetters[group.id] || "Legacy"}</span>
              <b>{group.name}</b>
            </div>
            {group.steps.map((step) => (
              <div className={`step ${step.status}`} key={step.step_id}>
                <span className="stepIcon">{icon(step.status)}</span>
                <div>
                  <b>{step.name}</b>
                  <p>{step.scene_name ? `${step.scene_name} · ${step.tool}` : step.tool}</p>
                </div>
              </div>
            ))}
          </div>
        ))}
        {!task && <p className="empty">等待创建任务后展示 Agent 编排过程。</p>}
      </div>
    </section>
  );
}
