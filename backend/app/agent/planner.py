from typing import Any

from app.agent.action_parser import AgentJSONParseError, parse_agent_plan
from app.agent.prompt_assembler import build_planner_prompt
from app.agent.scenes import SceneRegistry, SceneSpec
from app.config import get_settings
from app.models.schemas import TaskPlan, TaskStep
from app.services.llm_service import LLMService
from app.skills.registry import SkillRegistry
from app.skills.schemas import AgentPlan, IntentResult, SkillMatch, SkillPlanStep


class TemplatePlanner:
    """Legacy-compatible deterministic planner used as fallback."""

    def plan(self, intent: str, command: str) -> TaskPlan:
        if intent == "generate_doc_and_slides":
            goal = "生成项目方案文档和汇报 PPT"
            steps = [
                ("s1", "读取 IM 上下文", "im.read_recent_messages"),
                ("s2", "总结群聊讨论", "llm.summarize_chat"),
                ("s3", "生成方案文档", "llm.generate_doc"),
                ("s4", "创建飞书文档或本地文档", "doc.create_doc"),
                ("s5", "生成 PPT 大纲和页面内容", "llm.generate_slides"),
                ("s6", "创建飞书 Slides 或本地 HTML Slides", "slides.create_slides"),
                ("s7", "生成讲稿", "llm.generate_speaker_notes"),
                ("s8", "发送交付摘要或生成本地交付摘要", "im.send_delivery_summary"),
            ]
        elif intent == "generate_slides":
            goal = "生成汇报 PPT"
            steps = [
                ("s1", "读取已有文档或 IM 上下文", "im.read_recent_messages"),
                ("s2", "生成 PPT 内容", "llm.generate_slides"),
                ("s3", "创建飞书 Slides 或本地 HTML Slides", "slides.create_slides"),
                ("s4", "生成讲稿", "llm.generate_speaker_notes"),
                ("s5", "发送交付摘要", "im.send_delivery_summary"),
            ]
        elif intent == "create_task_table":
            goal = "整理任务表格"
            steps = [
                ("s1", "读取 IM 上下文", "im.read_recent_messages"),
                ("s2", "生成任务表格预览", "local.create_artifact"),
            ]
        elif intent == "summarize_chat":
            goal = "生成群聊总结文件"
            steps = [
                ("s1", "读取 IM 上下文", "im.read_recent_messages"),
                ("s2", "生成完整总结文档", "llm.summarize_chat"),
                ("s3", "创建飞书文档或本地文档", "doc.create_doc"),
                ("s4", "发送交付摘要", "im.send_delivery_summary"),
            ]
        else:
            goal = "生成项目方案文档" if intent == "generate_doc" else command
            steps = [
                ("s1", "读取 IM 上下文", "im.read_recent_messages"),
                ("s2", "总结群聊讨论", "llm.summarize_chat"),
                ("s3", "生成方案文档", "llm.generate_doc"),
                ("s4", "创建飞书文档或本地文档", "doc.create_doc"),
                ("s5", "发送交付摘要", "im.send_delivery_summary"),
            ]
        return TaskPlan(
            goal=goal,
            intent=intent,
            need_clarification=intent == "clarify",
            clarification_question="请说明希望生成文档、PPT，还是查看进度。",
            steps=[TaskStep(step_id=sid, name=name, tool=tool) for sid, name, tool in steps],
        )

    def to_agent_plan(self, intent_result: IntentResult, command: str, retrieved_skills: list[SkillMatch]) -> AgentPlan:
        task_plan = self.plan(intent_result.intent, command)
        skill_names = {match.skill.name for match in retrieved_skills}
        steps: list[SkillPlanStep] = []
        for step in task_plan.steps:
            skill_name, tool = self._legacy_tool_to_skill(step.tool, skill_names)
            steps.append(
                SkillPlanStep(
                    step_id=step.step_id,
                    name=step.name,
                    skill_name=skill_name,
                    tool=tool,
                    args={},
                    expected_output=step.name,
                    requires_confirmation=False,
                )
            )
        return AgentPlan(goal=task_plan.goal, intent=task_plan.intent, summary="fallback template plan", steps=steps)

    def _legacy_tool_to_skill(self, tool_name: str, skill_names: set[str]) -> tuple[str, str]:
        mapping = {
            "im.read_recent_messages": ("im.read_recent_messages", "im"),
            "llm.summarize_chat": ("local.create_artifact", "llm"),
            "llm.generate_doc": ("local.create_artifact", "llm"),
            "doc.create_doc": ("docs.create", "docs"),
            "llm.generate_slides": ("local.create_artifact", "llm"),
            "slides.create_slides": ("slides.create", "slides"),
            "llm.generate_speaker_notes": ("local.create_artifact", "llm"),
            "im.send_delivery_summary": ("im.send_message", "im"),
            "local.create_artifact": ("local.create_artifact", "local"),
        }
        skill, tool = mapping.get(tool_name, ("local.create_artifact", "local"))
        if skill not in skill_names and skill != "local.create_artifact":
            skill = "local.create_artifact"
            tool = "local"
        return skill, tool


