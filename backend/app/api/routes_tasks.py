import asyncio

from fastapi import APIRouter, HTTPException, Query

from app.agent.orchestrator import orchestrator
from app.models.schemas import (
    ArtifactVersion,
    CreateDemoTaskRequest,
    CreateDemoTaskResponse,
    FollowupCommandRequest,
    TaskState,
)
from app.services.task_service import format_task_progress_message, task_progress_payload, task_service

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


async def _run_followup(task_id: str, command: str) -> None:
    try:
        await orchestrator.handle_followup_command(task_id, command)
    except Exception as exc:
        task = task_service.get(task_id)
        if task:
            await task_service.log(task, f"[followup] failed: {exc}")


@router.post("/demo", response_model=CreateDemoTaskResponse)
async def create_demo_task(payload: CreateDemoTaskRequest) -> CreateDemoTaskResponse:
    task = await orchestrator.start_task(payload.command, payload.chat_id, payload.use_mock_messages, payload.recent_messages, user_id=payload.user_id)
    return CreateDemoTaskResponse(task_id=task.task_id, status=task.status)


@router.get("", response_model=list[TaskState])
async def get_tasks() -> list[TaskState]:
    return task_service.list()


@router.get("/by-chat/{chat_id}", response_model=TaskState)
async def get_task_by_chat(chat_id: str) -> TaskState:
    task = task_service.get_active_task_by_chat(chat_id)
    if not task:
        raise HTTPException(status_code=404, detail="active task not found")
    return task


@router.get("/active", response_model=TaskState)
async def get_active_task(chat_id: str = Query(...)) -> TaskState:
    task = task_service.get_active_task_by_chat(chat_id)
    if not task:
        raise HTTPException(status_code=404, detail="active task not found")
    return task


@router.get("/active-waiting", response_model=TaskState)
async def get_active_waiting_task(chat_id: str = Query(...)) -> TaskState:
    task = task_service.get_active_task_by_chat(chat_id)
    if not task or task.status != "waiting_for_user":
        raise HTTPException(status_code=404, detail="waiting task not found")
    return task


@router.get("/latest-progress")
async def get_latest_progress(chat_id: str | None = Query(None), user_id: str | None = Query(None)) -> dict:
    task = task_service.get_latest_progress(chat_id=chat_id, user_id=user_id)
    if not task:
        return {"ok": True, "task": None, "message": "当前没有可查询的任务记录。"}
    return {"ok": True, "task": task_progress_payload(task), "message": format_task_progress_message(task)}


@router.get("/{task_id}", response_model=TaskState)
async def get_task(task_id: str) -> TaskState:
    task = task_service.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task


@router.get("/{task_id}/versions/{artifact_type}", response_model=list[ArtifactVersion])
async def get_artifact_versions(task_id: str, artifact_type: str) -> list[ArtifactVersion]:
    if not task_service.get(task_id):
        raise HTTPException(status_code=404, detail="task not found")
    return task_service.list_artifact_versions(task_id, artifact_type)


@router.post("/{task_id}/command", response_model=TaskState)
async def followup(task_id: str, payload: FollowupCommandRequest) -> TaskState:
    task = task_service.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    await task_service.log(task, f"[followup] queued command: {payload.command[:120]}")
    asyncio.create_task(_run_followup(task_id, payload.command))
    return task


@router.post("/{task_id}/resume", response_model=TaskState)
async def resume(task_id: str, payload: FollowupCommandRequest | None = None) -> TaskState:
    task = await orchestrator.resume_task(task_id, payload.command if payload else "")
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return task
