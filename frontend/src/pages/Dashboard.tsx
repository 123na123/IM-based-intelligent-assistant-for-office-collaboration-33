import type { TaskState } from "../api/client";
import CommandBox from "../components/CommandBox";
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

export default function Dashboard(props: Props) {
  return (
    <main className="shell desktop">
      <aside className="leftPane">
        <div className="brand">
          <span className="mark">AP</span>
          <div>
            <h1>AgentPilot for Feishu</h1>
            <p>Agent 主驾驶办公闭环 Demo</p>
          </div>
        </div>
        <WorkspacePanel task={props.task} />
        <CommandBox {...props} />
      </aside>
      <section className="centerPane">
        <TaskTimeline task={props.task} />
        <AgentLogPanel logs={props.task?.logs ?? []} task={props.task} />
      </section>
      <aside className="rightPane">
        <ArtifactPanel artifacts={props.task?.artifacts ?? []} />
      </aside>
    </main>
  );
}