class Planner:
    """LLM-first dynamic planner constrained by retrieved skills."""

    def __init__(self, llm_service: LLMService | None = None, registry: SkillRegistry | None = None) -> None:
        self.settings = get_settings()
        self.llm = llm_service or LLMService()
        self.registry = registry or SkillRegistry()
        self.fallback = TemplatePlanner()
        self.scene_planner = SceneRuntimePlanner()
        self.last_fallback_reason: str | None = None
        self.last_source = "template"

    async def plan(
        self,
        command: str,
        intent_result: IntentResult,
        retrieved_skills: list[SkillMatch],
        recent_messages: list[dict] | None = None,
        task_context: dict[str, Any] | None = None,
    ) -> AgentPlan:
        self.last_fallback_reason = None
        try:
            self.last_source = "scene_runtime"
            return self.scene_planner.plan(command, intent_result)
        except Exception as exc:
            self.last_fallback_reason = f"scene planner failed: {exc}"
            self.last_source = "fallback"

        self.last_source = "llm"
        if not self.settings.agent_use_llm_planner:
            self.last_fallback_reason = self.last_fallback_reason or "AGENT_USE_LLM_PLANNER=false"
            self.last_source = "template"
            return self.fallback.to_agent_plan(intent_result, command, retrieved_skills)
        prompt = build_planner_prompt(
            command,
            intent_result,
            retrieved_skills,
            recent_messages,
            task_context,
            self.registry,
            self.settings.demo_safe_mode,
        )
        text = await self.llm.chat_text("你是飞书办公 Agent 的 JSON 任务规划器。只输出 JSON。", prompt, json_mode=True)
        if not text:
            self.last_fallback_reason = self.llm.last_error or "LLM planner unavailable"
            self.last_source = "template"
            return self.fallback.to_agent_plan(intent_result, command, retrieved_skills)
        try:
            plan = parse_agent_plan(text)
            self.last_source = "llm"
            return self._repair_plan(plan, retrieved_skills)
        except AgentJSONParseError as exc:
            self.last_fallback_reason = str(exc)
            self.last_source = "template"
            return self.fallback.to_agent_plan(intent_result, command, retrieved_skills)

    def _repair_plan(self, plan: AgentPlan, retrieved_skills: list[SkillMatch]) -> AgentPlan:
        allowed = {match.skill.name: match.skill for match in retrieved_skills}
        repaired: list[SkillPlanStep] = []
        for index, step in enumerate(plan.steps, start=1):
            if step.skill_name not in allowed:
                continue
            skill = allowed[step.skill_name]
            if not step.step_id:
                step.step_id = f"s{index}"
            if step.skill_name != "local.create_artifact":
                step.tool = skill.domain
            elif step.tool not in {"llm", "local"}:
                step.tool = "local"
            step.requires_confirmation = step.requires_confirmation or skill.requires_confirmation
            repaired.append(step)
        repaired = self._ensure_context_and_content_steps(plan.intent, repaired, allowed)
        if not repaired:
            raise AgentJSONParseError("planner returned no executable steps with retrieved skills")
        for index, step in enumerate(repaired, start=1):
            step.step_id = f"s{index}"
        plan.steps = repaired
        return plan

    def _ensure_context_and_content_steps(
        self,
        intent: str,
        steps: list[SkillPlanStep],
        allowed: dict[str, Any],
    ) -> list[SkillPlanStep]:
        has_read = any(step.skill_name == "im.read_recent_messages" for step in steps)
        has_doc_llm = any(
            step.skill_name == "local.create_artifact" and step.tool == "llm" and self._is_doc_generation_step(step)
            for step in steps
        )
        has_slide_llm = any(
            step.skill_name == "local.create_artifact" and step.tool == "llm" and self._is_slide_generation_step(step)
            for step in steps
        )
        has_docs = any(step.skill_name == "docs.create" for step in steps)
        has_slides = any(step.skill_name == "slides.create" for step in steps)
        result = list(steps)
        if not has_read and "im.read_recent_messages" in allowed:
            result.insert(
                0,
                SkillPlanStep(
                    step_id="s0",
                    name="Read recent IM context",
                    skill_name="im.read_recent_messages",
                    tool="im",
                    args={"limit": 30},
                    expected_output="Recent chat messages",
                ),
            )
        if intent in {"generate_doc", "summarize_chat", "generate_doc_and_slides"} and has_docs and not has_doc_llm and "local.create_artifact" in allowed:
            insert_at = next((i for i, step in enumerate(result) if step.skill_name == "docs.create"), len(result))
            result.insert(
                insert_at,
                SkillPlanStep(
                    step_id="s0",
                    name="Generate document content",
                    skill_name="local.create_artifact",
                    tool="llm",
                    args={
                        "operation": "summary_document" if intent == "summarize_chat" else "document",
                        "instruction": "Generate a complete Markdown document from the user command and recent context.",
                    },
                    expected_output="Markdown document content",
                ),
            )
        if intent in {"generate_slides", "generate_doc_and_slides"} and has_slides and not has_slide_llm and "local.create_artifact" in allowed:
            insert_at = next((i for i, step in enumerate(result) if step.skill_name == "slides.create"), len(result))
            result.insert(
                insert_at,
                SkillPlanStep(
                    step_id="s0",
                    name="Generate slide content",
                    skill_name="local.create_artifact",
                    tool="llm",
                    args={"operation": "slides", "instruction": "Generate slide JSON from the available context."},
                    expected_output="Slide JSON",
                ),
            )
        return result

    def _is_doc_generation_step(self, step: SkillPlanStep) -> bool:
        text = self._step_text(step)
        return any(word in text for word in ["doc", "document", "markdown", "summary", "summarize", "文档", "总结"])

    def _is_slide_generation_step(self, step: SkillPlanStep) -> bool:
        text = self._step_text(step)
        return any(word in text for word in ["slide", "slides", "ppt", "presentation", "幻灯片", "演示"])

    def _step_text(self, step: SkillPlanStep) -> str:
        return " ".join(
            [
                step.name,
                step.expected_output or "",
                str(step.args.get("operation") or ""),
                str(step.args.get("instruction") or ""),
            ]
        ).lower()


