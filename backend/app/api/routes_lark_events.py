import asyncio

from fastapi import APIRouter
from pydantic import BaseModel

from app.agent.orchestrator import orchestrator
from app.integrations.feishu_messenger import send_text_message
from app.services.task_service import format_task_progress_message, task_service

router = APIRouter(prefix="/api/lark/events", tags=["lark-events"])


async def _run_followup(task_id: str, command: str) -> None:
    try:
        await orchestrator.handle_followup_command(task_id, command)
    except Exception as exc:
        task = task_service.get(task_id)
        if task:
            await task_service.log(task, f"[followup] failed: {exc}")


class LarkEventPayload(BaseModel):
    event_type: str
    chat_id: str | None = None
    user_id: str | None = None
    message_id: str | None = None
    text: str = ""
    recent_messages: list[dict] = []


@router.post("")
async def receive_lark_event(payload: LarkEventPayload) -> dict:
    if payload.event_type != "im.message.receive_v1" or not payload.text:
        return {"ok": True, "ignored": True}
    if _is_progress_query(payload.text):
        task = task_service.get_latest_progress(payload.chat_id, payload.user_id)
        if not task:
            reply = "当前没有可查询的任务记录。你可以先发送生成文档、生成PPT等指令创建一个任务。"
        else:
            reply = format_task_progress_message(task)
        if payload.chat_id:
            send_text_message(payload.chat_id, reply)
        return {"ok": True, "action": "progress queried", "message": reply, "task_id": task.task_id if task else None}
    if not payload.chat_id:
        route = await orchestrator.intent_router.route(payload.text, payload.recent_messages, {})
        if not _should_create_from_intent(route):
            return {"ok": True, "action": "ignored", "reason": "llm_no_task", "intent": route.intent, "followup_mode": route.followup_mode}
        task = await orchestrator.start_task(payload.text, None, use_mock_messages=False, recent_messages=payload.recent_messages, trigger_source="im", user_id=payload.user_id)
        return {"ok": True, "action": "created new task", "task_id": task.task_id}

    active = task_service.get_active_task_by_chat(payload.chat_id)
    if active and active.status == "waiting_for_user":
        task = await orchestrator.resume_task(active.task_id, payload.text)
        return {"ok": True, "action": "resumed waiting task", "task_id": task.task_id if task else active.task_id}

    if not active:
        task = await orchestrator.start_task(
            payload.text,
            payload.chat_id,
            use_mock_messages=False,
            recent_messages=payload.recent_messages,
            trigger_source="im",
            user_id=payload.user_id,
        )
        return {"ok": True, "action": "created new task", "task_id": task.task_id, "route": "new_chat"}

    if _is_existing_artifact_reference(payload.text):
        target_task = _resolve_followup_task(payload.text, payload.chat_id, active)
        await task_service.log(target_task, f"[followup] queued command: {payload.text[:120]}")
        asyncio.create_task(_run_followup(target_task.task_id, payload.text))
        return {
            "ok": True,
            "action": "followed up existing task",
            "task_id": target_task.task_id,
            "intent": "existing_artifact_reference",
            "followup_mode": "followup",
            "route": "previous_task_reference" if target_task.task_id != active.task_id else "existing_artifact_reference",
        }

    route_context = _route_context(active)
    route = await orchestrator.intent_router.route(payload.text, payload.recent_messages, route_context)
    if route.intent == "query_progress" or route.followup_mode == "progress":
        task = task_service.get_latest_progress(payload.chat_id, payload.user_id)
        reply = format_task_progress_message(task) if task else "当前没有可查询的任务记录。你可以先发送生成文档、生成PPT等指令创建一个任务。"
        send_text_message(payload.chat_id, reply)
        return {"ok": True, "action": "progress queried", "message": reply, "task_id": task.task_id if task else None}

    if active and route.followup_mode == "followup":
        await task_service.log(active, f"[followup] queued command: {payload.text[:120]}")
        asyncio.create_task(_run_followup(active.task_id, payload.text))
        return {"ok": True, "action": "followed up existing task", "task_id": active.task_id, "intent": route.intent, "followup_mode": route.followup_mode}

    if not _should_create_from_intent(route):
        return {"ok": True, "action": "ignored", "reason": "llm_no_task", "intent": route.intent, "followup_mode": route.followup_mode}

    task = await orchestrator.start_task(payload.text, payload.chat_id, use_mock_messages=False, recent_messages=payload.recent_messages, trigger_source="im", user_id=payload.user_id)
    return {"ok": True, "action": "created new task", "task_id": task.task_id}


def _route_context(active) -> dict:
    if not active:
        return {}
    return {
        "active_task_id": active.task_id,
        "active_task_status": active.status,
        "active_task_title": active.title,
        "active_task_intent": active.intent,
        "current_artifacts": [
            {"type": artifact.artifact_type, "title": artifact.title, "version": artifact.version, "url": artifact.url}
            for artifact in active.artifacts
        ],
        **(active.context or {}),
    }


