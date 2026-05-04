from datetime import datetime

from app.models.schemas import AgentLog, Artifact, TaskState
from app.models.store import get_task, list_tasks, save_task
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

    async def add_artifact(self, task: TaskState, artifact: Artifact) -> None:
        existing = [item for item in task.artifacts if item.artifact_type != artifact.artifact_type]
        existing.append(artifact)
        task.artifacts = existing
        await self.persist_and_publish(task)
        await sync_service.publish(task.task_id, {"type": "artifact_created", "payload": artifact.model_dump(mode="json")})


task_service = TaskService()
