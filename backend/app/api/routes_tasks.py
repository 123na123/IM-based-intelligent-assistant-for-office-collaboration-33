from fastapi import APIRouter, HTTPException

from app.agent.orchestrator import orchestrator
from app.models.schemas import CreateDemoTaskRequest, CreateDemoTaskResponse, FollowupCommandRequest, TaskState
from app.services.task_service import task_service

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.post("/demo", response_model=CreateDemoTaskResponse)
async def create_demo_task(payload: CreateDemoTaskRequest) -> CreateDemoTaskResponse:
    task = await orchestrator.start_task(payload.command, payload.chat_id, payload.use_mock_messages, payload.recent_messages)
    return CreateDemoTaskResponse(task_id=task.task_id, status=task.status)


@router.get("", response_model=list[TaskState])
async def get_tasks() -> list[TaskState]:
    return task_service.list()


@router.get("/{task_id}", response_model=TaskState)
async def get_task(task_id: str) -> TaskState:
    task = task_service.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task


@router.post("/{task_id}/command", response_model=TaskState)
async def followup(task_id: str, payload: FollowupCommandRequest) -> TaskState:
    task = await orchestrator.handle_followup_command(task_id, payload.command)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task
