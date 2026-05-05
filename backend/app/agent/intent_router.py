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
        structured = self._structured_fields(command, intent)
        capabilities = self._capabilities_for(structured["requested_outputs"], structured["candidate_scenes"], intent)
        risk = "medium" if "im.send_message" in capabilities or structured["followup_mode"] == "followup" else "low"
        return IntentResult(
            intent=intent,
            confidence=0.72 if intent != "clarify" else 0.35,
            goal=command,
            primary_goal=command,
            requested_outputs=structured["requested_outputs"],
            followup_mode=structured["followup_mode"],
            needs_clarification=structured["needs_clarification"],
            required_capabilities=capabilities,
            risk_level=risk,
            need_clarification=structured["needs_clarification"],
            clarification_question=structured["clarification_question"],
            candidate_scenes=structured["candidate_scenes"],
            raw_command=command,
        )

    def enrich(self, result: IntentResult, command: str) -> IntentResult:
        intent = result.intent or self._route_intent(command)
        structured = self._structured_fields(command, intent)
        if not result.primary_goal:
            result.primary_goal = result.goal or command
        if not result.requested_outputs:
            result.requested_outputs = structured["requested_outputs"]
        if not result.candidate_scenes:
            result.candidate_scenes = structured["candidate_scenes"]
        if result.needs_clarification or result.need_clarification:
            result.needs_clarification = True
            result.need_clarification = True
        else:
            result.needs_clarification = structured["needs_clarification"]
            result.need_clarification = structured["needs_clarification"]
        if result.followup_mode == "new_task":
            result.followup_mode = structured["followup_mode"]
        if not result.clarification_question:
            result.clarification_question = structured["clarification_question"]
        if not result.required_capabilities:
            result.required_capabilities = self._capabilities_for(result.requested_outputs, result.candidate_scenes, intent)
        return result

    def _route_intent(self, command: str) -> str:
        text = command.lower()
        if self._has_any(text, ["进度", "怎么样", "到哪", "progress"]):
            return "query_progress"
        if self._has_any(text, ["发到群", "发群", "发送", "交付", "deliver", "send"]) and not self._has_any(text, ["生成", "制作", "创建"]):
            return "send_message"
        if self._has_any(text, ["改", "修改", "润色", "正式", "补充"]) and self._has_any(text, ["ppt", "slide", "幻灯片"]):
            return "modify_slides"
        if self._has_any(text, ["改", "修改", "润色", "正式", "补充"]) and self._has_any(text, ["文档", "总结"]):
            return "modify_doc"
        wants_doc = self._has_any(text, ["文档", "总结文档", "报告", "介绍", "总结"])
        wants_slides = self._has_any(text, ["ppt", "slide", "幻灯片", "演示"])
        wants_whiteboard = self._has_any(text, ["白板", "流程图", "流程", "架构图", "思维导图"])
        if wants_doc and wants_slides:
            return "generate_doc_and_slides"
        if wants_slides:
            return "generate_slides"
        if wants_whiteboard:
            return "generate_whiteboard"
        if wants_doc:
            return "summarize_chat" if self._has_any(text, ["群聊", "聊天", "讨论", "会议"]) else "generate_doc"
        return "clarify"

    def _structured_fields(self, command: str, intent: str) -> dict[str, Any]:
        text = command.lower()
        outputs: list[str] = []
        if intent == "query_progress":
            outputs.append("progress")
        if intent in {"generate_doc", "summarize_chat", "generate_doc_and_slides", "modify_doc"} or self._has_any(text, ["文档", "总结", "报告"]):
            outputs.append("doc")
        if intent in {"generate_slides", "generate_doc_and_slides", "modify_slides"} or self._has_any(text, ["ppt", "slide", "幻灯片"]):
            outputs.append("slides")
        if intent == "generate_whiteboard" or self._has_any(text, ["白板", "流程图", "架构图", "思维导图"]):
            outputs.append("whiteboard")
        if intent == "send_message" or self._has_any(text, ["发到群", "发送", "交付"]):
            outputs.append("summary")
        outputs = list(dict.fromkeys(outputs))

        followup_mode = "progress" if intent == "query_progress" else "new_task"
        if intent in {"modify_doc", "modify_slides", "send_message"}:
            followup_mode = "followup"
        needs_clarification = intent == "clarify" or len(outputs) == 0

        scenes = ["intent_entry", "understand_and_plan"]
        if "doc" in outputs:
            scenes.append("edit_doc" if intent == "modify_doc" else "generate_doc")
        if "whiteboard" in outputs:
            scenes.append("generate_whiteboard")
        if "slides" in outputs:
            scenes.extend(["generate_slides", "rehearse_slides"])
        if "summary" in outputs or "doc" in outputs or "slides" in outputs or "whiteboard" in outputs:
            scenes.append("deliver_summary")
        if needs_clarification:
            scenes = ["clarify_requirement"]

        return {
            "requested_outputs": outputs,
            "followup_mode": followup_mode,
            "needs_clarification": needs_clarification,
            "clarification_question": "请补充你希望生成的成果类型，例如文档、PPT、白板流程图或发送摘要。" if needs_clarification else None,
            "candidate_scenes": list(dict.fromkeys(scenes)),
        }

    def _capabilities_for(self, outputs: list[str], scenes: list[str], intent: str) -> list[str]:
        caps: list[str] = []
        if "intent_entry" in scenes:
            caps.append("im.read_recent_messages")
        if "doc" in outputs:
            caps.extend(["local.create_artifact", "docs.create"])
        if "slides" in outputs:
            caps.extend(["local.create_artifact", "slides.create"])
        if "whiteboard" in outputs:
            caps.append("local.create_artifact")
        if "deliver_summary" in scenes or intent == "send_message":
            caps.append("im.send_message")
        caps.append("local.create_artifact")
        return list(dict.fromkeys(caps))

    def _has_any(self, text: str, keywords: list[str]) -> bool:
        return any(keyword.lower() in text for keyword in keywords)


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
            "You are an AgentPilot intent router. Return strict JSON only.",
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
            return self.fallback.enrich(result, command)
        except AgentJSONParseError as exc:
            self.last_fallback_reason = str(exc)
            self.last_source = "rule"
            return self.fallback.route(command)
