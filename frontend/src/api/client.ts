export type StepStatus = "pending" | "running" | "done" | "failed";

export interface TaskStep {
  step_id: string;
  name: string;
  tool: string;
  status: StepStatus;
  detail?: string;
  scene_id?: string | null;
  scene_name?: string | null;
  metadata?: Record<string, unknown>;
}

export interface Artifact {
  artifact_id: string;
  artifact_type: string;
  title: string;
  url: string;
  preview: string;
  content?: string;
  metadata?: Record<string, unknown>;
  version: number;
  parent_artifact_id?: string | null;
  source_task_id?: string | null;
  source_step_id?: string | null;
  editable_state?: Record<string, unknown>;
}

export interface AgentLog {
  ts: string;
  message: string;
}

export interface TaskState {
  task_id: string;
  title: string;
  command: string;
  chat_id?: string | null;
  workspace_id?: string | null;
  parent_task_id?: string | null;
  trigger_source?: string;
  latest_checkpoint_id?: string | null;
  status: string;
  progress: number;
  current_step: string;
  intent: string;
  steps: TaskStep[];
  artifacts: Artifact[];
  logs: AgentLog[];
  context?: Record<string, unknown>;
  created_at?: string;
  updated_at?: string;
}

export interface ArtifactVersion {
  version_id: string;
  artifact_id: string;
  task_id: string;
  workspace_id?: string | null;
  artifact_type: string;
  title: string;
  content: string | Record<string, unknown>;
  metadata: Record<string, unknown>;
  version: number;
  parent_version_id?: string | null;
  created_at?: string;
}

export async function createDemoTask(command: string): Promise<{ task_id: string; status: string }> {
  const res = await fetch("/api/tasks/demo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ command, use_mock_messages: true })
  });
  if (!res.ok) throw new Error("Failed to create task");
  return res.json();
}

export async function listTasks(): Promise<TaskState[]> {
  const res = await fetch("/api/tasks");
  if (!res.ok) throw new Error("Failed to load tasks");
  return res.json();
}

export async function getTask(taskId: string): Promise<TaskState> {
  const res = await fetch(`/api/tasks/${taskId}`);
  if (!res.ok) throw new Error("Failed to load task");
  return res.json();
}

export async function listArtifactVersions(taskId: string, artifactType: string): Promise<ArtifactVersion[]> {
  const res = await fetch(`/api/tasks/${taskId}/versions/${artifactType}`);
  if (!res.ok) throw new Error("Failed to load artifact versions");
  return res.json();
}

export async function sendFollowup(taskId: string, command: string): Promise<TaskState> {
  const res = await fetch(`/api/tasks/${taskId}/command`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ command })
  });
  if (!res.ok) throw new Error("Failed to send follow-up command");
  return res.json();
}
