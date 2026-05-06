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

const sceneLabels: Record<string, string> = {
  intent_entry: "读取群聊",
  understand_and_plan: "理解与规划",
  generate_doc: "生成文档",
  edit_doc: "编辑文档",
  generate_whiteboard: "生成白板",
  generate_slides: "生成 PPT",
  rehearse_slides: "生成讲稿",
  sync_multi_device: "同步状态",
  deliver_summary: "发送成果",
  clarify_requirement: "补充需求"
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
  if (step.scene_id && sceneLabels[step.scene_id]) return sceneLabels[step.scene_id];
  return step.scene_name || (step.metadata?.scene_name ? String(step.metadata.scene_name) : "基础步骤");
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
  const currentStage = task?.current_step || "等待任务启动";

  return (
    <section className="panel timelinePanel">
      <div className="panelTitle">
        <div>
          <h2>执行时间线</h2>
          <p>{currentStage}</p>
        </div>
        <span>{task ? `${task.progress}%` : "Ready"}</span>
      </div>

      <div className="sceneCoverage">
        <span>本次流程覆盖</span>
        <b>{covered.length ? covered.join(" -> ") : "等待规划"}</b>
      </div>
      <div className="progress"><i style={{ width: `${task?.progress ?? 0}%` }} /></div>

      <div className="steps">
        {groups.map((group) => (
          <div className="sceneGroup" key={`${group.id}-${group.steps[0]?.step_id}`}>
            <div className="sceneHeader">
              <span>{sceneLetters[group.id] || "L"}</span>
              <b>{group.name}</b>
            </div>
            {group.steps.map((step) => (
              <div className={`step ${step.status}`} key={step.step_id}>
                <span className="stepIcon">{icon(step.status)}</span>
                <div>
                  <b>{step.name}</b>
                  <p>{step.tool}</p>
                </div>
              </div>
            ))}
          </div>
        ))}
        {!task && <p className="empty">创建任务后，这里会展示 Agent 的规划、执行和交付过程。</p>}
      </div>
    </section>
  );
}
