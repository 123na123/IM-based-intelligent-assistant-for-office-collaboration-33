from fastapi import APIRouter
from pydantic import BaseModel

from app.agent.orchestrator import orchestrator

router = APIRouter(prefix="/api/lark/events", tags=["lark-events"])


class LarkEventPayload(BaseModel):
    event_type: str
    chat_id: str | None = None
    message_id: str | None = None
    text: str = ""


@router.post("")
async def receive_lark_event(payload: LarkEventPayload) -> dict:
    if payload.event_type == "im.message.receive_v1" and payload.text:
        task = await orchestrator.start_task(payload.text, payload.chat_id, use_mock_messages=False)
        return {"ok": True, "task_id": task.task_id}
    return {"ok": True, "ignored": True}
