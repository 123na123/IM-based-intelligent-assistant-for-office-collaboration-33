export type StepStatus = "pending" | "running" | "done" | "failed";

export interface TaskStep {
  step_id: string;
  name: string;
  tool: string;
  status: StepStatus;
  detail?: string;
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
}

export interface AgentLog {
  ts: string;
  message: string;
}

export interface TaskState {
  task_id: string;
  title: string;
  command: string;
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

export async function createDemoTask(command: string): Promise<{ task_id: string; status: string }> {
  const res = await fetch("/api/tasks/demo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ command, use_mock_messages: true })
  });
  if (!res.ok) throw new Error("创建任务失败");
  return res.json();
}

export async function listTasks(): Promise<TaskState[]> {
  const res = await fetch("/api/tasks");
  if (!res.ok) throw new Error("读取任务列表失败");
  return res.json();
}

export async function getTask(taskId: string): Promise<TaskState> {
  const res = await fetch(`/api/tasks/${taskId}`);
  if (!res.ok) throw new Error("读取任务失败");
  return res.json();
}

export async function sendFollowup(taskId: string, command: string): Promise<TaskState> {
  const res = await fetch(`/api/tasks/${taskId}/command`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ command })
  });
  if (!res.ok) throw new Error("发送修改指令失败");
  return res.json();
}
