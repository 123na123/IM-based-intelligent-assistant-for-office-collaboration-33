import json
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict, deque
from datetime import datetime

import httpx


BACKEND_URL = os.getenv("AGENTPILOT_BACKEND_URL", "http://localhost:8000/api/tasks/demo")
BACKEND_BASE_URL = BACKEND_URL.split("/api/tasks", 1)[0]
POST_TIMEOUT_SECONDS = float(os.getenv("AGENTPILOT_POST_TIMEOUT_SECONDS", "240"))
CREATE_ALL_MESSAGES = os.getenv("AGENTPILOT_CREATE_ALL_MESSAGES", "").lower() in {"1", "true", "yes", "on"}
RECENT_CACHE_MAX = int(os.getenv("AGENTPILOT_RECENT_CACHE_MAX", "12"))
RECENT_BY_CHAT: dict[str, deque[dict]] = defaultdict(lambda: deque(maxlen=RECENT_CACHE_MAX))

TRIGGER_WORDS = (
    "总结",
    "整理",
    "生成",
    "创建",
    "写一份",
    "做一份",
    "方案",
    "文档",
    "汇报",
    "讲稿",
    "发到群",
    "发送到群",
    "PPT",
    "ppt",
)

TRIGGER_PATTERN = re.compile(
    r"(根据|基于|按照|把|将).{0,30}(讨论|群聊|刚才|上面|前面).{0,40}(总结|整理|生成|创建|写|做|输出|发到群|发送到群)"
    r"|"
    r"(总结|整理).{0,40}(讨论|群聊|方案|文档|纪要|内容)"
    r"|"
    r"(生成|创建|写|做).{0,30}(方案|文档|汇报|PPT|ppt|讲稿)"
)


def extract_text(event: dict) -> str:
    text = event.get("text") or event.get("content") or event.get("message", {}).get("text", "")
    if isinstance(text, str):
        stripped = text.strip()
        if stripped.startswith("{"):
            try:
                payload = json.loads(stripped)
                return payload.get("text", stripped)
            except json.JSONDecodeError:
                return stripped
        return stripped
    return str(text)


def extract_message_type(event: dict) -> str:
    message = event.get("message") if isinstance(event.get("message"), dict) else {}
    return str(event.get("message_type") or event.get("msg_type") or message.get("message_type") or message.get("msg_type") or "text")


def extract_attachments(event: dict) -> list[dict]:
    message = event.get("message") if isinstance(event.get("message"), dict) else event
    attachments: list[dict] = []
    for key in ("file", "image", "audio", "media"):
        value = message.get(key)
        if value:
            attachments.append({"type": key, "payload": value})
    return attachments


def is_bot_or_agent_message(event: dict, text: str) -> bool:
    lowered = text.lower()
    if "agentpilot 已完成" in lowered or lowered.startswith("agentpilot "):
        return True
    sender = event.get("sender") if isinstance(event.get("sender"), dict) else {}
    message = event.get("message") if isinstance(event.get("message"), dict) else {}
    sender_type = str(event.get("sender_type") or sender.get("sender_type") or message.get("sender_type") or "").lower()
    if sender_type in {"app", "bot"}:
        return True
    sender_name = str(event.get("sender_name") or sender.get("name") or sender.get("sender_name") or "").lower()
    return "bot" in sender_name or "agentpilot" in sender_name


def compact_raw_event(event: dict) -> dict:
    message = event.get("message") if isinstance(event.get("message"), dict) else {}
    sender = event.get("sender") if isinstance(event.get("sender"), dict) else {}
    return {
        "event_type": event.get("event_type") or event.get("type"),
        "message_id": event.get("message_id") or event.get("id") or message.get("message_id"),
        "chat_id": event.get("chat_id") or message.get("chat_id"),
        "sender": {
            "sender_id": event.get("sender_id") or sender.get("sender_id") or sender.get("id"),
            "sender_type": event.get("sender_type") or sender.get("sender_type"),
            "name": event.get("sender_name") or sender.get("name") or sender.get("sender_name"),
        },
        "message_type": extract_message_type(event),
    }


