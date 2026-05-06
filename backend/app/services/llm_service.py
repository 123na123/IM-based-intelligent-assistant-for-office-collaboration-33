import json
import re
from typing import Any

import httpx

from app.config import get_settings
from app.models.schemas import SlideDeck, SlidePage


class MockLLM:
    def _joined_text(self, messages: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for item in messages:
            sender = item.get("sender") or item.get("role") or "user"
            text = item.get("text") or item.get("content") or ""
            if sender == "system" and "读取飞书历史消息失败" in str(text):
                continue
            if text:
                parts.append(f"{sender}: {text}")
        return "\n".join(parts).strip() or "用户希望根据当前讨论生成一份办公协同材料。"

    def _topic(self, text: str) -> str:
        cleaned = re.sub(
            r"ou_[a-zA-Z0-9]+|oc_[a-zA-Z0-9]+|om_[a-zA-Z0-9]+|current_user_command|feishu_user|user|sender|根据刚才讨论|请|帮我|生成|制作|一份|一个|文件|文档|总结|方案|PPT|ppt|。|，|,|：|:",
            " ",
            text,
        )
        words = [part.strip() for part in re.split(r"\s+", cleaned) if part.strip()]
        words = [word for word in words if not re.fullmatch(r"[a-zA-Z0-9_]{16,}", word)]
        if words:
            return max(words, key=len)[:30]
        return "当前讨论事项"

    def summarize_chat(self, messages: list[dict[str, Any]]) -> str:
        text = self._joined_text(messages)
        topic = self._topic(text)
        return (
            f"本次讨论的核心主题是“{topic}”。从现有上下文看，用户希望把零散讨论整理成可交付材料，"
            "便于后续同步、汇报或继续扩展为方案文档和演示内容。\n\n"
            "关键信息如下：\n"
            f"- 原始上下文：{text[:700]}\n"
            "- 需要输出结构清晰、便于转发和沉淀的内容。\n"
            "- 后续可以继续根据这份材料生成 PPT、讲稿或更正式的项目方案。"
        )

    def generate_summary_doc(self, messages: list[dict[str, Any]], command: str) -> str:
        text = self._joined_text(messages)
        topic = self._topic(text)
        return f"""# {topic}讨论总结

## 背景
围绕“{topic}”的讨论需要被整理成一份可分享、可沉淀的总结文件。

## 讨论要点
{text}

## 初步结论
- 当前讨论已经形成明确主题和基础需求。
- 后续可以继续补充受众、时间计划、负责人和验收标准。
- 如果需要汇报，可以基于本总结继续生成 PPT 和讲稿。

## 下一步建议
- 确认总结文件是否需要发给老师、同事或项目成员。
- 补充更多事实依据和约束条件。
- 继续发送“基于这份总结生成 6 页 PPT”来制作汇报材料。
"""

    def generate_doc(self, summary: str) -> str:
        topic = self._topic(summary)
        return f"""# {topic}方案文档

## 1. 背景
根据当前讨论，需要把“{topic}”相关内容整理成一份结构化材料，方便团队对齐目标、明确分工，并作为后续汇报或执行的基础。

## 2. 已知信息
{summary}

## 3. 目标
- 梳理当前讨论中的核心问题和目标。
- 形成可阅读、可分享、可继续修改的文档。
- 为后续生成 PPT、讲稿或行动计划保留上下文。

## 4. 建议方案
- 先确认讨论主题、受众和交付场景。
- 将信息拆成背景、问题、目标、方案、计划和风险。
- 根据反馈继续补充细节，避免一次性写得过重。

## 5. 后续行动
- 确认文档是否需要面向老师、同事或客户。
- 补充关键事实、时间节点和负责人。
- 如需汇报，可继续发送“基于这份文档生成 6 页 PPT”。
"""

    def generate_slides(self, doc: str) -> dict[str, Any]:
        topic = self._topic(doc)
        return {
            "title": f"{topic}汇报",
            "slides": [
                {"page": 1, "title": "背景", "bullets": ["讨论内容需要结构化沉淀", "当前信息需要面向受众表达", "输出物用于后续同步或汇报"], "speaker_notes": "本页说明为什么需要整理这份材料。"},
                {"page": 2, "title": "核心问题", "bullets": ["信息分散", "目标和边界需要对齐", "后续行动需要明确"], "speaker_notes": "本页说明当前讨论中需要进一步聚焦的问题。"},
                {"page": 3, "title": "目标", "bullets": ["形成清晰文档", "支持快速汇报", "便于继续迭代"], "speaker_notes": "本页介绍本次交付希望达到的效果。"},
                {"page": 4, "title": "方案", "bullets": ["整理上下文", "提炼重点", "生成文档与汇报材料"], "speaker_notes": "本页介绍 Agent 如何从讨论到成果完成闭环。"},
                {"page": 5, "title": "执行流程", "bullets": ["读取消息 -> 总结讨论", "生成内容 -> 创建成果", "接收反馈 -> 继续修改"], "speaker_notes": "本页用流程方式说明执行路径。"},
                {"page": 6, "title": "总结", "bullets": ["降低整理成本", "提升协同效率", "支持自然语言迭代"], "speaker_notes": "本页总结本次 Agent 协同办公流程的价值。"},
            ],
        }

    def generate_speaker_notes(self, slides: dict[str, Any]) -> str:
        lines = ["# 汇报讲稿摘要"]
        for slide in slides.get("slides", []):
            lines.append(f"## 第 {slide['page']} 页：{slide['title']}")
            lines.append(slide.get("speaker_notes", ""))
        return "\n\n".join(lines)

    def modify_doc(self, doc: str, instruction: str) -> str:
        return doc + f"\n\n## 根据追加指令的修改\n已根据指令“{instruction}”补充说明，并建议继续明确受众、语气和重点。\n"

    def modify_slides(self, slides: dict[str, Any], instruction: str) -> dict[str, Any]:
        for slide in slides.get("slides", []):
            if slide.get("page") == 5:
                slide["title"] = "执行流程图"
                slide["bullets"] = ["输入需求 -> Agent 理解", "规划步骤 -> 调用工具", "生成成果 -> 继续迭代"]
                slide["speaker_notes"] = "这一页用流程方式解释 Agent 如何把自然语言需求转成可交付成果。"
            if slide.get("page") == 6:
                slide["speaker_notes"] = "最后强调：Agent 的价值不是替代人工判断，而是把信息整理、材料生成和后续修改串成一个更顺畅的办公闭环。"
        slides["last_instruction"] = instruction
        return slides


class LLMService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.mock = MockLLM()
        self.last_provider = "mock"
        self.last_error = ""

    async def _chat_text(self, system: str, user: str, json_mode: bool = False) -> str | None:
        if not self.settings.llm_api_key:
            self.last_provider = "mock"
            self.last_error = "LLM_API_KEY is empty"
            return None
        payload: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 1,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        attempts = max(1, self.settings.llm_max_retries + 1)
        last_exc: Exception | None = None
        timeout = httpx.Timeout(float(self.settings.llm_timeout_seconds))
        for attempt in range(1, attempts + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await client.post(
                        f"{self.settings.llm_base_url.rstrip('/')}/chat/completions",
                        headers={"Authorization": f"Bearer {self.settings.llm_api_key}"},
                        json=payload,
                    )
                    response.raise_for_status()
                    content = response.json()["choices"][0]["message"]["content"]
                    if not str(content).strip():
                        raise RuntimeError("LLM returned empty response")
                    self.last_provider = "llm"
                    self.last_error = ""
                    return content
            except Exception as exc:
                last_exc = exc
                self.last_provider = "mock"
                self.last_error = self._format_error(exc, attempt, attempts)
        if last_exc:
            raise RuntimeError(self.last_error) from last_exc
        return None

    def _parse_json_object(self, text: str) -> dict[str, Any]:
        cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        return json.loads(match.group(0) if match else cleaned)

    def _fallback(self, error: Exception) -> None:
        self.last_provider = "mock"
        self.last_error = self._format_error(error)

    def _format_error(self, error: Exception, attempt: int | None = None, attempts: int | None = None) -> str:
        name = error.__class__.__name__
        message = str(error).strip()
        if isinstance(error, httpx.TimeoutException) and not message:
            message = f"request timed out after {self.settings.llm_timeout_seconds}s"
        if isinstance(error, httpx.HTTPStatusError):
            message = f"HTTP {error.response.status_code}: {error.response.text[:500]}"
        detail = f"{name}: {message}" if message else name
        if attempt is not None and attempts is not None:
            detail = f"{detail} (attempt {attempt}/{attempts})"
        return detail

    async def chat_text(self, system: str, user: str, json_mode: bool = False) -> str | None:
        """Public wrapper for structured Agent prompts."""

        try:
            return await self._chat_text(system, user, json_mode=json_mode)
        except Exception as exc:
            self._fallback(exc)
            return None

    async def generate_structured_content(self, task_goal: str, instruction: str, context: dict[str, Any]) -> str:
        """Generate a generic Markdown/text intermediate result for dynamic plans."""

        try:
            text = await self._chat_text(
                "你是飞书办公 Agent 的内容生成器。请根据目标、指令和上下文生成中文 Markdown 内容，直接输出正文。",
                json.dumps({"task_goal": task_goal, "instruction": instruction, "context": context}, ensure_ascii=False),
            )
            if text:
                return text
        except Exception as exc:
            self._fallback(exc)
        messages = context.get("messages") or []
        if "ppt" in instruction.lower() or "slides" in instruction.lower():
            return json.dumps(self.mock.generate_slides(str(context)), ensure_ascii=False)
        return self.mock.generate_doc(self.mock.summarize_chat(messages if isinstance(messages, list) else []))

    async def summarize_chat(self, messages: list[dict[str, Any]], llm_context: str | None = None) -> str:
        try:
            text = await self._chat_text(
                "你是办公协同 Agent。请根据 IM 上下文生成中文摘要，必须忠实围绕用户实际输入，不要编造固定场景。",
                llm_context or json.dumps(messages, ensure_ascii=False),
            )
            if text:
                return text
        except Exception as exc:
            self._fallback(exc)
        return self.mock.summarize_chat(messages)

    async def generate_summary_doc(self, messages: list[dict[str, Any]], command: str, llm_context: str | None = None) -> str:
        try:
            text = await self._chat_text(
                (
                    "你是飞书办公协同 Agent 的文档写作器。请根据 IM 上下文和用户指令，"
                    "直接生成一份完整、可交付的中文 Markdown 总结文档。"
                    "不要输出前言解释，不要说“以下是”，不要使用固定模板外壳。"
                    "文档必须包含清晰标题，并围绕真实讨论内容展开。"
                ),
                json.dumps({"command": command, "llm_context": llm_context, "messages": [] if llm_context else messages}, ensure_ascii=False),
            )
            if text:
                return text
        except Exception as exc:
            self._fallback(exc)
        return self.mock.generate_summary_doc(messages, command)

    async def generate_doc(self, summary: str) -> str:
        try:
            text = await self._chat_text(
                "你是项目文档写作助手。请根据摘要输出中文 Markdown，必须围绕摘要中的真实主题，不要使用模板化校园活动内容。",
                summary,
            )
            if text:
                return text
        except Exception as exc:
            self._fallback(exc)
        return self.mock.generate_doc(summary)

    async def generate_slides(self, doc: str) -> dict[str, Any]:
        try:
            text = await self._chat_text(
                "你是 PPT 内容生成助手。请只输出 JSON 对象，格式为 {\"title\":\"...\",\"slides\":[{\"page\":1,\"title\":\"...\",\"bullets\":[\"...\"],\"speaker_notes\":\"...\"}]}，固定 6 页，主题必须来自输入文档。",
                doc,
                json_mode=True,
            )
            if text:
                return self._parse_json_object(text)
        except Exception as exc:
            self._fallback(exc)
        return self.mock.generate_slides(doc)

    async def generate_speaker_notes(self, slides: dict[str, Any]) -> str:
        return self.mock.generate_speaker_notes(slides)

    async def modify_doc(self, doc: str, instruction: str) -> str:
        source = self._clip_for_revision(doc)
        doc = source
        try:
            text = await self._chat_text(
                "你是文档编辑助手。请根据用户指令修改 Markdown 文档，直接输出完整修改后的 Markdown。",
                f"用户指令：{instruction}\n\n原文档：\n{doc}",
            )
            if text:
                return text
        except Exception as exc:
            self._fallback(exc)
        return self.mock.modify_doc(source, instruction)

    def _clip_for_revision(self, doc: str, limit: int = 16000) -> str:
        if len(doc) <= limit:
            return doc
        head = doc[: int(limit * 0.7)]
        tail = doc[-int(limit * 0.3) :]
        return f"{head}\n\n<!-- Content clipped for fast revision; middle omitted. -->\n\n{tail}"

    async def modify_slides(self, slides: dict[str, Any], instruction: str) -> dict[str, Any]:
        try:
            text = await self._chat_text(
                "你是 PPT 编辑助手。请根据用户指令修改 slides JSON，直接输出完整 JSON 对象。",
                f"用户指令：{instruction}\n\n原 slides：\n{json.dumps(slides, ensure_ascii=False)}",
                json_mode=True,
            )
            if text:
                return self._parse_json_object(text)
        except Exception as exc:
            self._fallback(exc)
        return self.mock.modify_slides(slides, instruction)

    async def synthesize_message_context(self, llm_context: str, trigger_command: str, max_chars: int = 7000) -> str:
        """Ask the model to keep only context relevant to the current project/instruction."""

        if not llm_context.strip():
            return llm_context
        try:
            text = await self._chat_text(
                (
                    "You are preparing context for an office automation agent. "
                    "Select only information relevant to the current user instruction. "
                    "Remove previous AgentPilot delivery/status chatter, unrelated topics, duplicate messages, and stale requirements. "
                    "Return a concise Chinese context block with sections: 相关事实, 用户要求, 约束与素材, 可忽略信息. "
                    "Do not invent facts."
                ),
                json.dumps({"current_instruction": trigger_command, "candidate_context": llm_context[:max_chars]}, ensure_ascii=False),
            )
            if text and len(text.strip()) >= 40:
                return text.strip()
        except Exception as exc:
            self._fallback(exc)
        return llm_context

    async def generate_slides(
        self,
        doc: str,
        audience: str | None = None,
        desired_pages: int | None = None,
        tone: str | None = None,
        scenario: str | None = None,
    ) -> dict[str, Any]:
        desired_pages = desired_pages or self._infer_desired_pages(doc) or 6
        try:
            text = await self._chat_text(
                (
                    "You are a senior presentation designer. Return strict JSON matching this schema: "
                    "{\"title\": string, \"audience\": string|null, \"duration_minutes\": number|null, "
                    "\"theme\": string, \"pages\": [{\"page\": number, \"title\": string, "
                    "\"slide_type\": \"cover|agenda|problem|solution|architecture|timeline|comparison|summary|qa\", "
                    "\"bullets\": string[], \"speaker_notes\": string|null, \"visual_hint\": string|null, "
                    "\"diagram_code\": string|null}], \"metadata\": object}. "
                    "Do not use markdown fences. Do not output the legacy key 'slides'."
                ),
                json.dumps(
                    {
                        "source": doc,
                        "audience": audience,
                        "desired_pages": desired_pages,
                        "tone": tone or "professional",
                        "scenario": scenario or "presentation",
                    },
                    ensure_ascii=False,
                ),
                json_mode=True,
            )
            if text:
                return self.normalize_slide_deck(self._parse_json_object(text), desired_pages=desired_pages).model_dump(mode="json")
        except Exception as exc:
            self._fallback(exc)
        return self.normalize_slide_deck(self.mock.generate_slides(doc), desired_pages=desired_pages).model_dump(mode="json")

    async def generate_speaker_notes(self, slides: dict[str, Any]) -> str:
        deck = self.normalize_slide_deck(slides)
        try:
            text = await self._chat_text(
                "Generate concise Chinese speaker notes for this SlideDeck. Keep the notes practical and page-by-page.",
                json.dumps(deck.model_dump(mode="json"), ensure_ascii=False),
            )
            if text:
                return text
        except Exception as exc:
            self._fallback(exc)
        return self.mock.generate_speaker_notes({"slides": [page.model_dump(mode="json") for page in deck.pages]})

    async def modify_slides(self, slides: dict[str, Any], instruction: str) -> dict[str, Any]:
        deck = self.normalize_slide_deck(slides)
        try:
            text = await self._chat_text(
                (
                    "Revise this SlideDeck according to the user instruction. Return the full revised SlideDeck JSON "
                    "with the same schema. Preserve existing pages unless the instruction asks for changes."
                ),
                json.dumps({"instruction": instruction, "deck": deck.model_dump(mode="json")}, ensure_ascii=False),
                json_mode=True,
            )
            if text:
                return self.normalize_slide_deck(self._parse_json_object(text)).model_dump(mode="json")
        except Exception as exc:
            self._fallback(exc)
        legacy = self.mock.modify_slides({"slides": [page.model_dump(mode="json") for page in deck.pages]}, instruction)
        return self.normalize_slide_deck(legacy).model_dump(mode="json")

    def normalize_slide_deck(self, value: dict[str, Any] | SlideDeck, desired_pages: int | None = None) -> SlideDeck:
        if isinstance(value, SlideDeck):
            return value
        raw_pages = value.get("pages") or value.get("slides") or []
        page_count = len(raw_pages) if isinstance(raw_pages, list) else 0
        pages: list[SlidePage] = []
        allowed = {"cover", "agenda", "problem", "solution", "architecture", "timeline", "comparison", "summary", "qa"}
        for index, item in enumerate(raw_pages if isinstance(raw_pages, list) else [], start=1):
            if not isinstance(item, dict):
                continue
            slide_type = str(item.get("slide_type") or self._default_slide_type(index, page_count)).lower()
            if slide_type not in allowed:
                slide_type = self._default_slide_type(index, page_count)
            bullets = item.get("bullets") or item.get("points") or item.get("items") or []
            if isinstance(bullets, str):
                bullets = [line.strip("- ").strip() for line in bullets.splitlines() if line.strip()]
            if not isinstance(bullets, list):
                bullets = [str(bullets)]
            pages.append(
                SlidePage(
                    page=int(item.get("page") or index),
                    title=str(item.get("title") or f"Slide {index}"),
                    slide_type=slide_type,
                    bullets=[str(bullet) for bullet in bullets[:8]],
                    speaker_notes=item.get("speaker_notes") or item.get("notes"),
                    visual_hint=item.get("visual_hint"),
                    diagram_code=item.get("diagram_code"),
                )
            )
        if not pages:
            pages = self._fallback_pages(str(value), desired_pages or 6)
        if desired_pages and desired_pages > len(pages):
            for index in range(len(pages) + 1, desired_pages + 1):
                pages.append(SlidePage(page=index, title=f"补充页 {index}", slide_type="solution", bullets=["补充关键内容", "承接前文结构"]))
        for index, page in enumerate(pages, start=1):
            page.page = index
        return SlideDeck(
            title=str(value.get("title") or "AgentPilot Slides"),
            audience=value.get("audience"),
            duration_minutes=value.get("duration_minutes"),
            theme=str(value.get("theme") or "clean"),
            pages=pages,
            metadata=value.get("metadata") if isinstance(value.get("metadata"), dict) else {},
        )

    def generate_marp_markdown(self, deck: dict[str, Any] | SlideDeck) -> str:
        normalized = self.normalize_slide_deck(deck)
        lines = ["---", "marp: true", f"title: {normalized.title}", "theme: default", "paginate: true", "---", ""]
        for page in normalized.pages:
            lines.extend([f"# {page.title}", ""])
            lines.extend(f"- {item}" for item in page.bullets)
            if page.diagram_code:
                lines.extend(["", "```mermaid", page.diagram_code, "```"])
            if page.speaker_notes:
                lines.extend(["", "<!--", page.speaker_notes, "-->"])
            lines.extend(["", "---", ""])
        return "\n".join(lines)

    def generate_reveal_html(self, deck: dict[str, Any] | SlideDeck) -> str:
        from app.tools.local_artifact_tool import LocalArtifactTool

        return LocalArtifactTool().render_reveal_deck(self.normalize_slide_deck(deck))

    def _infer_desired_pages(self, text: str) -> int | None:
        match = re.search(r"(\d+)\s*(?:页|p|P|slides?|张)", text)
        return int(match.group(1)) if match else None

    def _default_slide_type(self, index: int, total: int) -> str:
        if index == 1:
            return "cover"
        if index == 2:
            return "agenda"
        if total and index == total:
            return "summary"
        return "solution"

    def _fallback_pages(self, text: str, count: int) -> list[SlidePage]:
        topic = self.mock._topic(text)
        pages = [SlidePage(page=1, title=topic, slide_type="cover", bullets=["主题概览", "核心信息", "交付目标"])]
        for index in range(2, count + 1):
            pages.append(SlidePage(page=index, title=f"要点 {index - 1}", slide_type="solution" if index < count else "summary", bullets=[text[:80] or "关键内容", "结构化表达", "后续行动"]))
        return pages
