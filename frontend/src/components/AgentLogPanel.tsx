import { TerminalSquare } from "lucide-react";
import type { AgentLog, TaskState } from "../api/client";

export default function AgentLogPanel({ logs, task }: { logs: AgentLog[]; task?: TaskState | null }) {
  return (
    <section className="panel logPanel">
      <div className="panelTitle">
        <div>
          <h2>执行日志</h2>
          <p>后端 Agent 实时事件</p>
        </div>
        <span><TerminalSquare size={14} /> {logs.length}</span>
      </div>
      {task && (
        <p className="taskMeta">
          task: {task.task_id.slice(0, 8)} · updated: {task.updated_at?.replace("T", " ").slice(0, 19) ?? "-"}
        </p>
      )}
      <div className="logs">
        {logs.map((log, index) => <p key={`${log.ts}-${index}`}><em>{log.ts}</em>{log.message}</p>)}
        {logs.length === 0 && <p className="empty">暂无日志。</p>}
      </div>
    </section>
  );
}
