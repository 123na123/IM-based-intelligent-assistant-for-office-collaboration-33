import asyncio
import re
from copy import deepcopy
from typing import Any

from app.agent.tool_router import ToolRouter
from app.config import get_settings
from app.models.schemas import Artifact, TaskState
from app.services.message_context_service import build_llm_context
from app.services.task_service import task_service
from app.skills.schemas import AgentPlan, SkillPlanStep
from app.tools.whiteboard_tool import WhiteboardTool
from app.tools.tool_executor import ToolExecutor, ToolResult


class Executor:
    """Execute dynamic AgentPlan steps and keep legacy execution as fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.tools = ToolRouter()
        self.tool_executor = ToolExecutor()
        self.whiteboard_tool = WhiteboardTool()

    async def execute(self, task: TaskState, use_mock_messages: bool = True) -> None:
        task.status = "running"
        await task_service.persist_and_publish(task)
        agent_plan = self._load_agent_plan(task)
        if agent_plan:
            await self._execute_dynamic_plan(task, agent_plan, use_mock_messages)
        else:
            await self._execute_legacy(task, use_mock_messages)

    async def _execute_dynamic_plan(self, task: TaskState, agent_plan: AgentPlan, use_mock_messages: bool) -> None:
        total = max(len(agent_plan.steps), 1)
        task.context.setdefault("observations", {})
        task.context.setdefault("artifact_urls", [])
        try:
            for index, plan_step in enumerate(agent_plan.steps, start=1):
                task_step = self._task_step_for(task, plan_step.step_id)
                task_step.status = "running"
                stage = self._stage_name(plan_step)
                task.current_step = stage
                task.current_stage = stage
                task.progress = max(task.progress, int((index - 1) / total * 100))
                await task_service.log(task, f"[executor] running {plan_step.step_id} with skill {plan_step.skill_name}")
                if self._is_major_stage(plan_step):
                    self._maybe_push_progress(task)
                resolved = self._resolve_args(deepcopy(plan_step.args), task, task.context["observations"])
                if plan_step.tool == "scene" or plan_step.metadata.get("runtime") == "scene":
                    result = await self._execute_scene_step(task, plan_step, resolved, use_mock_messages)
                else:
                    result = await self.tool_executor.execute(
                        plan_step.skill_name,
                        plan_step.tool,
                        resolved,
                        task.context,
                        task.command,
                        task.chat_id,
                        use_mock_messages,
                    )
                task.context["observations"][plan_step.step_id] = result.model_dump(mode="json")
                await self._apply_result(task, plan_step, result)
                if not result.ok:
                    task_step.status = "failed"
                    task_step.detail = result.error or "tool failed"
                    task.error_message = result.error or "tool failed"
                    await task_service.log(task, f"[executor] step failed: {result.error}")
                    if not await self._fallback_after_failure(task, plan_step, result):
                        raise RuntimeError(result.error or f"step {plan_step.step_id} failed")
                else:
                    task_step.status = "done"
                    task.progress = max(task.progress, int(index / total * 100))
                    task_service.save_checkpoint(task, plan_step.step_id)
                    if isinstance(result.raw, dict) and result.raw.get("pause"):
                        task.status = "waiting_for_user"
                        task.current_step = stage
                        task.current_stage = stage
                        await task_service.persist_and_publish(task)
                        return
                    await task_service.log(task, f"完成：{plan_step.name}")
                await task_service.persist_and_publish(task)
                await asyncio.sleep(0.25)
            task.status = "completed"
            task.current_step = "成果已生成"
            task.current_stage = "成果已生成"
            task.progress = 100
            task_service.save_checkpoint(task, "task_completed")
            await task_service.persist_and_publish(task)
            self._maybe_push_progress(task, force=True)
        except Exception as exc:
            task.status = "failed"
            task.current_step = "任务失败"
            task.current_stage = "任务失败"
            task.error_message = str(exc)
            await task_service.log(task, f"任务失败：{exc}")
            await task_service.persist_and_publish(task)
            self._maybe_push_progress(task, force=True)

    async def _execute_scene_step(
        self,
        task: TaskState,
        step: SkillPlanStep,
        args: dict[str, Any],
        use_mock_messages: bool,
    ) -> ToolResult:
        scene_id = step.scene_id or args.get("scene_id") or step.metadata.get("scene_id")
        handlers = {
            "intent_entry": self._scene_intent_entry,
            "understand_and_plan": self._scene_understand_and_plan,
            "generate_doc": self._scene_generate_doc,
            "edit_doc": self._scene_generate_doc,
            "generate_whiteboard": self._scene_generate_whiteboard,
            "generate_slides": self._scene_generate_slides,
            "rehearse_slides": self._scene_rehearse_slides,
            "sync_multi_device": self._scene_sync_multi_device,
            "deliver_summary": self._scene_deliver_summary,
            "clarify_requirement": self._scene_clarify_requirement,
        }
        handler = handlers.get(str(scene_id))
        if not handler:
            return ToolResult(ok=False, error=f"unsupported scene: {scene_id}")
        await task_service.log(task, f"[scene] {scene_id}: {step.scene_name or step.name}")
        return await handler(task, step, args, use_mock_messages)

    async def _scene_intent_entry(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        return await self.tool_executor.execute(
            "im.read_recent_messages",
            "im",
            {"limit": 20},
            task.context,
            task.command,
            task.chat_id,
            use_mock_messages,
        )

    async def _scene_understand_and_plan(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        messages = task.context.get("messages", [])
        task.context["llm_context"] = task.context.get("llm_context") or build_llm_context(messages if isinstance(messages, list) else [], task.command)
        summary = await self.tool_executor.llm.summarize_chat(messages if isinstance(messages, list) else [], task.context.get("llm_context"))
        task.context["summary"] = summary
        task.context["planning_notes"] = {"requested_outputs": args.get("requested_outputs") or [], "source": "scene_runtime"}
        return ToolResult(ok=True, output=task.context["planning_notes"], raw=self.tool_executor._llm_raw())

    async def _scene_generate_doc(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        task.context["llm_context"] = task.context.get("llm_context") or build_llm_context(task.context.get("messages", []), task.command)
        markdown = await self.tool_executor.llm.generate_summary_doc(task.context.get("messages", []), task.command, task.context.get("llm_context"))
        if not markdown:
            markdown = await self.tool_executor.llm.generate_doc(str(task.context.get("summary") or task.command))
        task.context["doc_markdown"] = markdown
        title = self.tool_executor._title_from_markdown(markdown) or task.title or "AgentPilot Document"
        artifact = self.tool_executor.docs.create_doc(title, markdown)
        artifact.source_task_id = task.task_id
        task.context["current_doc_artifact_id"] = artifact.artifact_id
        return ToolResult(ok=True, output=markdown, artifact=artifact, url=artifact.url, raw=artifact.metadata)

    async def _scene_generate_whiteboard(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        instruction = "Generate a concise whiteboard or flowchart spec in Mermaid markdown."
        spec = await self.tool_executor.llm.generate_structured_content(task.command, instruction, task.context)
        task.context["whiteboard_spec"] = spec
        artifact = self.tool_executor.local.save_markdown("Whiteboard flow spec", spec, "whiteboard")
        artifact.source_task_id = task.task_id
        task.context["current_whiteboard_artifact_id"] = artifact.artifact_id
        return ToolResult(ok=True, output=spec, artifact=artifact, url=artifact.url, raw={"provider": self.tool_executor.llm.last_provider})

    async def _scene_generate_slides(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        source = str(task.context.get("doc_markdown") or task.context.get("summary") or task.context.get("llm_context") or task.command)
        slides = await self.tool_executor.llm.generate_slides(source)
        task.context["slides"] = slides
        task.context["slide_deck"] = slides
        title = str(slides.get("title") if isinstance(slides, dict) else "") or f"{task.title} PPT"
        artifact = self.tool_executor.slides.create_slides(title, slides)
        artifact.source_task_id = task.task_id
        artifact.metadata["slides"] = slides
        artifact.metadata["slide_deck"] = slides
        task.context["current_slide_artifact_id"] = artifact.artifact_id
        whiteboard = self.whiteboard_tool.create_from_slide_deck(slides)
        if whiteboard:
            whiteboard.source_task_id = task.task_id
            await task_service.add_artifact(task, whiteboard)
            task.context["current_whiteboard_artifact_id"] = whiteboard.artifact_id
        return ToolResult(ok=True, output=slides, artifact=artifact, url=artifact.url, raw=artifact.metadata)

    async def _scene_rehearse_slides(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        slides = task.context.get("slides") or task.context.get("slide_deck") or {}
        notes = await self.tool_executor.llm.generate_speaker_notes(slides)
        task.context["speaker_notes"] = notes
        artifact = self.tool_executor.local.save_markdown("Speaker notes", notes, "speaker_notes")
        artifact.source_task_id = task.task_id
        return ToolResult(ok=True, output=notes, artifact=artifact, url=artifact.url, raw=self.tool_executor._llm_raw())

    async def _scene_sync_multi_device(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        sync_state = {"workspace_id": task.workspace_id, "chat_id": task.chat_id, "artifact_urls": task.context.get("artifact_urls", [])}
        task.context["sync_state"] = sync_state
        return ToolResult(ok=True, output=sync_state, raw={"synced": True})

    async def _scene_deliver_summary(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        text = self._delivery_text(task)
        task.context["delivery_summary"] = text
        if self.tool_executor.settings.demo_safe_mode or not task.chat_id:
            artifact = self.tool_executor.local.save_markdown("Delivery preview", text, "message_preview")
            artifact.source_task_id = task.task_id
            return ToolResult(ok=True, output=text, artifact=artifact, url=artifact.url, raw={"demo_safe_mode": True})
        result = self.tool_executor.im.send_text(task.chat_id, text)
        return ToolResult(ok=bool(result.get("ok")), output=text, error=result.get("fallback_message"), raw=result)

    async def _scene_clarify_requirement(self, task: TaskState, step: SkillPlanStep, args: dict[str, Any], use_mock_messages: bool) -> ToolResult:
        question = str(task.context.get("clarification_question") or "请补充你希望生成的成果类型，例如文档、PPT、白板流程图或发送摘要。")
        task.context["clarification_question"] = question
        await task_service.log(task, f"[clarify] {question}")
        return ToolResult(ok=True, output=question, raw={"pause": True})

    def _delivery_text(self, task: TaskState) -> str:
        artifacts = [artifact for artifact in task.artifacts if artifact.url and artifact.artifact_type in {"doc", "slides", "whiteboard", "speaker_notes"}]
        labels = {"doc": "文档", "slides": "PPT", "whiteboard": "白板", "speaker_notes": "讲稿"}
        parts = [f"{labels.get(item.artifact_type, item.artifact_type)} v{item.version}: {item.url}" for item in artifacts]
        if parts:
            return f"AgentPilot 已完成：{task.title}。 " + " | ".join(parts)
        return f"AgentPilot 已完成：{task.title}。请在 Dashboard 查看任务详情。"

    def _stage_name(self, step: SkillPlanStep) -> str:
        scene_id = step.scene_id or step.metadata.get("scene_id")
        skill_name = step.skill_name
        if scene_id == "understand_and_plan":
            return "正在理解需求 / 生成任务计划"
        if scene_id in {"generate_doc", "edit_doc"} or skill_name in {"docs.create", "llm.generate_doc", "llm.generate_summary_doc"}:
            return "正在生成飞书文档"
        if scene_id == "generate_slides" or skill_name == "slides.create":
            return "正在生成 PPT"
        if scene_id == "generate_whiteboard":
            return "正在生成白板"
        if scene_id == "rehearse_slides":
            return "正在生成讲稿"
        if scene_id in {"sync_multi_device", "deliver_summary"} or skill_name == "im.send_message":
            return "正在上传或发送成果"
        return step.scene_name or step.name

    def _is_major_stage(self, step: SkillPlanStep) -> bool:
        scene_id = step.scene_id or step.metadata.get("scene_id")
        return scene_id in {
            "understand_and_plan",
            "generate_doc",
            "edit_doc",
            "generate_slides",
            "generate_whiteboard",
            "rehearse_slides",
            "sync_multi_device",
            "deliver_summary",
        } or step.skill_name in {"docs.create", "slides.create", "im.send_message"}

    def _maybe_push_progress(self, task: TaskState, force: bool = False) -> None:
        if not (self.settings.agentpilot_feishu_progress_push and task.chat_id and task.trigger_source == "im"):
            return
        sent = task.context.setdefault("progress_push_sent", [])
        key = f"{task.status}:{task.current_stage}:{task.progress}"
        if not force and (key in sent or len(sent) >= 6):
            return
        sent.append(key)
        task_service.push_progress_to_feishu(task)

    async def _apply_result(self, task: TaskState, step: SkillPlanStep, result: ToolResult) -> None:
        if result.artifact:
            result.artifact.source_step_id = step.step_id
            await task_service.add_artifact(task, result.artifact)
            task.context.setdefault("artifact_urls", []).append(result.artifact.url)
        if result.url and result.url not in task.context.setdefault("artifact_urls", []):
            task.context["artifact_urls"].append(result.url)
        if step.tool == "llm":
            provider = (result.raw or {}).get("provider")
            if provider == "llm":
                await task_service.log(task, "LLM 调用成功：使用真实大模型")
            elif provider == "mock":
                reason = (result.raw or {}).get("error") or "unknown reason"
                await task_service.log(task, f"LLM 回退：使用 MockLLM，原因：{reason}")
        if step.skill_name == "im.send_message" and (result.raw or {}).get("demo_safe_mode"):
            await task_service.log(task, "[policy] DEMO_SAFE_MODE enabled, im.send_message converted to preview artifact")
        if step.skill_name == "docs.create":
            if result.artifact and result.artifact.metadata.get("provider") == "lark":
                await task_service.log(task, f"飞书文档创建成功：{result.url}")
            elif result.artifact:
                await task_service.log(task, f"飞书文档创建失败，已 fallback：{result.artifact.metadata.get('fallback_reason')}")

        if step.skill_name == "slides.create":
            if result.artifact and result.artifact.metadata.get("provider") == "lark":
                await task_service.log(task, f"Feishu Slides created: {result.url}")
            elif result.artifact:
                await task_service.log(task, f"Feishu Slides fallback: {result.artifact.metadata.get('fallback_reason')}")
                await self._log_cli_error(task, result.artifact.metadata)

    async def _log_cli_error(self, task: TaskState, metadata: dict[str, Any]) -> None:
        cli = metadata.get("cli") or metadata.get("create_cli") or {}
        if not isinstance(cli, dict):
            return
        stderr = str(cli.get("stderr") or "").strip()
        stdout = str(cli.get("stdout") or "").strip()
        detail = stderr or stdout
        if detail:
            await task_service.log(task, f"[lark-cli] {detail[-500:]}")

    async def _fallback_after_failure(self, task: TaskState, step: SkillPlanStep, result: ToolResult) -> bool:
        if step.skill_name in {"docs.create", "slides.create", "im.send_message", "sheets.create", "tasks.create"}:
            artifact = self.tool_executor.local.save_markdown(
                f"{step.name}失败预览",
                f"# {step.name}失败预览\n\n错误：{result.error}\n\n上下文：\n{task.context.get('summary', '')}",
                "fallback_error",
            )
            await task_service.add_artifact(task, artifact)
            await task_service.log(task, f"[fallback] {step.skill_name} failed, generated local preview")
            return True
        return False

    def _load_agent_plan(self, task: TaskState) -> AgentPlan | None:
        raw = task.context.get("agent_plan")
        if not raw:
            return None
        try:
            return AgentPlan.model_validate(raw)
        except Exception:
            return None

    def _task_step_for(self, task: TaskState, step_id: str):
        for step in task.steps:
            if step.step_id == step_id:
                return step
        raise KeyError(f"task step not found: {step_id}")

    def _resolve_args(self, value: Any, task: TaskState, observations: dict[str, Any]) -> Any:
        if isinstance(value, str):
            return self._resolve_string(value, task, observations)
        if isinstance(value, dict):
            return {key: self._resolve_args(item, task, observations) for key, item in value.items()}
        if isinstance(value, list):
            return [self._resolve_args(item, task, observations) for item in value]
        return value

    def _resolve_string(self, text: str, task: TaskState, observations: dict[str, Any]) -> str:
        replacements = {"chat_id": task.chat_id or ""}
        for step_id, result in observations.items():
            replacements[f"{step_id}.output"] = result.get("output") if isinstance(result, dict) else ""
            replacements[f"{step_id}.url"] = result.get("url") if isinstance(result, dict) else ""
        for key, value in replacements.items():
            if not isinstance(value, str):
                value = str(value)
            text = text.replace("${" + key + "}", value)
        return text

    async def _execute_legacy(self, task: TaskState, use_mock_messages: bool) -> None:
        """Legacy bridge: synthesize a template plan and execute it dynamically."""

        from app.agent.planner import TemplatePlanner
        from app.skills.registry import SkillRegistry
        from app.skills.schemas import IntentResult
        from app.skills.schemas import SkillMatch

        intent = task.intent or "generate_doc"
        registry = SkillRegistry()
        matches = [SkillMatch(skill=skill, score=1.0, reason="legacy fallback") for skill in registry.list_all()]
        plan = TemplatePlanner().to_agent_plan(
            IntentResult(intent=intent, confidence=0.5, goal=task.title or task.command, raw_command=task.command),
            task.command,
            matches,
        )
        task.context["agent_plan"] = plan.model_dump(mode="json")
        from app.models.schemas import TaskStep

        task.steps = [
            TaskStep(
                step_id=step.step_id,
                name=step.name,
                tool=step.tool,
                metadata={"skill_name": step.skill_name, "args": step.args, "expected_output": step.expected_output},
            )
            for step in plan.steps
        ]
        await task_service.log(task, "[executor] legacy task missing agent_plan, synthesized template plan")
        await self._execute_dynamic_plan(task, plan, use_mock_messages)