def should_create_task(text: str) -> bool:
    if CREATE_ALL_MESSAGES:
        return True
    return any(word in text for word in TRIGGER_WORDS) or bool(TRIGGER_PATTERN.search(text))


def is_followup_text(text: str) -> bool:
    lowered = text.lower()
    keywords = (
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
    )
    return any(keyword in lowered for keyword in keywords)


def is_followup_text(text: str) -> bool:
    lowered = text.lower()
    keywords = (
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
    )
    return any(keyword in lowered for keyword in keywords)


def is_new_task_text(text: str) -> bool:
    lowered = text.lower()
    if is_existing_artifact_reference(text):
        return False
    create_verbs = (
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
    )
    output_words = (
        "\u6587\u6863",
        "\u603b\u7ed3",
        "\u62a5\u544a",
        "ppt",
        "slide",
        "\u5e7b\u706f\u7247",
        "\u767d\u677f",
        "\u6d41\u7a0b\u56fe",
    )
    followup_refs = (
        "\u521a\u624d",
        "\u4e0a\u4e00\u4e2a",
        "\u5df2\u6709",
        "\u73b0\u6709",
        "\u8fd9\u4e2a",
        "\u5b83",
        "\u7ee7\u7eed",
        "\u518d",
    )
    if any(ref in lowered for ref in followup_refs) and not any(verb in lowered for verb in create_verbs):
        return False
    return any(verb in lowered for verb in create_verbs) and any(word in lowered for word in output_words)


def should_create_task(text: str) -> bool:
    if CREATE_ALL_MESSAGES:
        return True
    return is_new_task_text(text) or any(word in text for word in TRIGGER_WORDS) or bool(TRIGGER_PATTERN.search(text))


def is_followup_text(text: str) -> bool:
    lowered = text.lower()
    if is_existing_artifact_reference(text):
        return True
    if is_new_task_text(text):
        return False
    keywords = (
        "\u8fdb\u5ea6",
        "\u600e\u4e48\u6837",
        "\u5230\u54ea",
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
        "\u8865\u4e00\u9875",
        "\u52a0\u4e00\u9875",
        "\u8865\u5145",
        "\u53d1\u5230\u7fa4",
        "\u53d1\u7fa4",
        "\u53d1\u9001",
        "\u4ea4\u4ed8",
        "\u7ee7\u7eed",
        "deliver",
    )
    return any(keyword in lowered for keyword in keywords)


def is_progress_query(text: str) -> bool:
    lowered = text.lower().strip()
    keywords = (
        "\u67e5\u770b\u8fdb\u5ea6",
        "\u67e5\u8be2\u8fdb\u5ea6",
        "\u4efb\u52a1\u8fdb\u5ea6",
        "\u5f53\u524d\u8fdb\u5c55",
        "\u73b0\u5728\u505a\u5230\u54ea\u4e86",
        "\u8fd9\u4e2a\u4efb\u52a1\u600e\u4e48\u6837\u4e86",
        "\u8fdb\u5ea6",
        "progress",
    )
    return any(keyword in lowered for keyword in keywords)


def is_existing_artifact_reference(text: str) -> bool:
    lowered = text.lower()
    reference_words = (
        "\u5f53\u524d",
        "\u521a\u624d",
        "\u5148\u524d",
        "\u4e0a\u4e00\u4e2a",
        "\u4e0a\u9762",
        "\u524d\u9762",
        "\u5df2\u6709",
        "\u73b0\u6709",
        "\u8fd9\u4e2a",
        "\u8fd9\u4efd",
        "\u8fd9\u7bc7",
        "\u8be5",
        "\u5b83",
        "\u521a\u751f\u6210",
        "\u521a\u624d\u751f\u6210",
    )
    artifact_words = (
        "\u6587\u6863",
        "doc",
        "ppt",
        "slide",
        "\u5e7b\u706f\u7247",
        "\u6210\u679c",
        "\u767d\u677f",
    )
    followup_actions = (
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
    )
    return (
        any(ref in lowered for ref in reference_words)
        and any(artifact in lowered for artifact in artifact_words)
        and any(action in lowered for action in followup_actions)
    )


