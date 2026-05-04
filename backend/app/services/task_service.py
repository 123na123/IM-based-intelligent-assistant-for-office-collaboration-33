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
from app.services.sync_service import sync_service


class TaskService:
    def create(self, task: TaskState) -> TaskState:
        return save_task(task)

    def get(self, task_id: str) -> TaskState | None:
        return get_task(task_id)

    def list(self) -> list[TaskState]:
        return list_tasks()

    async def persist_and_publish(self, task: TaskState, event_type: str = "task_update") -> TaskState:
        save_task(task)
        await sync_service.publish(task.task_id, {"type": event_type, "payload": task.model_dump(mode="json")})
        return task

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
