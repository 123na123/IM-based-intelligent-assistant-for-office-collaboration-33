import asyncio

from fastapi import APIRouter
from pydantic import BaseModel

from app.agent.orchestrator import orchestrator
from app.services.task_service import task_service

router = APIRouter(prefix="/api/lark/events", tags=["lark-events"])


class LarkEventPayload(BaseModel):
    event_type: str
    chat_id: str | None = None
    message_id: str | None = None
    text: str = ""


@router.post("")
async def receive_lark_event(payload: LarkEventPayload) -> dict:
    if payload.event_type != "im.message.receive_v1" or not payload.text:
        return {"ok": True, "ignored": True}
    if not payload.chat_id:
        task = await orchestrator.start_task(payload.text, None, use_mock_messages=False, trigger_source="im")
        return {"ok": True, "action": "created new task", "task_id": task.task_id}

    active = task_service.get_active_task_by_chat(payload.chat_id)
    if active and active.status == "waiting_for_user":
        task = await orchestrator.resume_task(active.task_id, payload.text)
        return {"ok": True, "action": "resumed waiting task", "task_id": task.task_id if task else active.task_id}
    if active and _is_followup(payload.text):
        asyncio.create_task(orchestrator.handle_followup_command(active.task_id, payload.text))
        return {"ok": True, "action": "followed up existing task", "task_id": active.task_id}
    task = await orchestrator.start_task(payload.text, payload.chat_id, use_mock_messages=False, trigger_source="im")
    return {"ok": True, "action": "created new task", "task_id": task.task_id}


def _is_followup(text: str) -> bool:
    lowered = text.lower()
    keywords = [
        "进度",
        "怎么样",
        "改",
        "修改",
        "正式",
        "润色",
        "ppt",
        "slide",
        "补一页",
        "发到群",
        "发送",
        "deliver",
        "补充",
        "继续",
    ]
    return any(keyword in lowered for keyword in keywords)


def _is_followup(text: str) -> bool:
    lowered = text.lower()
    keywords = [
        "\u8fdb\u5ea6",
        "\u600e\u4e48\u6837",
        "\u6539",
        "\u4fee\u6539",
        "\u6b63\u5f0f",
        "\u6da6\u8272",
        "ppt",
        "slide",
        "\u5e7b\u706f\u7247",
        "\u8865\u4e00\u9875",
        "\u53d1\u5230\u7fa4",
        "\u53d1\u7fa4",
        "\u53d1\u9001",
        "deliver",
        "\u8865\u5145",
        "\u7ee7\u7eed",
    ]
    return any(keyword in lowered for keyword in keywords)