def get_active_task(chat_id: str) -> dict | None:
    try:
        response = httpx.get(f"{BACKEND_BASE_URL}/api/tasks/active", params={"chat_id": chat_id}, timeout=8)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as exc:
        print(f"active task lookup failed: {exc}", file=sys.stderr)
        return None


def get_waiting_task(chat_id: str) -> dict | None:
    try:
        response = httpx.get(f"{BACKEND_BASE_URL}/api/tasks/active-waiting", params={"chat_id": chat_id}, timeout=8)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as exc:
        print(f"waiting task lookup failed: {exc}", file=sys.stderr)
        return None


def query_latest_task_progress(chat_id: str | None, user_id: str | None) -> str:
    try:
        params = {}
        if chat_id:
            params["chat_id"] = chat_id
        if user_id:
            params["user_id"] = user_id
        response = httpx.get(
            f"{BACKEND_BASE_URL}/api/tasks/latest-progress",
            params=params,
            timeout=8,
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("task"):
            return "当前没有可查询的任务记录。你可以先发送生成文档、生成PPT等指令创建一个任务。"
        return data.get("message") or format_progress_reply(data.get("task") or {})
    except httpx.HTTPError as exc:
        print(f"progress lookup failed: {exc}", file=sys.stderr)
        return "暂时无法查询任务进度，请稍后再试。"


def format_progress_reply(task: dict) -> str:
    status_labels = {
        "created": "已创建",
        "running": "运行中",
        "completed": "已完成",
        "failed": "失败",
        "waiting_for_user": "等待补充",
    }
    parts = [
        "【任务进度】",
        f"任务：{task.get('title') or '未命名任务'}",
        f"状态：{status_labels.get(str(task.get('status')), task.get('status') or '未知')}",
        f"当前阶段：{task.get('current_stage') or '暂无'}",
        f"进度：{task.get('progress', 0)}%",
        f"产物链接：{task.get('artifact_url') or '暂无'}",
    ]
    if task.get("status") == "failed" and task.get("error_message"):
        parts.append(f"失败原因：{task.get('error_message')}")
    return " | ".join(parts)


def send_message_to_feishu(lark_cli: str, chat_id: str | None, text: str) -> bool:
    if not chat_id:
        return False
    text = " | ".join(part.strip() for part in str(text).splitlines() if part.strip())
    try:
        proc = subprocess.run(
            [lark_cli, "im", "+messages-send", "--as", "bot", "--chat-id", chat_id, "--text", text],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            shell=False,
        )
        if proc.returncode == 0:
            return True
        print(f"send progress reply failed: {proc.stderr or proc.stdout}", file=sys.stderr)
    except Exception as exc:
        print(f"send progress reply failed: {exc}", file=sys.stderr)
    return False


def post_lark_event(text: str, chat_id: str | None, user_id: str | None, recent_messages: list[dict]) -> dict | None:
    try:
        response = httpx.post(
            f"{BACKEND_BASE_URL}/api/lark/events",
            json={
                "event_type": "im.message.receive_v1",
                "chat_id": chat_id,
                "user_id": user_id,
                "text": text,
                "recent_messages": recent_messages,
            },
            timeout=POST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as exc:
        print(f"backend lark event post failed: {exc}", file=sys.stderr)
        return None


def resolve_lark_cli() -> str | None:
    env_path = os.getenv("LARK_CLI_PATH")
    if env_path:
        return env_path
    for name in ("lark-cli", "lark-cli.cmd", "lark-cli.exe"):
        found = shutil.which(name)
        if found:
            return found
    return None


def main() -> None:
    lark_cli = resolve_lark_cli()
    if not lark_cli:
        print("Cannot find lark-cli in current PATH.", file=sys.stderr)
        print("Try these commands in PowerShell:", file=sys.stderr)
        print("  where.exe lark-cli", file=sys.stderr)
        print("  npm prefix -g", file=sys.stderr)
        print("If lark-cli is installed as a .cmd file, run:", file=sys.stderr)
        print('  $env:LARK_CLI_PATH="C:\\Users\\<you>\\AppData\\Roaming\\npm\\lark-cli.cmd"', file=sys.stderr)
        print("  python scripts\\listen_lark_events.py", file=sys.stderr)
        sys.exit(1)

    command = [
        lark_cli,
        "event",
        "+subscribe",
        "--as",
        "bot",
        "--event-types",
        "im.message.receive_v1",
        "--compact",
        "--quiet",
    ]
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    print(f"listening lark events with: {lark_cli}", flush=True)
    print(f"posting tasks to: {BACKEND_URL}", flush=True)
    print(f"backend post timeout: {POST_TIMEOUT_SECONDS}s", flush=True)
    if CREATE_ALL_MESSAGES:
        print("AGENTPILOT_CREATE_ALL_MESSAGES enabled; every IM text will create a task", flush=True)

    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
            text = extract_text(event)
            chat_id = event.get("chat_id") or event.get("message", {}).get("chat_id")
            if text:
                if is_bot_or_agent_message(event, text):
                    print("cached message skipped: bot/agent delivery message", flush=True)
                    continue
                cache_key = chat_id or "unknown"
                sender = event.get("sender") if isinstance(event.get("sender"), dict) else {}
                message = event.get("message") if isinstance(event.get("message"), dict) else {}
                user_id = event.get("sender_id") or sender.get("sender_id") or sender.get("id") or message.get("sender_id")
                RECENT_BY_CHAT[cache_key].append(
                    {
                        "chat_id": chat_id,
                        "sender_id": user_id,
                        "sender_name": event.get("sender_name") or sender.get("name") or sender.get("sender_name"),
                        "role": "user",
                        "text": text,
                        "message_id": event.get("message_id") or event.get("id"),
                        "message_type": extract_message_type(event),
                        "attachments": extract_attachments(event),
                        "created_at": datetime.now().isoformat(timespec="seconds"),
                        "source": "event_cache",
                        "raw_event": compact_raw_event(event),
                    }
                )
                print(f"received IM event: chat_id={chat_id} text={text}", flush=True)
                if is_progress_query(text):
                    reply_text = query_latest_task_progress(chat_id=chat_id, user_id=user_id)
                    if send_message_to_feishu(lark_cli, chat_id, reply_text):
                        print("progress query replied in Feishu chat", flush=True)
                    continue
                waiting_task = get_waiting_task(chat_id) if chat_id else None
                active_task = get_active_task(chat_id) if chat_id and not waiting_task else None
                if waiting_task:
                    print(f"routing waiting-task message through backend: {waiting_task.get('task_id')}", flush=True)
                    data = post_lark_event(text, chat_id, user_id, list(RECENT_BY_CHAT[cache_key]))
                    if data:
                        print(f"backend action: {data.get('action')} task_id={data.get('task_id')} intent={data.get('intent')} followup={data.get('followup_mode')}", flush=True)
                    continue
                if active_task and is_followup_text(text):
                    print(f"routing possible follow-up through LLM: active_task={active_task.get('task_id')}", flush=True)
                    data = post_lark_event(text, chat_id, user_id, list(RECENT_BY_CHAT[cache_key]))
                    if data:
                        print(f"backend action: {data.get('action')} task_id={data.get('task_id')} intent={data.get('intent')} followup={data.get('followup_mode')}", flush=True)
                    continue
                if not should_create_task(text):
                    print("cached message only; no task trigger matched", flush=True)
                    continue
                print("task trigger matched; posting to backend router", flush=True)
                data = post_lark_event(text, chat_id, user_id, list(RECENT_BY_CHAT[cache_key]))
                if data:
                    print(f"backend action: {data.get('action')} task_id={data.get('task_id')} intent={data.get('intent')} followup={data.get('followup_mode')}", flush=True)
        except Exception as exc:
            print(f"event parse failed: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
