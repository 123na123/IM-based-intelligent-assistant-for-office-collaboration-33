import logging

from app.tools.im_tool import LarkIMTool


logger = logging.getLogger(__name__)


def send_text_message(chat_id: str | None, text: str) -> bool:
    """Send a Feishu IM text message and keep task execution resilient on failure."""
    if not chat_id:
        return False
    try:
        result = LarkIMTool().send_text(chat_id, text)
        if result.get("ok"):
            return True
        logger.warning("failed to send Feishu message: %s", result.get("fallback_message") or result)
    except Exception:
        logger.exception("failed to send Feishu message")
    return False
