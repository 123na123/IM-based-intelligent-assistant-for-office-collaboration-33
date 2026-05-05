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


def _is_new_task(text: str) -> bool:
    lowered = text.lower()
    create_verbs = [
        "\u751f\u6210",
        "\u5236\u4f5c",
        "\u521b\u5efa",
        "\u65b0\u5efa",
        "\u8bf7\u6839\u636e",
        "\u5e2e\u6211\u751f\u6210",
        "\u5e2e\u6211\u505a",
        "create",
        "generate",
        "make",
    ]
    output_words = [
        "\u6587\u6863",
        "\u603b\u7ed3",
        "\u62a5\u544a",
        "ppt",
        "slide",
        "\u5e7b\u706f\u7247",
        "\u767d\u677f",
        "\u6d41\u7a0b\u56fe",
    ]
    followup_refs = [
        "\u521a\u624d",
        "\u4e0a\u4e00\u4e2a",
        "\u5df2\u6709",
        "\u73b0\u6709",
        "\u8fd9\u4e2a",
        "\u5b83",
        "\u7ee7\u7eed",
        "\u518d",
    ]
    if any(ref in lowered for ref in followup_refs) and not any(verb in lowered for verb in create_verbs):
        return False
    return any(verb in lowered for verb in create_verbs) and any(word in lowered for word in output_words)


def _is_followup(text: str) -> bool:
    lowered = text.lower()
    if _is_new_task(text):
        return False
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
