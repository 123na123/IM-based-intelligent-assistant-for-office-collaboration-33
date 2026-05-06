from typing import Any

from pydantic import BaseModel

from app.config import get_settings
from app.models.schemas import Artifact
from app.services.message_context_service import build_llm_context, merge_messages
from app.services.llm_service import LLMService
from app.tools.doc_tool import LarkDocTool
from app.tools.im_tool import LarkIMTool
from app.tools.local_artifact_tool import LocalArtifactTool
from app.tools.slide_tool import LarkSlideTool


class ToolResult(BaseModel):
    """Normalized observation returned by a skill execution."""

    ok: bool
    output: Any = None
    artifact: Artifact | None = None
    url: str | None = None
    error: str | None = None
    raw: Any | None = None


class ToolExecutor:
    """Map approved skill names to existing Python tools."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.im = LarkIMTool()
        self.docs = LarkDocTool()
        self.slides = LarkSlideTool()
        self.local = LocalArtifactTool()
        self.llm = LLMService()

    async def execute(
        self,
        skill_name: str,
        tool: str,
        args: dict[str, Any],
        task_context: dict[str, Any],
        command: str,
        chat_id: str | None,
        use_mock_messages: bool,
    ) -> ToolResult:
        try:
            if skill_name == "im.read_recent_messages":
                event_messages = task_context.get("event_recent_messages", [])
                lark_messages = self.im.read_recent_messages(chat_id, limit=min(int(args.get("limit", 20)), 20), use_mock=use_mock_messages)
                messages = merge_messages(event_messages, lark_messages, max_items=24)
                task_context["messages"] = [message.model_dump(mode="json") for message in messages]
                candidate_context = build_llm_context(messages, command, max_items=18)
                task_context["llm_context_candidates"] = candidate_context
                task_context["llm_context"] = await self.llm.synthesize_message_context(candidate_context, command)
                return ToolResult(
                    ok=True,
                    output=task_context["messages"],
                    raw={
                        "count": len(messages),
                        "candidate_context_chars": len(candidate_context),
                        "llm_context_chars": len(task_context["llm_context"]),
                        "context_provider": self.llm.last_provider,
                    },
                )

            if tool == "llm":
                return await self._execute_llm(args, task_context, command)

            if skill_name == "docs.create":
                markdown = str(args.get("markdown") or args.get("source") or args.get("content") or task_context.get("doc_markdown") or task_context.get("summary") or "")
                title = str(args.get("title") or self._title_from_markdown(markdown) or "AgentPilot 文档")
                artifact = self.docs.create_doc(title, markdown)
                return ToolResult(ok=True, output=artifact.content, artifact=artifact, url=artifact.url, raw=artifact.metadata)

            if skill_name == "slides.create":
                slides = args.get("slides") or task_context.get("slide_deck") or task_context.get("slides")
                if not slides:
                    slides = await self.llm.generate_slides(str(task_context.get("doc_markdown") or task_context.get("summary") or task_context.get("llm_context") or ""))
                    task_context["slides"] = slides
                    task_context["slide_deck"] = slides
                title = str(args.get("title") or slides.get("title") or "汇报 PPT")
                artifact = self.slides.create_slides(title, slides)
                return ToolResult(ok=True, output=slides, artifact=artifact, url=artifact.url, raw=artifact.metadata)

            if skill_name == "im.send_message":
                text = str(args.get("text") or self._delivery_text(task_context))
                if self.settings.demo_safe_mode:
                    artifact = self.local.save_markdown("待发送群消息预览", text, "message_preview")
                    return ToolResult(ok=True, output=text, artifact=artifact, url=artifact.url, raw={"demo_safe_mode": True})
                result = self.im.send_text(chat_id or args.get("chat_id"), text)
                return ToolResult(ok=bool(result.get("ok")), output=text, error=result.get("fallback_message"), raw=result)

            if skill_name == "local.create_artifact":
                artifact_type = str(args.get("artifact_type") or "preview")
                title = str(args.get("title") or "AgentPilot 本地预览")
                content = str(args.get("content") or args.get("source") or task_context.get("doc_markdown") or task_context.get("summary") or "")
                artifact = self.local.save_markdown(title, content, artifact_type)
                return ToolResult(ok=True, output=content, artifact=artifact, url=artifact.url)

            if skill_name in {"sheets.create", "tasks.create"}:
                title = str(args.get("title") or ("任务表格预览" if skill_name == "sheets.create" else "待办任务预览"))
                content = self._preview_markdown(skill_name, args, task_context)
                artifact = self.local.save_markdown(title, content, "table_preview" if skill_name == "sheets.create" else "todo_preview")
                return ToolResult(ok=True, output=content, artifact=artifact, url=artifact.url, raw={"fallback_preview": True})

            return ToolResult(ok=False, error=f"unsupported skill: {skill_name}")
        except Exception as exc:
            return ToolResult(ok=False, error=str(exc))

    async def _execute_llm(self, args: dict[str, Any], task_context: dict[str, Any], command: str) -> ToolResult:
        operation = str(args.get("operation") or args.get("intent") or args.get("instruction") or "").lower()
        instruction = str(args.get("instruction") or args.get("operation") or "根据上下文生成内容")
        messages = task_context.get("messages", [])
        if any(word in operation + instruction.lower() for word in ["slides", "ppt", "幻灯片", "演示"]):
            slides = await self.llm.generate_slides(str(args.get("source") or task_context.get("doc_markdown") or task_context.get("summary") or task_context.get("llm_context") or ""))
            task_context["slides"] = slides
            return ToolResult(ok=True, output=slides, raw=self._llm_raw())
        if any(word in operation + instruction.lower() for word in ["doc", "document", "文档", "方案"]):
            markdown = await self.llm.generate_doc(str(args.get("source") or task_context.get("summary") or task_context.get("llm_context") or ""))
            task_context["doc_markdown"] = markdown
            return ToolResult(ok=True, output=markdown, raw=self._llm_raw())
        if any(word in operation + instruction.lower() for word in ["summary", "summarize", "总结", "纪要"]):
            if "完整" in instruction or "文档" in instruction or "文件" in command:
                markdown = await self.llm.generate_summary_doc(messages if isinstance(messages, list) else [], command, task_context.get("llm_context"))
                task_context["doc_markdown"] = markdown
                task_context["summary"] = markdown[:1200]
                return ToolResult(ok=True, output=markdown, raw=self._llm_raw())
            summary = await self.llm.summarize_chat(messages if isinstance(messages, list) else [], task_context.get("llm_context"))
            task_context["summary"] = summary
            return ToolResult(ok=True, output=summary, raw=self._llm_raw())
        content = await self.llm.generate_structured_content(str(task_context.get("goal") or command), instruction, task_context)
        task_context["summary"] = content
        return ToolResult(ok=True, output=content, raw=self._llm_raw())

    def _llm_raw(self) -> dict[str, Any]:
        error = self.llm.last_error
        if self.llm.last_provider == "mock" and not error:
            error = "LLM returned no usable content; MockLLM fallback was used"
        return {"provider": self.llm.last_provider, "error": error}

    def _dedupe_messages(self, messages: list[dict]) -> list[dict]:
        seen: set[str] = set()
        result: list[dict] = []
        for item in messages:
            text = str(item.get("text") or item.get("content") or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            result.append(item)
        return result[-50:]

    def _title_from_markdown(self, markdown: str) -> str:
        import re

        match = re.search(r"^#\s+(.+)$", markdown, flags=re.MULTILINE)
        return match.group(1).strip()[:80] if match else ""

    def _delivery_text(self, task_context: dict[str, Any]) -> str:
        artifacts = task_context.get("artifact_urls", [])
        if artifacts:
            return "AgentPilot 已完成交付：\n" + "\n".join(f"- {item}" for item in artifacts)
        return str(task_context.get("summary") or "AgentPilot 已完成任务。")

    def _preview_markdown(self, skill_name: str, args: dict[str, Any], task_context: dict[str, Any]) -> str:
        if skill_name == "sheets.create":
            columns = args.get("columns") or ["事项", "负责人", "截止时间", "当前状态"]
            rows = args.get("rows") or []
            header = "| " + " | ".join(columns) + " |"
            sep = "| " + " | ".join(["---"] * len(columns)) + " |"
            body = []
            for row in rows if isinstance(rows, list) else []:
                body.append("| " + " | ".join(str(row.get(col, "")) if isinstance(row, dict) else "" for col in columns) + " |")
            if not body:
                body = ["| 待补充 | 待确认 | 待确认 | 待确认 |"]
            return "\n".join(["# 任务表格预览", "", header, sep, *body])
        return f"# 待办任务预览\n\n{args}\n\n## 上下文摘要\n{task_context.get('summary', '')}"
