from datetime import datetime, timezone
import re
from typing import Any
from uuid import uuid4

from app.models.schemas import NormalizedMessage


def normalize_message(raw: Any, default_chat_id: str | None = None, source: str = "synthetic") -> NormalizedMessage:
    if isinstance(raw, NormalizedMessage):
        return raw
    if not isinstance(raw, dict):
        return NormalizedMessage(
            message_id=f"synthetic_{uuid4().hex}",
            chat_id=default_chat_id or "",
            role="system",
            text=str(raw),
            source="synthetic",
        )

    message = raw.get("message") if isinstance(raw.get("message"), dict) else raw
    text = _extract_text(message)
    sender = raw.get("sender") if isinstance(raw.get("sender"), dict) else {}
    sender_id = (
        raw.get("sender_id")
        or raw.get("sender")
        or sender.get("sender_id")
        or sender.get("id")
        or message.get("sender_id")
        or message.get("sender", {}).get("sender_id")
    )
    if isinstance(sender_id, dict):
        sender_id = sender_id.get("open_id") or sender_id.get("user_id") or sender_id.get("id")
    sender_name = raw.get("sender_name") or sender.get("name") or sender.get("sender_name") or message.get("sender_name")
    role = raw.get("role") or ("bot" if str(sender_name or sender_id or "").lower().find("bot") >= 0 else "user")
    if role not in {"user", "bot", "system"}:
        role = "user"
    created_at = _parse_datetime(raw.get("created_at") or raw.get("create_time") or message.get("create_time") or message.get("created_at"))
    message_id = str(raw.get("message_id") or raw.get("id") or message.get("message_id") or message.get("id") or f"{source}_{uuid4().hex}")
    chat_id = str(raw.get("chat_id") or message.get("chat_id") or default_chat_id or "")
    mentions = raw.get("mentions") or message.get("mentions") or []
    attachments = raw.get("attachments") or message.get("attachments") or _extract_attachments(message)
    message_type = str(raw.get("message_type") or message.get("message_type") or message.get("msg_type") or ("text" if text else "unknown"))
    return NormalizedMessage(
        message_id=message_id,
        chat_id=chat_id,
        sender_id=str(sender_id) if sender_id else None,
        sender_name=str(sender_name) if sender_name else None,
        role=role,
        text=text,
        created_at=created_at,
        mentions=[str(item) for item in mentions if item],
        attachments=attachments if isinstance(attachments, list) else [],
        message_type=message_type,
        source=source if source in {"event_cache", "lark_cli", "synthetic"} else "synthetic",
    )


def merge_messages(event_messages: list[Any] | None, lark_messages: list[Any] | None, max_items: int = 30) -> list[NormalizedMessage]:
    normalized: list[NormalizedMessage] = []
    for item in event_messages or []:
        normalized.append(normalize_message(item, source="event_cache"))
    default_chat_id = next((item.chat_id for item in normalized if item.chat_id), None)
    for item in lark_messages or []:
        normalized.append(normalize_message(item, default_chat_id=default_chat_id, source="lark_cli"))
    return _trim_recent_meaningful(dedupe_messages(normalized), max_items=max_items)


def dedupe_messages(messages: list[Any]) -> list[NormalizedMessage]:
    by_id: dict[str, NormalizedMessage] = {}
    no_id: list[NormalizedMessage] = []
    for item in messages:
        message = normalize_message(item)
        if message.message_id and not message.message_id.startswith("synthetic_"):
            existing = by_id.get(message.message_id)
            if not existing or _source_rank(message.source) > _source_rank(existing.source):
                by_id[message.message_id] = message
        else:
            no_id.append(message)
    merged = [*by_id.values(), *no_id]
    unique_by_signature: dict[tuple[str, str, str], NormalizedMessage] = {}
    for message in merged:
        key = (message.chat_id, message.sender_id or message.sender_name or "", message.text.strip())
        if key[2]:
            existing = unique_by_signature.get(key)
            if not existing or _timestamp(message) >= _timestamp(existing):
                unique_by_signature[key] = message
    result = list(unique_by_signature.values())
    result.sort(key=_timestamp)
    return result


def build_llm_context(messages: list[Any], trigger_command: str, max_items: int = 24) -> str:
    normalized = _trim_recent_meaningful(dedupe_messages([normalize_message(item) for item in messages]), max_items=max_items * 2)
    trigger = NormalizedMessage(
        message_id="current_user_command",
        chat_id=normalized[-1].chat_id if normalized else "",
        role="user",
        sender_name="current_user",
        text=trigger_command,
        created_at=datetime.now(timezone.utc),
        source="synthetic",
    )
    normalized = select_relevant_messages(dedupe_messages([*normalized, trigger]), trigger_command, max_items=max_items)
    scored = sorted(normalized, key=lambda item: (_score(item, trigger_command), _timestamp(item)), reverse=True)
    selected = scored[: max(1, max_items)]
    if trigger.message_id not in {item.message_id for item in selected}:
        selected = [trigger, *selected[:-1]]
    selected.sort(key=_timestamp)
    lines = ["# IM Context", "The following messages are normalized conversation context. Preserve speaker/time attribution."]
    for item in selected:
        time_text = item.created_at.isoformat(timespec="seconds") if item.created_at else "unknown-time"
        sender = item.sender_name or item.sender_id or item.role
        mention = f" mentions={','.join(item.mentions)}" if item.mentions else ""
        attachment = f" attachments={len(item.attachments)}" if item.attachments else ""
        lines.append(f"- [{time_text}] {sender} ({item.role}, {item.message_type}, {item.source}{mention}{attachment}): {item.text}")
    return "\n".join(lines)


