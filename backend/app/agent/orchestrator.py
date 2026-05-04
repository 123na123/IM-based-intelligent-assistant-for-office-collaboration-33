import asyncio
import uuid
from typing import Any

from app.agent.executor import Executor
from app.agent.intent_router import IntentRouter
from app.agent.planner import Planner
from app.config import get_settings
from app.models.schemas import TaskState, TaskStep
from app.services.llm_service import LLMService
from app.services.task_service import task_service
from app.skills.registry import SkillRegistry
from app.skills.retriever import SkillRetriever
from app.skills.schemas import AgentPlan, SkillMatch
from app.tools.doc_tool import LarkDocTool
from app.tools.local_artifact_tool import LocalArtifactTool
from app.tools.slide_tool import LarkSlideTool


class Orchestrator:
    """Entry point for command -> intent -> skills -> plan -> execution."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.registry = SkillRegistry()
        self.intent_router = IntentRouter()
        self.skill_retriever = SkillRetriever(self.registry)
        self.planner = Planner(registry=self.registry)
        self.executor = Executor()
        self.llm = LLMService()
        self.doc_tool = LarkDocTool()
        self.slide_tool = LarkSlideTool()
        self.local = LocalArtifactTool()

    async def start_task(
        self,
        command: str,
        chat_id: str | None = None,
        use_mock_messages: bool = True,
        recent_messages: list[dict[str, Any]] | None = None,
    ) -> TaskState:
        recent_messages = recent_messages or []
        task = TaskState(
            task_id=uuid.uuid4().hex,
            title=(command[:48] + "...") if len(command) > 48 else command,
            command=command,
            chat_id=chat_id,
            status="running",
            current_step="intent routing",
            progress=1,
            steps=self._bootstrap_steps(),
            context={"event_recent_messages": recent_messages, "goal": command},
        )
        task_service.create(task)
        await task_service.log(task, "[task] created; starting intent routing")
        asyncio.create_task(self._prepare_and_execute(task, use_mock_messages, recent_messages))
        return task

    async def _prepare_and_execute(
        self,
        task: TaskState,
        use_mock_messages: bool,
        recent_messages: list[dict[str, Any]],
    ) -> None:
        command = task.command
        try:
            self._set_step(task, "prepare_intent", "running")
            task.current_step = "intent routing"
            task.progress = max(task.progress, 3)
            await task_service.persist_and_publish(task)

            intent_result = await self.intent_router.route(command, recent_messages, {})
            task.title = intent_result.goal
            task.intent = intent_result.intent
            task.context["intent_result"] = intent_result.model_dump(mode="json")
            self._set_step(task, "prepare_intent", "done")
            task.progress = max(task.progress, 10)
            await task_service.log(
                task,
                f"[router] source={self.intent_router.last_source} intent={intent_result.intent} "
                f"confidence={intent_result.confidence:.2f} goal={intent_result.goal}",
            )
            if self.intent_router.last_fallback_reason:
                await task_service.log(task, f"[router] fallback: {self.intent_router.last_fallback_reason}")

            if intent_result.need_clarification:
                self._set_step(task, "prepare_skills", "done")
                self._set_step(task, "prepare_plan", "done")
                task.status = "completed"
                task.current_step = "clarification required"
                task.progress = 100
                task.context["clarification_question"] = intent_result.clarification_question
                await task_service.log(task, f"[router] clarification required: {intent_result.clarification_question}")
                await task_service.persist_and_publish(task)
                return

            self._set_step(task, "prepare_skills", "running")
            task.current_step = "skill retrieval"
            task.progress = max(task.progress, 12)
            await task_service.persist_and_publish(task)
            retrieved = self.skill_retriever.retrieve(
                command,
                intent_result,
                recent_messages,
                top_k=self.settings.agent_max_skills,
            )
            task.context["retrieved_skills"] = [self._match_to_context(item) for item in retrieved]
            self._set_step(task, "prepare_skills", "done")
            task.progress = max(task.progress, 16)
            await task_service.log(task, "[skills] selected: " + ", ".join(match.skill.name for match in retrieved))

            self._set_step(task, "prepare_plan", "running")
            task.current_step = "planning"
            task.progress = max(task.progress, 18)
            await task_service.persist_and_publish(task)
            agent_plan = await self.planner.plan(command, intent_result, retrieved, recent_messages, {})
            task.title = agent_plan.goal
            task.intent = agent_plan.intent
            task.steps = task.steps + self._steps_from_plan(agent_plan)
            task.context.update(
                {
                    "retrieved_skills": [self._match_to_context(item) for item in retrieved],
                    "agent_plan": agent_plan.model_dump(mode="json"),
                    "event_recent_messages": recent_messages,
                    "goal": agent_plan.goal,
                }
            )
            self._set_step(task, "prepare_plan", "done")
            task.progress = max(task.progress, 22)
            await task_service.log(task, f"[planner] source={self.planner.last_source} generated {len(agent_plan.steps)} dynamic steps")
            if self.planner.last_fallback_reason:
                await task_service.log(task, f"[planner] fallback: {self.planner.last_fallback_reason}")

            await self.executor.execute(task, use_mock_messages)
        except Exception as exc:
            task.status = "failed"
            task.current_step = "preparation failed"
            for step in task.steps:
                if step.step_id.startswith("prepare_") and step.status == "running":
                    step.status = "failed"
                    step.detail = str(exc)
            await task_service.log(task, f"[agent] preparation failed: {exc}")
            await task_service.persist_and_publish(task)

    async def handle_followup_command(self, task_id: str, command: str) -> TaskState | None:
        task = task_service.get(task_id)
        if not task:
            return None
        intent_result = await self.intent_router.route(command, task.context.get("event_recent_messages", []), task.context)
        await task_service.log(task, f"[followup] received command; intent={intent_result.intent}")
        if intent_result.intent == "query_progress":
            done = len([s for s in task.steps if s.status == "done"])
            await task_service.log(task, f"[followup] current progress={task.progress}%; done steps={done}/{len(task.steps)}")
        elif intent_result.intent == "modify_doc":
            markdown = task.context.get("doc_markdown", "")
            updated = await self.llm.modify_doc(markdown, command)
            task.context["doc_markdown"] = updated
            current = next((a for a in task.artifacts if a.artifact_type == "doc"), None)
            artifact = self.doc_tool.overwrite_doc(current.url if current else "", updated)
            await task_service.add_artifact(task, artifact)
            await task_service.log(task, "[followup] document updated from natural-language command")
        elif intent_result.intent == "modify_slides":
            slides = await self.llm.modify_slides(task.context.get("slides", {}), command)
            task.context["slides"] = slides
            current = next((a for a in task.artifacts if a.artifact_type == "slides"), None)
            artifact = self.slide_tool.update_slide(current.url if current else "", 5, command, slides)
            await task_service.add_artifact(task, artifact)
            notes = await self.llm.generate_speaker_notes(slides)
            task.context["speaker_notes"] = notes
            await task_service.add_artifact(task, self.local.save_markdown("speaker notes updated", notes, "speaker_notes"))
            await task_service.log(task, "[followup] slides and speaker notes updated")
        else:
            await task_service.log(task, "[followup] command recorded; dynamic replanning is not enabled yet")
        await task_service.persist_and_publish(task)
        return task

    def _steps_from_plan(self, plan: AgentPlan) -> list[TaskStep]:
        return [
            TaskStep(
                step_id=step.step_id,
                name=step.name,
                tool=step.tool,
                metadata={
                    "skill_name": step.skill_name,
                    "args": step.args,
                    "expected_output": step.expected_output,
                    "requires_confirmation": step.requires_confirmation,
                },
            )
            for step in plan.steps
        ]

    def _bootstrap_steps(self) -> list[TaskStep]:
        return [
            TaskStep(step_id="prepare_intent", name="Intent routing", tool="agent.intent_router", status="running"),
            TaskStep(step_id="prepare_skills", name="Skill retrieval", tool="agent.skill_retriever"),
            TaskStep(step_id="prepare_plan", name="Planning", tool="agent.planner"),
        ]

    def _set_step(self, task: TaskState, step_id: str, status: str, detail: str = "") -> None:
        for step in task.steps:
            if step.step_id == step_id:
                step.status = status
                if detail:
                    step.detail = detail
                return

    def _match_to_context(self, match: SkillMatch) -> dict[str, Any]:
        return {"skill": match.skill.model_dump(mode="json"), "score": match.score, "reason": match.reason}


orchestrator = Orchestrator()
