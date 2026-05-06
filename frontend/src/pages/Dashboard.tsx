import { Activity, Bot, MessageSquareText, Radio, Search, Send } from "lucide-react";
import type { TaskState } from "../api/client";
import TaskTimeline from "../components/TaskTimeline";
import AgentLogPanel from "../components/AgentLogPanel";
import ArtifactPanel from "../components/ArtifactPanel";
import WorkspacePanel from "../components/WorkspacePanel";

interface Props {
  task: TaskState | null;
  busy: boolean;
  defaultCommand: string;
  onStart: (command: string) => void;
  onFollowup: (command: string) => void;
}

function statusLabel(status?: string) {
  const labels: Record<string, string> = {
    created: "已创建",
    running: "运行中",
    completed: "已完成",
    failed: "失败",
    waiting_for_user: "等待补充"
  };
  return labels[status || ""] || "等待飞书消息";
}

function FeishuGuide() {
  return (
    <section className="panel feishuGuide">
      <div className="panelTitle">
        <div>
          <h2>飞书群聊入口</h2>
          <p>任务从飞书消息触发，Dashboard 只负责观察执行状态。</p>
        </div>
        <span>IM only</span>
      </div>
      <div className="guideSteps">
        <p><Send size={16} /><span>在飞书群里发送生成文档、PPT、讲稿等自然语言指令。</span></p>
        <p><Search size={16} /><span>发送“查看进度”可查询当前任务阶段和成果链接。</span></p>
        <p><MessageSquareText size={16} /><span>Agent 会在关键阶段主动把进展推送回群聊。</span></p>
      </div>
    </section>
  );
}

export default function Dashboard(props: Props) {
  const { task } = props;
  return (
    <main className="shell desktop">
      <aside className="leftPane">
        <header className="brand">
          <span className="mark"><Bot size={24} /></span>
          <div>
            <h1>AgentPilot for Feishu</h1>
            <p>飞书群聊里的 AI 办公协同 Agent</p>
          </div>
        </header>

        <section className="heroPanel">
          <div>
            <span className="eyebrow"><Radio size={14} /> Live workspace</span>
            <h2>{task?.title || "等待飞书群聊触发任务"}</h2>
            <p>监听飞书消息、理解上下文、规划任务并生成文档、PPT、讲稿和群聊交付消息。</p>
          </div>
          <div className={`statusPill ${task?.status || "ready"}`}>
            <Activity size={15} />
            {statusLabel(task?.status)}
          </div>
        </section>

        <FeishuGuide />
        <WorkspacePanel task={task} />
      </aside>

      <section className="centerPane">
        <TaskTimeline task={task} />
        <AgentLogPanel logs={task?.logs ?? []} task={task} />
      </section>

      <aside className="rightPane">
        <div className="sideHint">
          <MessageSquareText size={18} />
          <span>前端不发送任务指令。请在飞书群聊中触发任务或查询进度。</span>
        </div>
        <ArtifactPanel artifacts={task?.artifacts ?? []} />
      </aside>
    </main>
  );
}
