import json
import uuid
from datetime import datetime

from sqlalchemy import text
from sqlmodel import Field, Session, SQLModel, create_engine, select

from app.config import get_settings
from app.models.schemas import (
    Artifact,
    ArtifactVersion,
    ConversationSession,
    TaskCheckpoint,
    TaskState,
    WorkspaceState,
)


class TaskRecord(SQLModel, table=True):
    task_id: str = Field(primary_key=True)
    payload: str
    chat_id: str | None = Field(default=None, index=True)
    workspace_id: str | None = Field(default=None, index=True)
    status: str = Field(default="created", index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class ConversationSessionRecord(SQLModel, table=True):
    session_id: str = Field(primary_key=True)
    chat_id: str = Field(index=True)
    payload: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class WorkspaceRecord(SQLModel, table=True):
    workspace_id: str = Field(primary_key=True)
    chat_id: str | None = Field(default=None, index=True)
    active_task_id: str | None = Field(default=None, index=True)
    payload: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class TaskCheckpointRecord(SQLModel, table=True):
    checkpoint_id: str = Field(primary_key=True)
    task_id: str = Field(index=True)
    step_id: str | None = Field(default=None, index=True)
    payload: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ArtifactVersionRecord(SQLModel, table=True):
    version_id: str = Field(primary_key=True)
    artifact_id: str = Field(index=True)
    task_id: str = Field(index=True)
    workspace_id: str | None = Field(default=None, index=True)
    artifact_type: str = Field(index=True)
    version: int = Field(index=True)
    parent_version_id: str | None = None
    payload: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


engine = create_engine(get_settings().database_url, connect_args={"check_same_thread": False})


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    _ensure_task_record_columns()


def _ensure_task_record_columns() -> None:
    with engine.begin() as connection:
        columns = {row[1] for row in connection.execute(text("PRAGMA table_info(taskrecord)")).fetchall()}
        additions = {
            "chat_id": "ALTER TABLE taskrecord ADD COLUMN chat_id VARCHAR",
            "workspace_id": "ALTER TABLE taskrecord ADD COLUMN workspace_id VARCHAR",
            "status": "ALTER TABLE taskrecord ADD COLUMN status VARCHAR DEFAULT 'created'",
        }
        for column, statement in additions.items():
            if column not in columns:
                connection.execute(text(statement))


def save_task(task: TaskState) -> TaskState:
    task.updated_at = datetime.utcnow()
    payload = task.model_dump_json()
    with Session(engine) as session:
        record = session.get(TaskRecord, task.task_id)
        if record:
            record.payload = payload
            record.chat_id = task.chat_id
            record.workspace_id = task.workspace_id
            record.status = task.status
            record.updated_at = task.updated_at
        else:
            record = TaskRecord(
                task_id=task.task_id,
                payload=payload,
                chat_id=task.chat_id,
                workspace_id=task.workspace_id,
                status=task.status,
                created_at=task.created_at,
                updated_at=task.updated_at,
            )
            session.add(record)
        session.commit()
    return task


def get_task(task_id: str) -> TaskState | None:
    with Session(engine) as session:
        record = session.get(TaskRecord, task_id)
        if not record:
            return None
        return TaskState.model_validate(json.loads(record.payload))


def list_tasks() -> list[TaskState]:
    with Session(engine) as session:
        records = session.exec(select(TaskRecord).order_by(TaskRecord.updated_at.desc())).all()
        return [TaskState.model_validate(json.loads(item.payload)) for item in records]


def find_latest_task_progress(chat_id: str | None = None, user_id: str | None = None) -> TaskState | None:
    tasks = list_tasks()
    if chat_id:
        tasks = [task for task in tasks if task.chat_id == chat_id]
    if user_id:
        user_matches = [task for task in tasks if task.user_id == user_id]
        if user_matches:
            tasks = user_matches
    unfinished = [task for task in tasks if task.status not in {"completed", "failed"}]
    return (unfinished or tasks or [None])[0]


def get_or_create_session(chat_id: str) -> ConversationSession:
    now = datetime.utcnow()
    with Session(engine) as session:
        record = session.exec(select(ConversationSessionRecord).where(ConversationSessionRecord.chat_id == chat_id)).first()
        if record:
            session_state = ConversationSession.model_validate(json.loads(record.payload))
            session_state.updated_at = now
            record.payload = session_state.model_dump_json()
            record.updated_at = now
            session.add(record)
            session.commit()
            return session_state
        session_state = ConversationSession(session_id=uuid.uuid4().hex, chat_id=chat_id, created_at=now, updated_at=now)
        record = ConversationSessionRecord(
            session_id=session_state.session_id,
            chat_id=chat_id,
            payload=session_state.model_dump_json(),
            created_at=now,
            updated_at=now,
        )
        session.add(record)
        session.commit()
        return session_state


def save_session(session_state: ConversationSession) -> ConversationSession:
    session_state.updated_at = datetime.utcnow()
    with Session(engine) as session:
        record = session.get(ConversationSessionRecord, session_state.session_id)
        if record:
            record.chat_id = session_state.chat_id
            record.payload = session_state.model_dump_json()
            record.updated_at = session_state.updated_at
        else:
            record = ConversationSessionRecord(
                session_id=session_state.session_id,
                chat_id=session_state.chat_id,
                payload=session_state.model_dump_json(),
                created_at=session_state.created_at,
                updated_at=session_state.updated_at,
            )
            session.add(record)
        session.commit()
    return session_state


def bind_task_to_session(chat_id: str, task_id: str) -> ConversationSession:
    session_state = get_or_create_session(chat_id)
    session_state.active_task_id = task_id
    session_state.status = "active"
    return save_session(session_state)


def get_active_task_by_chat(chat_id: str) -> TaskState | None:
    session_state = get_or_create_session(chat_id)
    if session_state.active_task_id:
        task = get_task(session_state.active_task_id)
        if task:
            return task
    with Session(engine) as session:
        record = session.exec(
            select(TaskRecord)
            .where(TaskRecord.chat_id == chat_id)
            .order_by(TaskRecord.updated_at.desc())
        ).first()
        if not record:
            return None
        return TaskState.model_validate(json.loads(record.payload))


def save_workspace(workspace: WorkspaceState) -> WorkspaceState:
    workspace.updated_at = datetime.utcnow()
    with Session(engine) as session:
        record = session.get(WorkspaceRecord, workspace.workspace_id)
        if record:
            record.chat_id = workspace.chat_id
            record.active_task_id = workspace.active_task_id
            record.payload = workspace.model_dump_json()
            record.updated_at = workspace.updated_at
        else:
            record = WorkspaceRecord(
                workspace_id=workspace.workspace_id,
                chat_id=workspace.chat_id,
                active_task_id=workspace.active_task_id,
                payload=workspace.model_dump_json(),
                created_at=workspace.created_at,
                updated_at=workspace.updated_at,
            )
            session.add(record)
        session.commit()
    return workspace


def get_workspace(workspace_id: str) -> WorkspaceState | None:
    with Session(engine) as session:
        record = session.get(WorkspaceRecord, workspace_id)
        if not record:
            return None
        return WorkspaceState.model_validate(json.loads(record.payload))


def find_latest_workspace_by_chat_id(chat_id: str) -> WorkspaceState | None:
    with Session(engine) as session:
        record = session.exec(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.chat_id == chat_id)
            .order_by(WorkspaceRecord.updated_at.desc())
        ).first()
        if not record:
            return None
        return WorkspaceState.model_validate(json.loads(record.payload))


