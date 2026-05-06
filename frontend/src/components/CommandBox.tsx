import { useState } from "react";
import { MessageCircle, Send, Sparkles, Wand2 } from "lucide-react";
import type { TaskState } from "../api/client";

interface Props {
  task: TaskState | null;
  busy: boolean;
  defaultCommand: string;
  onStart: (command: string) => void;
  onFollowup: (command: string) => void;
}

export default function CommandBox({ task, busy, defaultCommand, onStart, onFollowup }: Props) {
  const [command, setCommand] = useState(defaultCommand);
  const [followup, setFollowup] = useState("把文档改得更适合同学阅读，并补充 3 条适合课堂展示的亮点。");

  return (
    <section className="panel commandPanel">
      <div className="panelTitle">
        <h2>任务指令</h2>
        <span><Sparkles size={14} /> Demo</span>
      </div>

      <label htmlFor="task-command">自然语言任务</label>
      <textarea id="task-command" value={command} onChange={(e) => setCommand(e.target.value)} />
      <button className="primaryBtn" disabled={busy} onClick={() => onStart(command)} title="启动 Demo 任务">
        <Wand2 size={18} />
        启动任务
      </button>

      <div className="mockChat">
        <b><MessageCircle size={15} /> 群聊上下文示例</b>
        <p>同学们在飞书群里讨论选题、受众、交付形式和展示时间，Agent 会结合最近消息生成正式文档、PPT 或讲稿。</p>
      </div>

      <label htmlFor="followup-command">追加修改指令</label>
      <textarea id="followup-command" className="smallText" value={followup} onChange={(e) => setFollowup(e.target.value)} />
      <button className="ghostBtn" disabled={busy || !task} onClick={() => onFollowup(followup)} title="发送给 Agent">
        <Send size={17} />
        发送给 Agent
      </button>
    </section>
  );
}