def select_relevant_messages(messages: list[Any], trigger_command: str, max_items: int = 24) -> list[NormalizedMessage]:
    normalized = [message for message in dedupe_messages(messages) if not is_noise_message(message)]
    if not normalized:
        return []
    terms = _topic_terms(trigger_command)
    scored = sorted(
        normalized,
        key=lambda message: (_relevance_score(message, trigger_command, terms), _timestamp(message)),
        reverse=True,
    )
    selected = [message for message in scored if _relevance_score(message, trigger_command, terms) > 0]
    if not selected:
        selected = sorted(normalized, key=_timestamp)[-max_items:]
    else:
        recent = sorted(normalized, key=_timestamp)[-min(6, max_items) :]
        selected = dedupe_messages([*selected[:max_items], *recent])
    selected = sorted(selected, key=_timestamp)[-max_items:]
    return selected


def is_noise_message(message: NormalizedMessage) -> bool:
    text = " ".join(message.text.split())
    if not text:
        return True
    lowered = text.lower()
    if message.role == "bot":
        return True
    agent_markers = [
        "agentpilot 已完成",
        "agentpilot ",
        "已完成：",
        "文档 v",
        "ppt v",
        "http://localhost:8000/artifacts",
    ]
    if any(marker in lowered for marker in agent_markers):
        return True
    if message.message_type not in {"text", "post", "system"} and not text:
        return True
    return False


def _trim_recent_meaningful(messages: list[NormalizedMessage], max_items: int) -> list[NormalizedMessage]:
    meaningful = [message for message in messages if not is_noise_message(message)]
    if not meaningful:
        meaningful = [message for message in messages if message.text]
    meaningful.sort(key=_timestamp)
    return meaningful[-max_items:]


def _extract_text(message: dict[str, Any]) -> str:
    text = message.get("text") or message.get("content") or message.get("body", {}).get("text") or ""
    if isinstance(text, dict):
        text = text.get("text") or text.get("content") or ""
    if isinstance(text, str):
        stripped = text.strip()
        if stripped.startswith("{"):
            import json

            try:
                payload = json.loads(stripped)
                return str(payload.get("text") or payload.get("content") or stripped).strip()
            except json.JSONDecodeError:
                return stripped
        return stripped
    return str(text).strip()


def _extract_attachments(message: dict[str, Any]) -> list[dict[str, Any]]:
    attachments: list[dict[str, Any]] = []
    for key in ("file", "image", "audio", "media"):
        value = message.get(key)
        if value:
            attachments.append({"type": key, "payload": value})
    return attachments


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        seconds = float(value)
        if seconds > 10_000_000_000:
            seconds = seconds / 1000
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return _parse_datetime(int(text))
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def _source_rank(source: str) -> int:
    return {"event_cache": 3, "lark_cli": 2, "synthetic": 1}.get(source, 0)


def _timestamp(message: NormalizedMessage) -> float:
    return message.created_at.timestamp() if message.created_at else 0.0


def _score(message: NormalizedMessage, trigger_command: str) -> int:
    score = 0
    if message.message_id == "current_user_command" or message.text == trigger_command:
        score += 1000
    if message.created_at:
        score += 50
    if message.mentions:
        score += 30
    if "@" in message.text:
        score += 20
    if message.attachments:
        score += 10
    score += _relevance_score(message, trigger_command, _topic_terms(trigger_command))
    return score


def _relevance_score(message: NormalizedMessage, trigger_command: str, terms: set[str]) -> int:
    text = message.text.lower()
    score = 0
    if message.message_id == "current_user_command" or message.text == trigger_command:
        score += 1000
    for term in terms:
        if term and term in text:
            score += 12 if len(term) >= 4 else 7
    project_words = ["文档", "ppt", "幻灯片", "总结", "白板", "流程图", "修改", "正式", "代表作品", "音乐风格", "billie", "eilish"]
    for word in project_words:
        if word.lower() in text and word.lower() in trigger_command.lower():
            score += 10
    if message.mentions or "@" in text:
        score += 8
    if message.attachments:
        score += 5
    if message.created_at:
        score += 2
    return score


def _topic_terms(text: str) -> set[str]:
    lowered = text.lower()
    terms = set(re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,}", lowered))
    terms.update(re.findall(r"[\u4e00-\u9fff]{2,}", lowered))
    stopwords = {
        "请根据",
        "最近",
        "群聊",
        "内容",
        "生成",
        "制作",
        "一份",
        "一个",
        "最后",
        "成果",
        "发到",
        "群里",
        "关于",
        "正式",
        "介绍",
    }
    expanded: set[str] = set()
    for term in terms:
        if term in stopwords or len(term) < 2:
            continue
        expanded.add(term)
        if len(term) >= 4 and re.fullmatch(r"[\u4e00-\u9fff]+", term):
            for index in range(0, len(term) - 1):
                expanded.add(term[index : index + 2])
    return expanded
