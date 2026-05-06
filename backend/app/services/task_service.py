from __future__ import annotations

from datetime import datetime

from app.models.schemas import (
    AgentLog,
    Artifact,
    ArtifactVersion,
    ConversationSession,
    TaskCheckpoint,
    TaskState,
    WorkspaceState,
)
from app.models.store import (
    bind_task_to_session,
    find_latest_workspace_by_chat_id,
    find_latest_task_progress,
    get_active_task_by_chat,
    get_checkpoint,
    get_or_create_session,
    get_task,
    get_workspace,
    list_artifact_versions,
    list_tasks,
    save_artifact_version,
    save_checkpoint,
    save_session,
    save_task,
    save_workspace,
)
from app.integrations.feishu_messenger import send_text_message
from app.services.sync_service import sync_service


class TaskService:
    def create(self, task: TaskState) -> TaskState:
        return save_task(task)

    def get(self, task_id: str) -> TaskState | None:
        return get_task(task_id)

    def list(self) -> list[TaskState]:
        return list_tasks()

    def get_latest_progress(self, chat_id: str | None = None, user_id: str | None = None) -> TaskState | None:
        return find_latest_task_progress(chat_id, user_id)

    async def persist_and_publish(self, task: TaskState, event_type: str = "task_update") -> TaskState:
        save_task(task)
        await sync_service.publish(task.task_id, {"type": event_type, "payload": task.model_dump(mode="json")})
        return task

    async def update_task_progress(
        self,
        task: TaskState,
        stage: str,
        progress: int,
        status: str | None = None,
        artifact_url: str | None = None,
        error_message: str | None = None,
        push_to_feishu: bool = False,
    ) -> TaskState:
        task.current_stage = stage
        task.current_step = stage
        task.progress = max(0, min(100, progress))
        if status:
            task.status = status
        if artifact_url:
            task.artifact_url = artifact_url
            task.context.setdefault("artifact_urls", [])
            if artifact_url not in task.context["artifact_urls"]:
                task.context["artifact_urls"].append(artifact_url)
        if error_message:
            task.error_message = error_message
        await self.persist_and_publish(task)
        if push_to_feishu:
            self.push_progress_to_feishu(task)
        return task

    def push_progress_to_feishu(self, task: TaskState) -> bool:
        return send_text_message(task.chat_id, format_task_progress_message(task, compact=True))

    async def log(self, task: TaskState, message: str) -> None:
        task.logs.append(AgentLog(ts=datetime.now().strftime("%H:%M:%S"), message=message))
        await self.persist_and_publish(task)

    async def add_artifact(self, task: TaskState, artifact: Artifact) -> ArtifactVersion:
        artifact.source_task_id = artifact.source_task_id or task.task_id
        version = save_artifact_version(task, artifact)
        artifact.metadata["version_id"] = version.version_id
        artifact.version = version.version
        existing = [item for item in task.artifacts if item.artifact_type != artifact.artifact_type]
        existing.append(artifact)
        task.artifacts = existing
        if artifact.url:
            task.artifact_url = artifact.url
        self._update_workspace_for_artifact(task, artifact)
        await self.persist_and_publish(task)
        await sync_service.publish(task.task_id, {"type": "artifact_created", "payload": artifact.model_dump(mode="json")})
        return version

    def get_or_create_session(self, chat_id: str) -> ConversationSession:
        return get_or_create_session(chat_id)

    def bind_task_to_session(self, chat_id: str, task_id: str) -> ConversationSession:
        return bind_task_to_session(chat_id, task_id)

    def save_session(self, session: ConversationSession) -> ConversationSession:
        return save_session(session)

    def get_active_task_by_chat(self, chat_id: str) -> TaskState | None:
        return get_active_task_by_chat(chat_id)

    def get_workspace(self, workspace_id: str) -> WorkspaceState | None:
        return get_workspace(workspace_id)

    def save_workspace(self, workspace: WorkspaceState) -> WorkspaceState:
        return save_workspace(workspace)

    def find_latest_workspace_by_chat_id(self, chat_id: str) -> WorkspaceState | None:
        return find_latest_workspace_by_chat_id(chat_id)

    def save_checkpoint(self, task: TaskState, step_id: str | None = None) -> TaskCheckpoint:
        return save_checkpoint(task, step_id)

    def get_checkpoint(self, checkpoint_id: str) -> TaskCheckpoint | None:
        return get_checkpoint(checkpoint_id)

    def list_artifact_versions(self, task_id: str, artifact_type: str) -> list[ArtifactVersion]:
        return list_artifact_versions(task_id, artifact_type)

    def _update_workspace_for_artifact(self, task: TaskState, artifact: Artifact) -> None:
        if not task.workspace_id:
            return
        workspace = get_workspace(task.workspace_id)
        if not workspace:
            return
        if artifact.artifact_id not in workspace.artifact_ids:
            workspace.artifact_ids.append(artifact.artifact_id)
        if artifact.artifact_type == "doc":
            workspace.current_doc_artifact_id = artifact.artifact_id
            workspace.memory["doc_markdown"] = artifact.content or artifact.preview
        elif artifact.artifact_type == "slides":
            workspace.current_slide_artifact_id = artifact.artifact_id
            workspace.memory["slides"] = artifact.metadata.get("slides") or artifact.editable_state
        elif artifact.artifact_type == "whiteboard":
            workspace.current_whiteboard_artifact_id = artifact.artifact_id
        workspace.memory.setdefault("artifact_urls", [])
        if artifact.url and artifact.url not in workspace.memory["artifact_urls"]:
            workspace.memory["artifact_urls"].append(artifact.url)
        save_workspace(workspace)


