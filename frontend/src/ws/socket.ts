import type { TaskState } from "../api/client";

export function connectTaskSocket(taskId: string, onTask: (task: TaskState) => void, onArtifact: () => void): WebSocket {
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${protocol}://${window.location.host}/ws/tasks/${taskId}`);
  socket.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.type === "task_update") onTask(message.payload);
    if (message.type === "artifact_created") onArtifact();
  };
  return socket;
}
