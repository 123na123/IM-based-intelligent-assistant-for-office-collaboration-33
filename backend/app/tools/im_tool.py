from app.config import get_settings
from app.data.sample_messages import SAMPLE_MESSAGES
from app.tools.lark_cli import LarkCLI


class LarkIMTool:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.cli = LarkCLI()

    def read_recent_messages(self, chat_id: str | None, limit: int = 30, use_mock: bool = True) -> list[dict]:
        if use_mock or not self.settings.lark_cli_enabled or not chat_id:
            return SAMPLE_MESSAGES[:limit]
        attempts = [
            ["im", "+chat-messages-list", "--as", "bot", "--chat-id", chat_id, "--page-size", str(min(limit, 50)), "--sort", "desc"],
            ["im", "+chat-messages-list", "--as", "user", "--chat-id", chat_id, "--page-size", str(min(limit, 50)), "--sort", "desc"],
        ]
        errors: list[str] = []
        for args in attempts:
            result = self.cli.run(args)
            if result["ok"]:
                return [{"sender": "lark", "text": result.get("stdout", "")}]
            errors.append(result.get("stderr", "") or result.get("stdout", ""))
        if errors:
            return [
                {
                    "sender": "system",
                    "text": "读取飞书历史消息失败，将使用事件监听缓存和本次 IM 指令继续执行。请检查：lark-cli im +chat-messages-list --help",
                    "cli_error": "\n".join(errors)[-1200:],
                }
            ]
        return []
        return [{"sender": "lark", "text": result.get("stdout", "")}]

    def send_text(self, chat_id: str | None, text: str) -> dict:
        text = " ".join(str(text).splitlines())
        if not self.settings.lark_cli_enabled or not chat_id:
            return {"ok": True, "mock": True, "text": text}
        result = self.cli.run(["im", "+messages-send", "--as", "bot", "--chat-id", chat_id, "--text", text])
        if not result["ok"]:
            result["fallback_message"] = "发送飞书消息失败，请检查：lark-cli im +messages-send --help"
        return result
