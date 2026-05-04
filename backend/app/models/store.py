import json
from datetime import datetime

from sqlmodel import Field, Session, SQLModel, create_engine, select

from app.config import get_settings
from app.models.schemas import TaskState


class TaskRecord(SQLModel, table=True):
    task_id: str = Field(primary_key=True)
    payload: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


engine = create_engine(get_settings().database_url, connect_args={"check_same_thread": False})


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def save_task(task: TaskState) -> TaskState:
    task.updated_at = datetime.utcnow()
    payload = task.model_dump_json()
    with Session(engine) as session:
        record = session.get(TaskRecord, task.task_id)
        if record:
            record.payload = payload
            record.updated_at = task.updated_at
        else:
            record = TaskRecord(task_id=task.task_id, payload=payload, created_at=task.created_at, updated_at=task.updated_at)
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