def _should_create_from_intent(route) -> bool:
    if route.followup_mode in {"followup", "progress", "confirmation"}:
        return False
    if route.needs_clarification or route.need_clarification or route.intent == "clarify":
        return False
    return bool(route.requested_outputs or route.intent in {"summarize_chat", "generate_doc", "generate_slides", "generate_doc_and_slides", "multi_step_office_task"})


def _resolve_followup_task(text: str, chat_id: str, active):
    if not _is_previous_task_reference(text):
        return active
    tasks = [task for task in task_service.list() if task.chat_id == chat_id and task.task_id != active.task_id]
    if not tasks:
        return active
    return sorted(tasks, key=lambda task: task.updated_at, reverse=True)[0]


def _is_previous_task_reference(text: str) -> bool:
    lowered = text.lower()
    keywords = [
        "\u4e0a\u4e00\u4e2a\u4efb\u52a1",
        "\u4e0a\u4e00\u4e2a\u6587\u6863",
        "\u4e0a\u4e00\u4efd\u6587\u6863",
        "\u524d\u4e00\u4e2a\u4efb\u52a1",
        "\u524d\u4e00\u4efd\u6587\u6863",
        "\u4e4b\u524d\u90a3\u4e2a\u4efb\u52a1",
        "\u4e4b\u524d\u90a3\u4e2a\u6587\u6863",
        "\u4e4b\u524d\u7684\u4efb\u52a1",
        "\u4e4b\u524d\u7684\u6587\u6863",
        "\u65e7\u4efb\u52a1",
        "\u65e7\u6587\u6863",
    ]
    return any(keyword in lowered for keyword in keywords)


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


def _is_progress_query(text: str) -> bool:
    lowered = text.lower().strip()
    keywords = [
        "\u67e5\u770b\u8fdb\u5ea6",
        "\u67e5\u8be2\u8fdb\u5ea6",
        "\u4efb\u52a1\u8fdb\u5ea6",
        "\u5f53\u524d\u8fdb\u5c55",
        "\u73b0\u5728\u505a\u5230\u54ea\u4e86",
        "\u8fd9\u4e2a\u4efb\u52a1\u600e\u4e48\u6837\u4e86",
        "\u8fdb\u5ea6",
        "progress",
    ]
    return any(keyword in lowered for keyword in keywords)


def _is_new_task(text: str) -> bool:
    lowered = text.lower()
    if _is_existing_artifact_reference(text):
        return False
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
    if _is_existing_artifact_reference(text):
        return True
    if _is_new_task(text):
        return False
    keywords = [
        "\u8fdb\u5ea6",
        "\u600e\u4e48\u6837",
        "\u5220\u9664",
        "\u5220\u6389",
        "\u79fb\u9664",
        "\u53bb\u6389",
        "\u6dfb\u52a0",
        "\u65b0\u589e",
        "\u52a0\u4e0a",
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


def _is_existing_artifact_reference(text: str) -> bool:
    lowered = text.lower()
    reference_words = [
        "\u5f53\u524d",
        "\u521a\u624d",
        "\u5148\u524d",
        "\u4e4b\u524d",
        "\u4e0a\u4e00\u4e2a",
        "\u4e0a\u4e00\u4efd",
        "\u4e0a\u9762",
        "\u524d\u4e00\u4e2a",
        "\u524d\u4e00\u4efd",
        "\u524d\u9762",
        "\u65e7",
        "\u5df2\u6709",
        "\u73b0\u6709",
        "\u8fd9\u4e2a",
        "\u8fd9\u4efd",
        "\u8fd9\u7bc7",
        "\u8be5",
        "\u5b83",
        "\u521a\u751f\u6210",
        "\u521a\u624d\u751f\u6210",
    ]
    artifact_words = [
        "\u6587\u6863",
        "doc",
        "ppt",
        "slide",
        "\u5e7b\u706f\u7247",
        "\u6210\u679c",
        "\u767d\u677f",
    ]
    followup_actions = [
        "\u57fa\u4e8e",
        "\u6839\u636e",
        "\u751f\u6210",
        "\u5236\u4f5c",
        "\u5220\u9664",
        "\u5220\u6389",
        "\u79fb\u9664",
        "\u53bb\u6389",
        "\u6dfb\u52a0",
        "\u65b0\u589e",
        "\u52a0\u4e0a",
        "\u6539",
        "\u4fee\u6539",
        "\u8865",
        "\u53d1\u5230\u7fa4",
        "\u53d1\u9001",
    ]
    return (
        any(ref in lowered for ref in reference_words)
        and any(artifact in lowered for artifact in artifact_words)
        and any(action in lowered for action in followup_actions)
    )
