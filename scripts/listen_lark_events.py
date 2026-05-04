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
                    print(f"created task: {data.get('task_id')} status={data.get('status')}", flush=True)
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
