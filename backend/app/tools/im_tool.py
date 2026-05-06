import json
from typing import Any

from app.config import get_settings
from app.data.sample_messages import SAMPLE_MESSAGES
from app.models.schemas import NormalizedMessage
from app.services.message_context_service import dedupe_messages, is_noise_message, normalize_message
from app.tools.lark_cli import LarkCLI


class LarkIMTool:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.cli = LarkCLI()

    def read_recent_messages(self, chat_id: str | None, limit: int = 20, use_mock: bool = True) -> list[NormalizedMessage]:
        if use_mock or not self.settings.lark_cli_enabled or not chat_id:
            return [
                normalize_message(
                    {
                        "message_id": f"sample_{index}",
                        "chat_id": chat_id or "mock_chat",
                        "sender_id": item.get("sender"),
                        "sender_name": item.get("sender"),
                        "text": item.get("text") or item.get("content") or "",
                        "message_type": "text",
                    },
                    default_chat_id=chat_id or "mock_chat",
                    source="synthetic",
                )
                for index, item in enumerate(SAMPLE_MESSAGES[:limit], start=1)
            ]

        attempts = [
            ["im", "+chat-messages-list", "--as", "bot", "--chat-id", chat_id, "--page-size", str(min(limit, 50)), "--sort", "desc"],
            ["im", "+chat-messages-list", "--as", "user", "--chat-id", chat_id, "--page-size", str(min(limit, 50)), "--sort", "desc"],
        ]
        errors: list[str] = []
        for args in attempts:
            result = self.cli.run(args)
            if result["ok"]:
                parsed = self._parse_cli_messages(result.get("stdout", ""), chat_id)
                if parsed and not any(message.message_id == "lark_cli_parse_failed" for message in parsed):
                    return [message for message in dedupe_messages(parsed) if not is_noise_message(message)][-limit:]
                errors.append("lark-cli returned no parseable JSON messages")
            else:
                errors.append(result.get("stderr", "") or result.get("stdout", "") or "unknown lark-cli error")
        return [
            NormalizedMessage(
                message_id="lark_cli_read_failed",
                chat_id=chat_id,
                role="system",
                text="Failed to read recent Feishu messages as structured JSON. The agent will continue with cached event messages only.",
                attachments=[{"type": "cli_error", "text": "\n".join(errors)[-1200:]}],
                message_type="system",
                source="lark_cli",
            )
        ]

    def _parse_cli_messages(self, stdout: str, chat_id: str) -> list[NormalizedMessage]:
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            return [
                NormalizedMessage(
                    message_id="lark_cli_parse_failed",
                    chat_id=chat_id,
                    role="system",
                    text="Feishu message history was not valid JSON, so raw stdout was not passed to the LLM.",
                    attachments=[{"type": "raw_stdout_preview", "text": stdout[:500]}],
                    message_type="system",
                    source="lark_cli",
                )
            ]
        items = self._find_message_items(payload)
        return [normalize_message(item, default_chat_id=chat_id, source="lark_cli") for item in items]

    def _find_message_items(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if not isinstance(payload, dict):
            return []
        candidates = [
            payload.get("items"),
            payload.get("messages"),
            payload.get("data", {}).get("items") if isinstance(payload.get("data"), dict) else None,
            payload.get("data", {}).get("messages") if isinstance(payload.get("data"), dict) else None,
            payload.get("data", {}).get("list") if isinstance(payload.get("data"), dict) else None,
        ]
        for candidate in candidates:
            if isinstance(candidate, list):
                return [item for item in candidate if isinstance(item, dict)]
        if any(key in payload for key in ("message_id", "content", "text")):
            return [payload]
        return []

    def send_text(self, chat_id: str | None, text: str) -> dict:
        text = " | ".join(part.strip() for part in str(text).splitlines() if part.strip())
        if not self.settings.lark_cli_enabled or not chat_id:
            return {"ok": True, "mock": True, "text": text}
        result = self.cli.run(["im", "+messages-send", "--as", "bot", "--chat-id", chat_id, "--text", text])
        if not result["ok"]:
            result["fallback_message"] = "Failed to send Feishu message. Please check lark-cli im +messages-send --help."
        return result
