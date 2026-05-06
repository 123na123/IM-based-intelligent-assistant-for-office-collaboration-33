import { useEffect, useRef, useState } from "react";
import { createDemoTask, getTask, listTasks, sendFollowup, type TaskState } from "./api/client";
import { connectTaskSocket } from "./ws/socket";
import Dashboard from "./pages/Dashboard";
import MobileDashboard from "./pages/MobileDashboard";

const defaultCommand = "请根据最近群聊内容，生成一份面向同学的 Billie Eilish 正式介绍总结文档，并在完成后把成果发送到飞书群。";

function timeValue(value?: string) {
  return value ? new Date(value).getTime() : 0;
}

export default function App() {
  const [task, setTask] = useState<TaskState | null>(null);
  const [busy, setBusy] = useState(false);
  const [isMobile, setIsMobile] = useState(window.innerWidth < 860);
  const taskRef = useRef<TaskState | null>(null);

  useEffect(() => {
    taskRef.current = task;
  }, [task]);

  useEffect(() => {
    const listener = () => setIsMobile(window.innerWidth < 860);
    window.addEventListener("resize", listener);
    return () => window.removeEventListener("resize", listener);
  }, []);

  useEffect(() => {
    let stopped = false;
    async function pullLatestTask() {
      try {
        const tasks = await listTasks();
        if (stopped || tasks.length === 0) return;
        const latest = tasks[0];
        const current = taskRef.current;
        const isNewer = timeValue(latest.updated_at) >= timeValue(current?.updated_at);
        if (!current || (latest.task_id !== current.task_id && isNewer) || (latest.task_id === current.task_id && isNewer)) {
          setTask(latest);
        }
      } catch {
        // The backend may still be starting; the WebSocket path will take over once a task is selected.
      }
    }
    pullLatestTask();
    const timer = window.setInterval(pullLatestTask, 500);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!task?.task_id) return;
    let closedByCleanup = false;
    const socket = connectTaskSocket(
      task.task_id,
      setTask,
      async () => setTask(await getTask(task.task_id))
    );
    socket.onclose = async () => {
      if (closedByCleanup) return;
      try {
        setTask(await getTask(task.task_id));
      } catch {
        // Ignore transient reconnect failures.
      }
    };
    return () => {
      closedByCleanup = true;
      socket.close();
    };
  }, [task?.task_id]);

  async function onStart(command: string) {
    setBusy(true);
    try {
      const created = await createDemoTask(command || defaultCommand);
      setTask(await getTask(created.task_id));
    } finally {
      setBusy(false);
    }
  }

  async function onFollowup(command: string) {
    if (!task) return;
    setBusy(true);
    try {
      setTask(await sendFollowup(task.task_id, command));
    } finally {
      setBusy(false);
    }
  }

  const props = { task, busy, defaultCommand, onStart, onFollowup };
  return isMobile ? <MobileDashboard {...props} /> : <Dashboard {...props} />;
}