task_service = TaskService()


def task_progress_payload(task: TaskState) -> dict:
    artifact_url = task.artifact_url or _latest_artifact_url(task)
    return {
        "task_id": task.task_id,
        "title": task.title,
        "status": task.status,
        "current_stage": task.current_stage or task.current_step or _estimate_stage(task),
        "progress": _estimate_progress(task),
        "artifact_url": artifact_url,
        "error_message": task.error_message or _latest_error(task),
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def format_task_progress_message(task: TaskState, compact: bool = False) -> str:
    payload = task_progress_payload(task)
    status_labels = {
        "created": "已创建",
        "running": "运行中",
        "completed": "已完成",
        "failed": "失败",
        "waiting_for_user": "等待补充",
    }
    parts = [
        "【任务进度】",
        f"任务：{payload['title']}",
        f"状态：{status_labels.get(str(payload['status']), payload['status'])}",
        f"当前阶段：{payload['current_stage'] or '暂无'}",
        f"进度：{payload['progress']}%",
    ]
    if payload["artifact_url"]:
        parts.append(f"产物链接：{payload['artifact_url']}")
    elif not compact:
        parts.append("产物链接：暂无")
    if payload["status"] == "failed" and payload["error_message"]:
        parts.append(f"失败原因：{payload['error_message']}")
    # lark-cli --text may truncate multiline args on some local versions, so keep IM replies single-line.
    return " | ".join(parts)


def _estimate_progress(task: TaskState) -> int:
    if task.progress:
        return task.progress
    if not task.steps:
        return 100 if task.status == "completed" else 0
    done = len([step for step in task.steps if step.status == "done"])
    return int(done / len(task.steps) * 100)


def _estimate_stage(task: TaskState) -> str:
    running = next((step.name for step in task.steps if step.status == "running"), "")
    if running:
        return running
    if task.status == "completed":
        return "成果已生成"
    if task.status == "failed":
        failed = next((step.name for step in task.steps if step.status == "failed"), "")
        return failed or "任务失败"
    return task.current_step


def _latest_artifact_url(task: TaskState) -> str | None:
    artifacts = [artifact for artifact in task.artifacts if artifact.url]
    if not artifacts:
        urls = task.context.get("artifact_urls") if isinstance(task.context, dict) else None
        return urls[-1] if isinstance(urls, list) and urls else None
    latest = max(artifacts, key=lambda artifact: (artifact.version, artifact.title))
    return latest.url


def _latest_error(task: TaskState) -> str | None:
    failed_steps = [step.detail for step in task.steps if step.status == "failed" and step.detail]
    if failed_steps:
        return failed_steps[-1]
    for log in reversed(task.logs):
        if "failed" in log.message.lower() or "失败" in log.message:
            return log.message[-300:]
    return None
