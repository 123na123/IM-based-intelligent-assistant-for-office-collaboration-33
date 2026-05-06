import { Bot, MessageSquareText, Search, Send } from "lucide-react";
import type { TaskState } from "../api/client";
import TaskTimeline from "../components/TaskTimeline";
import ArtifactPanel from "../components/ArtifactPanel";
import AgentLogPanel from "../components/AgentLogPanel";
import WorkspacePanel from "../components/WorkspacePanel";

interface Props {
  task: TaskState | null;
  busy: boolean;
  defaultCommand: string;
  onStart: (command: string) => void;
  onFollowup: (command: string) => void;
}

export default function MobileDashboard(props: Props) {
  return (
    <main className="shell mobile">
      <header className="mobileHeader">
        <span className="mark"><Bot size={22} /></span>
        <div>
          <h1>AgentPilot</h1>
          <p>飞书 AI 办公协同</p>
        </div>
        <strong>{props.task?.status ?? "ready"}</strong>
      </header>
      <section className="panel feishuGuide">
        <div className="panelTitle">
          <div>
            <h2>飞书群聊入口</h2>
            <p>前端仅展示任务状态。</p>
          </div>
          <span>IM</span>
        </div>
        <div className="guideSteps">
          <p><Send size={16} /><span>在群里发送生成类指令。</span></p>
          <p><Search size={16} /><span>发送“查看进度”查询状态。</span></p>
          <p><MessageSquareText size={16} /><span>Agent 主动推送阶段进展。</span></p>
        </div>
      </section>
      <WorkspacePanel task={props.task} />
      <TaskTimeline task={props.task} />
      <ArtifactPanel artifacts={props.task?.artifacts ?? []} />
      <AgentLogPanel logs={props.task?.logs ?? []} task={props.task} />
    </main>
  );
}