class SceneRuntimePlanner:
    """Compose explainable A-F scenes and expose them as executable AgentPlan steps."""

    def __init__(self, scene_registry: SceneRegistry | None = None) -> None:
        self.scenes = scene_registry or SceneRegistry()

    def plan(self, command: str, intent_result: IntentResult) -> AgentPlan:
        scene_ids = self._compose_scene_ids(intent_result)
        steps = [
            self._scene_to_step(index, self.scenes.require(scene_id), command, intent_result)
            for index, scene_id in enumerate(scene_ids, start=1)
        ]
        return AgentPlan(
            goal=intent_result.primary_goal or intent_result.goal or command,
            intent=intent_result.intent,
            summary="Scene runtime plan: " + " -> ".join(scene_ids),
            steps=steps,
            scenes=scene_ids,
            plan_mode="scene_runtime",
            final_response_hint="Execute the composed scenes and report artifact links.",
        )

    def _compose_scene_ids(self, intent_result: IntentResult) -> list[str]:
        if intent_result.needs_clarification or intent_result.need_clarification:
            return ["clarify_requirement"]
        requested = set(intent_result.requested_outputs or [])
        scene_ids = list(intent_result.candidate_scenes or [])
        if "understand_and_plan" not in scene_ids:
            scene_ids.insert(0, "understand_and_plan")
        if "intent_entry" not in scene_ids:
            scene_ids.insert(0, "intent_entry")
        if "doc" in requested and "generate_doc" not in scene_ids and "edit_doc" not in scene_ids:
            scene_ids.append("generate_doc")
        if "slides" in requested:
            if "generate_slides" not in scene_ids:
                scene_ids.append("generate_slides")
            if "rehearse_slides" not in scene_ids:
                scene_ids.append("rehearse_slides")
        if "whiteboard" in requested and "generate_whiteboard" not in scene_ids:
            scene_ids.append("generate_whiteboard")
        if requested.intersection({"doc", "slides", "whiteboard", "summary"}) and "deliver_summary" not in scene_ids:
            scene_ids.append("deliver_summary")
        return self._order_with_dependencies(list(dict.fromkeys(scene_ids)))

    def _order_with_dependencies(self, scene_ids: list[str]) -> list[str]:
        ordered: list[str] = []

        def visit(scene_id: str) -> None:
            if scene_id in ordered:
                return
            scene = self.scenes.require(scene_id)
            for dep in scene.dependencies:
                if dep in scene_ids or not scene.optional:
                    visit(dep)
            ordered.append(scene_id)

        for scene_id in scene_ids:
            visit(scene_id)
        return ordered

    def _scene_to_step(self, index: int, scene: SceneSpec, command: str, intent_result: IntentResult) -> SkillPlanStep:
        return SkillPlanStep(
            step_id=f"s{index}",
            name=scene.name,
            skill_name="scene.runtime",
            tool="scene",
            args={"scene_id": scene.scene_id, "command": command, "requested_outputs": intent_result.requested_outputs},
            expected_output=", ".join(scene.output_keys),
            requires_confirmation=scene.needs_confirmation,
            scene_id=scene.scene_id,
            scene_name=scene.name,
            metadata={
                "scene_id": scene.scene_id,
                "scene_name": scene.name,
                "description": scene.description,
                "dependencies": scene.dependencies,
                "required_tools": scene.required_tools,
                "optional": scene.optional,
                "output_keys": scene.output_keys,
                "runtime": "scene",
            },
        )
