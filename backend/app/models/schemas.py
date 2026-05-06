from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


TaskStatus = Literal["created", "running", "completed", "failed", "waiting_for_user"]
StepStatus = Literal["pending", "running", "done", "failed"]
TriggerSource = Literal["web", "im", "followup"]
MessageRole = Literal["user", "bot", "system"]
MessageSource = Literal["event_cache", "lark_cli", "synthetic"]
SlideType = Literal["cover", "agenda", "problem", "solution", "architecture", "timeline", "comparison", "summary", "qa"]


class Artifact(BaseModel):
    artifact_id: str
    artifact_type: str
    title: str
    url: str
    preview: str = ""
    content: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    version: int = 1
    parent_artifact_id: str | None = None
    source_task_id: str | None = None
    source_step_id: str | None = None
    editable_state: dict[str, Any] = Field(default_factory=dict)


class NormalizedMessage(BaseModel):
    message_id: str
    chat_id: str
    sender_id: str | None = None
    sender_name: str | None = None
    role: MessageRole = "user"
    text: str
    created_at: datetime | None = None
    mentions: list[str] = Field(default_factory=list)
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    message_type: str = "text"
    source: MessageSource = "synthetic"


class SlidePage(BaseModel):
    page: int
    title: str
    slide_type: SlideType = "solution"
    bullets: list[str] = Field(default_factory=list)
    speaker_notes: str | None = None
    visual_hint: str | None = None
    diagram_code: str | None = None


class SlideDeck(BaseModel):
    title: str
    audience: str | None = None
    duration_minutes: int | None = None
    theme: str = "clean"
    pages: list[SlidePage] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TaskStep(BaseModel):
    step_id: str
    name: str
    tool: str
    status: StepStatus = "pending"
    detail: str = ""
    scene_id: str | None = None
    scene_name: str | None = None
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
    scenes: list[str] = Field(default_factory=list)
    plan_mode: Literal["template", "scene_runtime", "fallback"] = "template"


class TaskState(BaseModel):
    task_id: str
    title: str
    command: str
    chat_id: str | None = None
    user_id: str | None = None
    workspace_id: str | None = None
    parent_task_id: str | None = None
    trigger_source: TriggerSource = "web"
    latest_checkpoint_id: str | None = None
    status: TaskStatus = "created"
    progress: int = 0
    current_step: str = ""
    current_stage: str = ""
    artifact_url: str | None = None
    error_message: str | None = None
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
    user_id: str | None = None
    use_mock_messages: bool = True
    recent_messages: list[dict[str, Any]] = Field(default_factory=list)


class CreateDemoTaskResponse(BaseModel):
    task_id: str
    status: str


class FollowupCommandRequest(BaseModel):
    command: str


class ConversationSession(BaseModel):
    session_id: str
    chat_id: str
    workspace_id: str | None = None
    active_task_id: str | None = None
    status: str = "active"
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class WorkspaceState(BaseModel):
    workspace_id: str
    chat_id: str | None = None
    title: str
    active_task_id: str | None = None
    task_ids: list[str] = Field(default_factory=list)
    artifact_ids: list[str] = Field(default_factory=list)
    current_doc_artifact_id: str | None = None
    current_slide_artifact_id: str | None = None
    current_whiteboard_artifact_id: str | None = None
    memory: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class TaskCheckpoint(BaseModel):
    checkpoint_id: str
    task_id: str
    step_id: str | None = None
    snapshot_json: dict[str, Any]
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ArtifactVersion(BaseModel):
    version_id: str
    artifact_id: str
    task_id: str
    workspace_id: str | None = None
    artifact_type: str
    title: str
    content: str | dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)
    version: int
    parent_version_id: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
