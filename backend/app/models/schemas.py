from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


TaskStatus = Literal["created", "running", "completed", "failed"]
StepStatus = Literal["pending", "running", "done", "failed"]


class Artifact(BaseModel):
    artifact_id: str
    artifact_type: str
    title: str
    url: str
    preview: str = ""
    content: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskStep(BaseModel):
    step_id: str
    name: str
    tool: str
    status: StepStatus = "pending"
    detail: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentLog(BaseModel):
    ts: str
    message: str


class TaskPlan(BaseModel):
    goal: str
    intent: str
    need_clarification: bool = False
    clarification_question: str = ""
    steps: list[TaskStep]


class TaskState(BaseModel):
    task_id: str
    title: str
    command: str
    chat_id: str | None = None
    status: TaskStatus = "created"
    progress: int = 0
    current_step: str = ""
    intent: str = ""
    steps: list[TaskStep] = Field(default_factory=list)
    artifacts: list[Artifact] = Field(default_factory=list)
    logs: list[AgentLog] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class CreateDemoTaskRequest(BaseModel):
    command: str
    chat_id: str | None = None
    use_mock_messages: bool = True
    recent_messages: list[dict[str, Any]] = Field(default_factory=list)


class CreateDemoTaskResponse(BaseModel):
    task_id: str
    status: str


class FollowupCommandRequest(BaseModel):
    command: str
