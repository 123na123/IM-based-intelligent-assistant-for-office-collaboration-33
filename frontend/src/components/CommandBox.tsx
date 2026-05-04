import { useState } from "react";
import { Send, Wand2 } from "lucide-react";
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
  const [followup, setFollowup] = useState("把第 5 页改成流程图形式，并给第 6 页加一段 1 分钟讲稿。");
  return (
    <section className="panel commandPanel">
      <label>自然语言任务</label>
      <textarea value={command} onChange={(e) => setCommand(e.target.value)} />
      <button className="primaryBtn" disabled={busy} onClick={() => onStart(command)} title="启动 Demo 任务">
        <Wand2 size={18} />
        启动 Demo 任务
      </button>
      <div className="mockChat">
        <b>模拟 IM 上下文</b>
        <p>明天给老师汇报校园活动报名系统，报名、审核、签到仍靠人工统计，希望生成方案文档、6 页 PPT 和讲稿。</p>
      </div>
      <label>追加修改指令</label>
      <textarea className="smallText" value={followup} onChange={(e) => setFollowup(e.target.value)} />
      <button className="ghostBtn" disabled={busy || !task} onClick={() => onFollowup(followup)} title="发送修改指令">
        <Send size={17} />
        发送给 Agent
      </button>
    </section>
  );
}
