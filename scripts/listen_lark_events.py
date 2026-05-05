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
RECENT_BY_CHAT: dict[str, deque[dict]] = defaultdict(lambda: deque(maxlen=20))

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
    if is_new_task_text(text):
        return False
    keywords = (
        "\u8fdb\u5ea6",
        "\u600e\u4e48\u6837",
        "\u5230\u54ea",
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
                cache_key = chat_id or "unknown"
                RECENT_BY_CHAT[cache_key].append(
                    {
                        "sender": event.get("sender_id") or event.get("sender", {}).get("sender_id") or "feishu_user",
                        "text": text,
                        "message_id": event.get("message_id") or event.get("id"),
                        "created_at": datetime.now().isoformat(timespec="seconds"),
                    }
                )
                print(f"received IM event: chat_id={chat_id} text={text}", flush=True)
                waiting_task = get_waiting_task(chat_id) if chat_id else None
                active_task = get_active_task(chat_id) if chat_id and not waiting_task else None
                if waiting_task:
                    print(f"resuming waiting task: {waiting_task.get('task_id')}", flush=True)
                    try:
                        response = httpx.post(
                            f"{BACKEND_BASE_URL}/api/tasks/{waiting_task['task_id']}/resume",
                            json={"command": text},
                            timeout=POST_TIMEOUT_SECONDS,
                        )
                        response.raise_for_status()
                        data = response.json()
                        print(f"resumed waiting task: {data.get('task_id')} status={data.get('status')}", flush=True)
                    except httpx.HTTPError as exc:
                        print(f"resume failed: {exc}", file=sys.stderr)
                    continue
                if active_task and is_followup_text(text):
                    print(f"following up existing task: {active_task.get('task_id')}", flush=True)
                    try:
                        response = httpx.post(
                            f"{BACKEND_BASE_URL}/api/tasks/{active_task['task_id']}/command",
                            json={"command": text},
                            timeout=POST_TIMEOUT_SECONDS,
                        )
                        response.raise_for_status()
                        data = response.json()
                        print(f"followed up existing task: {data.get('task_id')} status={data.get('status')}", flush=True)
                    except httpx.HTTPError as exc:
                        print(f"follow-up failed: {exc}", file=sys.stderr)
                    continue
                if not should_create_task(text):
                    print("cached message only; no task trigger matched", flush=True)
                    continue
                print("task trigger matched; posting to backend", flush=True)
                payload = {
                    "command": text,
                    "chat_id": chat_id,
                    "use_mock_messages": False,
                    "recent_messages": list(RECENT_BY_CHAT[cache_key]),
                }
                try:
                    response = httpx.post(BACKEND_URL, json=payload, timeout=POST_TIMEOUT_SECONDS)
                    response.raise_for_status()
                    data = response.json()
                    print(f"created new task: {data.get('task_id')} status={data.get('status')}", flush=True)
                except httpx.TimeoutException as exc:
                    print(
                        f"backend post timed out after {POST_TIMEOUT_SECONDS}s: {exc}. "
                        "The backend may still be running the task; check Dashboard or /api/tasks.",
                        file=sys.stderr,
                    )
                except httpx.HTTPError as exc:
                    print(f"backend post failed: {exc}", file=sys.stderr)
        except Exception as exc:
            print(f"event parse failed: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
