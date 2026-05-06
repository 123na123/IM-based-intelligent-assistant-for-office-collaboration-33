import asyncio
import uuid
from typing import Any

from app.agent.executor import Executor
from app.agent.intent_router import IntentRouter
from app.agent.planner import Planner
from app.config import get_settings
from app.models.schemas import TaskState, TaskStep, WorkspaceState
from app.services.llm_service import LLMService
from app.services.task_service import task_service
from app.skills.registry import SkillRegistry
from app.skills.retriever import SkillRetriever
from app.skills.schemas import AgentPlan, SkillMatch
from app.tools.doc_tool import LarkDocTool
from app.tools.im_tool import LarkIMTool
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
        self.im_tool = LarkIMTool()
        self.local = LocalArtifactTool()

    async def start_task(
        self,
        command: str,
        chat_id: str | None = None,
        use_mock_messages: bool = True,
        recent_messages: list[dict[str, Any]] | None = None,
        trigger_source: str | None = None,
        parent_task_id: str | None = None,
        user_id: str | None = None,
    ) -> TaskState:
        recent_messages = recent_messages or []
        workspace = self._workspace_for_chat(chat_id, command) if chat_id else None
        context = {"event_recent_messages": recent_messages, "goal": command}
        if workspace:
            context.update(workspace.memory)
        task = TaskState(
            task_id=uuid.uuid4().hex,
            title=(command[:48] + "...") if len(command) > 48 else command,
            command=command,
            chat_id=chat_id,
            user_id=user_id,
            workspace_id=workspace.workspace_id if workspace else None,
            parent_task_id=parent_task_id,
            trigger_source=trigger_source or ("im" if chat_id and not use_mock_messages else "web"),
            status="running",
            current_step="intent routing",
            current_stage="任务已接收",
            progress=1,
            steps=self._bootstrap_steps(),
            context=context,
        )
        task_service.create(task)
        if chat_id:
            task_service.bind_task_to_session(chat_id, task.task_id)
        if workspace:
            workspace.active_task_id = task.task_id
            if task.task_id not in workspace.task_ids:
                workspace.task_ids.append(task.task_id)
            task_service.save_workspace(workspace)
        task_service.save_checkpoint(task, "task_created")
        await task_service.log(task, "[task] created; starting intent routing")
        if self._should_push_progress(task):
            task_service.push_progress_to_feishu(task)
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
            await task_service.update_task_progress(
                task,
                "正在理解需求 / 识别意图",
                max(task.progress, 3),
                push_to_feishu=self._should_push_progress(task),
            )

            intent_result = await self.intent_router.route(command, recent_messages, {})
            task.title = intent_result.goal
            task.intent = intent_result.intent
            task.context["intent_result"] = intent_result.model_dump(mode="json")
            self._set_step(task, "prepare_intent", "done")
            task.progress = max(task.progress, 10)
            task_service.save_checkpoint(task, "prepare_intent")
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
            await task_service.update_task_progress(task, "正在匹配可用能力", max(task.progress, 12))
            retrieved = self.skill_retriever.retrieve(
                command,
                intent_result,
                recent_messages,
                top_k=self.settings.agent_max_skills,
            )
            task.context["retrieved_skills"] = [self._match_to_context(item) for item in retrieved]
            self._set_step(task, "prepare_skills", "done")
            task.progress = max(task.progress, 16)
            task_service.save_checkpoint(task, "prepare_skills")
            await task_service.log(task, "[skills] selected: " + ", ".join(match.skill.name for match in retrieved))

            self._set_step(task, "prepare_plan", "running")
            await task_service.update_task_progress(task, "正在生成任务计划", max(task.progress, 18))
            agent_plan = await self.planner.plan(command, intent_result, retrieved, recent_messages, task.context)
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
            task.current_stage = "已生成任务计划"
            task.current_step = "已生成任务计划"
            task_service.save_checkpoint(task, "prepare_plan")
            await task_service.log(task, f"[planner] source={self.planner.last_source} generated {len(agent_plan.steps)} dynamic steps")
            if self.planner.last_fallback_reason:
                await task_service.log(task, f"[planner] fallback: {self.planner.last_fallback_reason}")

            await self.executor.execute(task, use_mock_messages)
        except Exception as exc:
            task.status = "failed"
            task.current_step = "preparation failed"
            task.current_stage = "任务准备失败"
            task.error_message = str(exc)
            for step in task.steps:
                if step.step_id.startswith("prepare_") and step.status == "running":
                    step.status = "failed"
                    step.detail = str(exc)
            await task_service.log(task, f"[agent] preparation failed: {exc}")
            await task_service.persist_and_publish(task)
            if self._should_push_progress(task):
                task_service.push_progress_to_feishu(task)

    async def handle_followup_command(self, task_id: str, command: str) -> TaskState | None:
        task = task_service.get(task_id)
        if not task:
            return None
        base_status = task.status
        base_trigger_source = task.trigger_source
        await task_service.log(task, f"[followup] accepted command: {command[:120]}")
        await self._followup_progress(task, "已收到补充指令", 82, status="running", push=True)
        self._merge_workspace_memory(task)
        task_service.save_checkpoint(task, "before_followup")
        await self._followup_progress(task, "正在理解补充指令", 84)
        intent_result = await self.intent_router.route(command, task.context.get("event_recent_messages", []), task.context)
        followup_type = self._followup_type(command, intent_result.intent)
        await task_service.log(task, f"[followup] received command; intent={intent_result.intent}; type={followup_type}")
        if self._should_wait_for_base_task(task, followup_type, base_status, base_trigger_source):
            task = await self._wait_for_base_task(task.task_id, followup_type)
            if not task:
                return None
            self._merge_workspace_memory(task)
            task_service.save_checkpoint(task, "before_followup_after_base_task")
            await task_service.log(task, f"[followup] applying queued command after base task status={task.status}")
        if followup_type == "query_progress":
            done = len([s for s in task.steps if s.status == "done"])
            await task_service.log(task, f"[followup] current progress={task.progress}%; done steps={done}/{len(task.steps)}")
        elif followup_type == "modify_doc":
            current = self._latest_artifact(task, "doc")
            markdown = current.content if current and current.content else task.context.get("doc_markdown", "")
            await task_service.log(task, f"[followup] generating document version {(current.version if current else 0) + 1}")
            await self._followup_progress(task, "正在修改文档内容", 88, push=True)
            updated = await self.llm.modify_doc(markdown, command)
            task.context["doc_markdown"] = updated
            title = f"{(current.title if current else task.title) or 'Document'} v{(current.version if current else 0) + 1}"
            await task_service.log(task, "[followup] creating document artifact")
            await self._followup_progress(task, "正在创建新版飞书文档", 94)
            artifact = self.doc_tool.create_doc(title, updated)
            artifact.parent_artifact_id = current.artifact_id if current else None
            artifact.source_task_id = task.task_id
            await task_service.add_artifact(task, artifact)
            await task_service.log(task, f"[followup] document version {artifact.version} created")
            await self._followup_progress(task, "文档已更新", 100, status="completed", artifact_url=artifact.url, push=True)
        elif followup_type == "modify_slides":
            current = self._latest_artifact(task, "slides")
            if current is None:
                await self._followup_progress(task, "正在基于文档生成新版 PPT", 88, push=True)
                artifact = await self._regenerate_slides_from_doc(task)
                await task_service.log(task, f"[followup] no existing slides found; created slides version {artifact.version}")
                task.trigger_source = "followup"
                task_service.save_checkpoint(task, "after_followup")
                await self._followup_progress(task, "PPT 已更新", 100, status="completed", artifact_url=artifact.url, push=True)
                return task
            base_slides = current.metadata.get("slides") if current else task.context.get("slides", {})
            await self._followup_progress(task, "正在修改 PPT 内容", 88, push=True)
            slides = await self.llm.modify_slides(base_slides or {}, command)
            task.context["slides"] = slides
            await self._followup_progress(task, "正在创建新版 PPT", 94)
            artifact = self.slide_tool.update_slide(current.url if current else "", 5, command, slides)
            artifact.parent_artifact_id = current.artifact_id if current else None
            artifact.source_task_id = task.task_id
            await task_service.add_artifact(task, artifact)
            await self._followup_progress(task, "正在更新讲稿", 96)
            notes = await self.llm.generate_speaker_notes(slides)
            task.context["speaker_notes"] = notes
            notes_artifact = self.local.save_markdown("speaker notes updated", notes, "speaker_notes")
            notes_artifact.source_task_id = task.task_id
            await task_service.add_artifact(task, notes_artifact)
            await task_service.log(task, f"[followup] slides version {artifact.version} and speaker notes updated")
            await self._followup_progress(task, "PPT 已更新", 100, status="completed", artifact_url=artifact.url, push=True)
        elif followup_type == "regenerate_slides_from_doc":
            await self._followup_progress(task, "正在基于当前文档重新生成 PPT", 88, push=True)
            artifact = await self._regenerate_slides_from_doc(task)
            await task_service.log(task, f"[followup] regenerated slides version {artifact.version} from current document")
            await self._followup_progress(task, "PPT 已重新生成", 100, status="completed", artifact_url=artifact.url, push=True)
        elif followup_type == "deliver":
            await self._followup_progress(task, "正在发送成果到飞书群", 94, push=True)
            await self._deliver_to_chat(task)
            await self._followup_progress(task, "成果已发送", 100, status="completed", push=True)
        else:
            await task_service.log(task, "[followup] command recorded; dynamic replanning is not enabled yet")
        task.trigger_source = "followup"
        task_service.save_checkpoint(task, "after_followup")
        await task_service.persist_and_publish(task)
        return task

    async def resume_task(self, task_id: str, command: str = "") -> TaskState | None:
        task = task_service.get(task_id)
        if not task:
            return None
        task.status = "running"
        task.current_step = "resumed"
        await task_service.log(task, f"[resume] resumed waiting task with command: {command}")
        task_service.save_checkpoint(task, "resume")
        await task_service.persist_and_publish(task)
        return task

    def _steps_from_plan(self, plan: AgentPlan) -> list[TaskStep]:
        return [
            TaskStep(
                step_id=step.step_id,
                name=step.name,
                tool=step.tool,
                scene_id=step.scene_id,
                scene_name=step.scene_name,
                metadata={
                    "skill_name": step.skill_name,
                    "args": step.args,
                    "expected_output": step.expected_output,
                    "requires_confirmation": step.requires_confirmation,
                    "scene_id": step.scene_id,
                    "scene_name": step.scene_name,
                    "plan_mode": plan.plan_mode,
                    **step.metadata,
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

    def _workspace_for_chat(self, chat_id: str | None, command: str) -> WorkspaceState | None:
        if not chat_id:
            return None
        session = task_service.get_or_create_session(chat_id)
        workspace = task_service.get_workspace(session.workspace_id) if session.workspace_id else None
        if not workspace:
            workspace = task_service.find_latest_workspace_by_chat_id(chat_id)
        if not workspace:
            workspace = WorkspaceState(
                workspace_id=uuid.uuid4().hex,
                chat_id=chat_id,
                title=(command[:60] + "...") if len(command) > 60 else command,
            )
        session.workspace_id = workspace.workspace_id
        task_service.save_session(session)
        task_service.save_workspace(workspace)
        return workspace

    def _merge_workspace_memory(self, task: TaskState) -> None:
        if not task.workspace_id:
            return
        workspace = task_service.get_workspace(task.workspace_id)
        if workspace:
            task.context = {**workspace.memory, **task.context}

    def _latest_artifact(self, task: TaskState, artifact_type: str):
        matches = [artifact for artifact in task.artifacts if artifact.artifact_type == artifact_type]
        if matches:
            return max(matches, key=lambda item: item.version)
        return None

    def _followup_type(self, command: str, intent: str) -> str:
        text = command.lower()
        if intent == "query_progress" or any(word in text for word in ["progress", "进度", "怎么样", "到哪"]):
            return "query_progress"
        if any(word in text for word in ["发到群", "发送", "send", "deliver", "交付"]):
            return "deliver"
        if ("ppt" in text or "slide" in text or "幻灯片" in text) and any(word in text for word in ["重新", "基于文档", "from doc", "regenerate"]):
            return "regenerate_slides_from_doc"
        if intent == "modify_slides" or any(word in text for word in ["ppt", "slide", "幻灯片", "补一页", "加一页"]):
            return "modify_slides"
        if intent == "modify_doc" or any(word in text for word in ["文档", "正式", "改", "润色", "补充"]):
            return "modify_doc"
        return intent

    def _followup_type(self, command: str, intent: str) -> str:
        text = command.lower()
        if intent == "query_progress" or self._contains_any(text, ["progress", "\u8fdb\u5ea6", "\u600e\u4e48\u6837", "\u5230\u54ea"]):
            return "query_progress"
        if self._contains_any(text, ["send", "deliver", "\u53d1\u5230\u7fa4", "\u53d1\u7fa4", "\u53d1\u9001", "\u6210\u679c\u53d1", "\u4ea4\u4ed8"]):
            return "deliver"
        if self._contains_any(text, ["ppt", "slide", "\u5e7b\u706f\u7247"]) and self._contains_any(text, ["\u91cd\u65b0", "\u57fa\u4e8e\u6587\u6863", "\u5f53\u524d\u6587\u6863", "from doc", "regenerate", "\u751f\u6210"]):
            return "regenerate_slides_from_doc"
        if intent == "modify_slides" or self._contains_any(text, ["ppt", "slide", "\u5e7b\u706f\u7247", "\u8865\u4e00\u9875", "\u52a0\u4e00\u9875"]):
            return "modify_slides"
        if intent == "modify_doc" or self._contains_any(text, [
            "\u6587\u6863",
            "\u6b63\u5f0f",
            "\u4fee\u6539",
            "\u6539",
            "\u6da6\u8272",
            "\u8865\u5145",
            "\u5220\u9664",
            "\u5220\u6389",
            "\u79fb\u9664",
            "\u53bb\u6389",
            "\u6dfb\u52a0",
            "\u65b0\u589e",
            "\u52a0\u4e0a",
        ]):
            return "modify_doc"
        return intent

    def _contains_any(self, text: str, keywords: list[str]) -> bool:
        return any(keyword in text for keyword in keywords)

    def _should_wait_for_base_task(
        self,
        task: TaskState,
        followup_type: str,
        base_status: str,
        base_trigger_source: str | None,
    ) -> bool:
        # Follow-up progress temporarily marks the task as running. Use the
        # pre-follow-up snapshot so a second edit does not end up waiting on
        # itself forever.
        if base_trigger_source == "followup":
            return False
        return base_status in {"created", "running"} and followup_type in {
            "modify_doc",
            "modify_slides",
            "regenerate_slides_from_doc",
            "deliver",
        }

    async def _wait_for_base_task(self, task_id: str, followup_type: str, timeout_seconds: int = 600) -> TaskState | None:
        waited = 0
        while waited < timeout_seconds:
            latest = task_service.get(task_id)
            if not latest:
                return None
            if latest.status not in {"created", "running"}:
                return latest
            if waited == 0:
                await task_service.log(latest, f"[followup] queued {followup_type}; waiting for current task generation to finish")
            await asyncio.sleep(2)
            waited += 2
        latest = task_service.get(task_id)
        if latest:
            await task_service.log(latest, f"[followup] wait timeout after {timeout_seconds}s; applying command to latest available state")
        return latest

    async def _followup_progress(
        self,
        task: TaskState,
        stage: str,
        progress: int,
        status: str | None = None,
        artifact_url: str | None = None,
        push: bool = False,
    ) -> None:
        await task_service.update_task_progress(
            task,
            stage,
            progress,
            status=status,
            artifact_url=artifact_url,
            push_to_feishu=False,
        )
        if push and task.chat_id and self.settings.agentpilot_feishu_progress_push:
            task_service.push_progress_to_feishu(task)

    def _should_push_progress(self, task: TaskState) -> bool:
        return bool(self.settings.agentpilot_feishu_progress_push and task.chat_id and task.trigger_source == "im")

    async def _regenerate_slides_from_doc(self, task: TaskState):
        current_doc = self._latest_artifact(task, "doc")
        source = current_doc.content if current_doc and current_doc.content else task.context.get("doc_markdown", "")
        await task_service.log(task, "[followup] generating slide JSON from current document")
        slides = await self.llm.generate_slides(source)
        task.context["slides"] = slides
        current_slides = self._latest_artifact(task, "slides")
        title = f"{task.title} slides v{(current_slides.version if current_slides else 0) + 1}"
        await task_service.log(task, "[followup] creating Feishu slide deck")
        artifact = self.slide_tool.create_slides(title, slides)
        artifact.parent_artifact_id = current_slides.artifact_id if current_slides else None
        artifact.source_task_id = task.task_id
        await task_service.add_artifact(task, artifact)
        return artifact

    async def _deliver_to_chat(self, task: TaskState) -> None:
        artifacts = [artifact for artifact in task.artifacts if artifact.artifact_type in {"doc", "slides", "summary"}]
        lines = [f"AgentPilot 已完成：{task.title}"]
        for artifact in artifacts:
            lines.append(f"- {artifact.title} v{artifact.version}: {artifact.url}")
        text = "\n".join(lines)
        chat_id = task.chat_id or self.settings.lark_default_chat_id
        if self.settings.demo_safe_mode or not chat_id:
            artifact = self.local.save_markdown("待发送群消息预览", text, "message_preview")
            artifact.source_task_id = task.task_id
            await task_service.add_artifact(task, artifact)
            await task_service.log(task, "[followup] delivery preview generated")
            return
        result = self.im_tool.send_text(chat_id, text)
        if result.get("ok"):
            await task_service.log(task, f"[followup] delivered results to chat {chat_id}")
        else:
            artifact = self.local.save_markdown("发送失败消息预览", text, "message_preview")
            artifact.metadata["im_send_result"] = result
            artifact.source_task_id = task.task_id
            await task_service.add_artifact(task, artifact)
            await task_service.log(task, f"[followup] delivery failed; generated preview: {result.get('fallback_message') or result.get('stderr') or result}")
    async def _deliver_to_chat(self, task: TaskState) -> None:
        type_order = {"doc": 0, "slides": 1, "summary": 2}
        shareable_artifacts = sorted(
            [
                artifact
                for artifact in task.artifacts
                if artifact.artifact_type in type_order and artifact.url
            ],
            key=lambda artifact: (type_order[artifact.artifact_type], -artifact.version),
        )
        latest_by_type = {}
        for artifact in shareable_artifacts:
            latest_by_type.setdefault(artifact.artifact_type, artifact)

        labels = {"doc": "\u6587\u6863", "slides": "PPT", "summary": "\u6458\u8981"}
        link_parts = [
            f"{labels.get(artifact.artifact_type, artifact.artifact_type)} v{artifact.version}: {artifact.url}"
            for artifact in latest_by_type.values()
        ]
        if link_parts:
            text = f"AgentPilot \u5df2\u5b8c\u6210\uff1a{task.title}\u3002 " + " | ".join(link_parts)
        else:
            text = f"AgentPilot \u5df2\u5b8c\u6210\uff1a{task.title}\u3002\u6682\u672a\u627e\u5230\u53ef\u5206\u4eab\u7684\u6210\u679c\u94fe\u63a5\uff0c\u8bf7\u5728 Dashboard \u67e5\u770b\u4efb\u52a1\u8be6\u60c5\u3002"

        chat_id = task.chat_id or self.settings.lark_default_chat_id
        if self.settings.demo_safe_mode or not chat_id:
            artifact = self.local.save_markdown("\u53d1\u9001\u9884\u89c8", text, "message_preview")
            artifact.source_task_id = task.task_id
            await task_service.add_artifact(task, artifact)
            await task_service.log(task, "[followup] delivery preview generated")
            return
        result = self.im_tool.send_text(chat_id, text)
        if result.get("ok"):
            await task_service.log(task, f"[followup] delivered results to chat {chat_id}")
        else:
            artifact = self.local.save_markdown("\u53d1\u9001\u5931\u8d25\u9884\u89c8", text, "message_preview")
            artifact.metadata["im_send_result"] = result
            artifact.source_task_id = task.task_id
            await task_service.add_artifact(task, artifact)
            await task_service.log(task, f"[followup] delivery failed; generated preview: {result.get('fallback_message') or result.get('stderr') or result}")


orchestrator = Orchestrator()
