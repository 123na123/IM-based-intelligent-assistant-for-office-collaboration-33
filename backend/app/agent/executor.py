import asyncio
import re
from copy import deepcopy
from typing import Any

from app.agent.tool_router import ToolRouter
from app.models.schemas import Artifact, TaskState
from app.services.task_service import task_service
from app.skills.schemas import AgentPlan, SkillPlanStep
from app.tools.tool_executor import ToolExecutor, ToolResult


class Executor:
    """Execute dynamic AgentPlan steps and keep legacy execution as fallback."""

    def __init__(self) -> None:
        self.tools = ToolRouter()
        self.tool_executor = ToolExecutor()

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
                task.current_step = plan_step.name
                task.progress = max(task.progress, int((index - 1) / total * 100))
                await task_service.log(task, f"[executor] running {plan_step.step_id} with skill {plan_step.skill_name}")
                resolved = self._resolve_args(deepcopy(plan_step.args), task, task.context["observations"])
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
                    await task_service.log(task, f"[executor] step failed: {result.error}")
                    if not await self._fallback_after_failure(task, plan_step, result):
                        raise RuntimeError(result.error or f"step {plan_step.step_id} failed")
                else:
                    task_step.status = "done"
                    task.progress = max(task.progress, int(index / total * 100))
                    task_service.save_checkpoint(task, plan_step.step_id)
                    await task_service.log(task, f"完成：{plan_step.name}")
                await task_service.persist_and_publish(task)
                await asyncio.sleep(0.25)
            task.status = "completed"
            task.current_step = "任务完成"
            task.progress = 100
            task_service.save_checkpoint(task, "task_completed")
            await task_service.persist_and_publish(task)
        except Exception as exc:
            task.status = "failed"
            task.current_step = "任务失败"
            await task_service.log(task, f"任务失败：{exc}")
            await task_service.persist_and_publish(task)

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
