import type { TaskState } from "../api/client";
import CommandBox from "../components/CommandBox";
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
      <div className="mobileHeader">
        <h1>AgentPilot</h1>
        <span>{props.task?.status ?? "ready"}</span>
      </div>
      <WorkspacePanel task={props.task} />
      <CommandBox {...props} />
      <TaskTimeline task={props.task} />
      <ArtifactPanel artifacts={props.task?.artifacts ?? []} />
      <AgentLogPanel logs={props.task?.logs ?? []} task={props.task} />
    </main>
  );
}
