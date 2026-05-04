import re
from typing import Any

from app.agent.action_parser import AgentJSONParseError, parse_intent_result
from app.agent.prompt_assembler import build_intent_prompt
from app.config import get_settings
from app.services.llm_service import LLMService
from app.skills.schemas import IntentResult


class RuleBasedIntentRouter:
    """Deterministic fallback router for offline and parse-failure cases."""

    def route(self, command: str) -> IntentResult:
        intent = self._route_intent(command)
        capabilities = self._capabilities_for(intent, command)
        risk = "medium" if "im.send_message" in capabilities else "low"
        if intent in {"modify_doc", "modify_slides", "send_message"}:
            risk = "medium"
        goal = self._goal_for(intent, command)
        return IntentResult(
            intent=intent,
            confidence=0.62 if intent != "clarify" else 0.35,
            goal=goal,
            required_capabilities=capabilities,
            risk_level=risk,
            need_clarification=intent == "clarify",
            clarification_question="请说明希望生成文档、PPT、表格、待办，还是查询进度。" if intent == "clarify" else None,
            raw_command=command,
        )

    def _route_intent(self, command: str) -> str:
        if any(word in command for word in ["进度", "到哪了", "完成了吗"]):
            return "query_progress"
        if ("第" in command and any(word in command for word in ["页", "PPT", "ppt", "演示稿", "幻灯片"])) or "流程图" in command:
            return "modify_slides"
        if any(word in command for word in ["改", "修改", "更"]) and any(word in command for word in ["文档", "文件", "技术方案"]):
            return "modify_doc"

        wants_send = any(word in command for word in ["发到群", "发给", "通知大家", "发送到群", "群里"])
        wants_doc = any(word in command for word in ["文档", "文件", "方案", "报告", "纪要", "总结"])
        wants_slides = bool(re.search(r"ppt|PPT|演示稿|幻灯片|汇报", command))
        wants_table = any(word in command for word in ["表格", "排期", "清单", "负责人", "截止时间", "状态"])
        wants_todos = any(word in command for word in ["待办", "任务拆", "任务列表"])

        if wants_table:
            return "create_task_table"
        if wants_todos:
            return "create_todos"
        if wants_send and not wants_doc and not wants_slides:
            return "send_message"
        if wants_doc and wants_slides:
            return "generate_doc_and_slides"
        if wants_slides:
            return "generate_slides"
        if wants_doc:
            return "summarize_chat" if any(word in command for word in ["总结", "纪要", "摘要", "刚才讨论"]) else "generate_doc"
        if wants_send:
            return "multi_step_office_task"
        return "clarify"

    def _capabilities_for(self, intent: str, command: str) -> list[str]:
        caps: list[str] = []
        if any(word in command for word in ["刚才", "群聊", "讨论", "最近"]):
            caps.append("im.read_recent_messages")
        if intent in {"summarize_chat", "generate_doc", "generate_doc_and_slides", "multi_step_office_task"}:
            caps.extend(["im.read_recent_messages", "docs.create"])
        if intent in {"generate_slides", "generate_doc_and_slides"}:
            caps.append("slides.create")
        if intent == "create_task_table":
            caps.extend(["im.read_recent_messages", "sheets.create"])
        if intent == "create_todos":
            caps.extend(["im.read_recent_messages", "tasks.create"])
        if "群" in command or "发送" in command or "通知" in command:
            caps.append("im.send_message")
        caps.append("local.create_artifact")
        return list(dict.fromkeys(caps))

    def _goal_for(self, intent: str, command: str) -> str:
        if intent == "summarize_chat":
            return "根据最近讨论生成总结文档"
        if intent == "generate_doc":
            return "生成项目文档"
        if intent == "generate_slides":
            return "生成汇报 PPT"
        if intent == "generate_doc_and_slides":
            return "生成文档和汇报 PPT"
        if intent == "create_task_table":
            return "把讨论任务整理成表格"
        if intent == "create_todos":
            return "拆解讨论中的待办任务"
        return command


class IntentRouter:
    """LLM-first structured intent router with rule-based fallback."""

    def __init__(self, llm_service: LLMService | None = None) -> None:
        self.settings = get_settings()
        self.llm = llm_service or LLMService()
        self.fallback = RuleBasedIntentRouter()
        self.last_fallback_reason: str | None = None
        self.last_source = "rule"

    async def route(
        self,
        command: str,
        recent_messages: list[dict] | None = None,
        task_context: dict[str, Any] | None = None,
    ) -> IntentResult:
        self.last_fallback_reason = None
        self.last_source = "llm"
        if not self.settings.agent_use_llm_router:
            self.last_fallback_reason = "AGENT_USE_LLM_ROUTER=false"
            self.last_source = "rule"
            return self.fallback.route(command)
        prompt = build_intent_prompt(command, recent_messages, task_context)
        text = await self.llm.chat_text(
            "你是飞书办公 Agent 的意图识别器。只输出 JSON，不要输出 markdown。",
            prompt,
            json_mode=True,
        )
        if not text:
            self.last_fallback_reason = self.llm.last_error or "LLM router unavailable"
            self.last_source = "rule"
            return self.fallback.route(command)
        try:
            result = parse_intent_result(text, command)
            self.last_source = "llm"
            return result
        except AgentJSONParseError as exc:
            self.last_fallback_reason = str(exc)
            self.last_source = "rule"
            return self.fallback.route(command)