def save_checkpoint(task: TaskState, step_id: str | None = None) -> TaskCheckpoint:
    checkpoint = TaskCheckpoint(
        checkpoint_id=uuid.uuid4().hex,
        task_id=task.task_id,
        step_id=step_id,
        snapshot_json=task.model_dump(mode="json"),
    )
    task.latest_checkpoint_id = checkpoint.checkpoint_id
    with Session(engine) as session:
        record = TaskCheckpointRecord(
            checkpoint_id=checkpoint.checkpoint_id,
            task_id=task.task_id,
            step_id=step_id,
            payload=checkpoint.model_dump_json(),
            created_at=checkpoint.created_at,
        )
        session.add(record)
        session.commit()
    save_task(task)
    return checkpoint


def get_checkpoint(checkpoint_id: str) -> TaskCheckpoint | None:
    with Session(engine) as session:
        record = session.get(TaskCheckpointRecord, checkpoint_id)
        if not record:
            return None
        return TaskCheckpoint.model_validate(json.loads(record.payload))


def save_artifact_version(task: TaskState, artifact: Artifact) -> ArtifactVersion:
    existing = list_artifact_versions(task.task_id, artifact.artifact_type)
    latest_for_artifact = [item for item in existing if item.artifact_id == artifact.artifact_id]
    parent = latest_for_artifact[-1] if latest_for_artifact else (existing[-1] if existing else None)
    version = (parent.version + 1) if parent else 1
    artifact.version = version
    artifact.source_task_id = artifact.source_task_id or task.task_id
    content = _artifact_version_content(artifact)
    artifact_version = ArtifactVersion(
        version_id=uuid.uuid4().hex,
        artifact_id=artifact.artifact_id,
        task_id=task.task_id,
        workspace_id=task.workspace_id,
        artifact_type=artifact.artifact_type,
        title=artifact.title,
        content=content,
        metadata=artifact.metadata,
        version=version,
        parent_version_id=parent.version_id if parent else None,
    )
    with Session(engine) as session:
        record = ArtifactVersionRecord(
            version_id=artifact_version.version_id,
            artifact_id=artifact_version.artifact_id,
            task_id=artifact_version.task_id,
            workspace_id=artifact_version.workspace_id,
            artifact_type=artifact_version.artifact_type,
            version=artifact_version.version,
            parent_version_id=artifact_version.parent_version_id,
            payload=artifact_version.model_dump_json(),
            created_at=artifact_version.created_at,
        )
        session.add(record)
        session.commit()
    return artifact_version


def list_artifact_versions(task_id: str, artifact_type: str) -> list[ArtifactVersion]:
    with Session(engine) as session:
        records = session.exec(
            select(ArtifactVersionRecord)
            .where(ArtifactVersionRecord.task_id == task_id)
            .where(ArtifactVersionRecord.artifact_type == artifact_type)
            .order_by(ArtifactVersionRecord.version)
        ).all()
        return [ArtifactVersion.model_validate(json.loads(item.payload)) for item in records]


def _artifact_version_content(artifact: Artifact) -> str | dict:
    if artifact.artifact_type == "slides":
        slides = artifact.metadata.get("slides")
        if isinstance(slides, dict):
            return slides
    return artifact.content or artifact.preview or artifact.url
