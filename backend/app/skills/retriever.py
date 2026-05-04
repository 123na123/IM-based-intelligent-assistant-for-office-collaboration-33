from app.skills.registry import SkillRegistry
from app.skills.schemas import IntentResult, Skill, SkillMatch


class SkillRetriever:
    """Lightweight keyword/capability retriever for built-in skills."""

    def __init__(self, registry: SkillRegistry | None = None) -> None:
        self.registry = registry or SkillRegistry()

    def retrieve(
        self,
        command: str,
        intent_result: IntentResult,
        recent_messages: list[dict] | None = None,
        top_k: int = 6,
    ) -> list[SkillMatch]:
        scores: dict[str, tuple[float, list[str]]] = {}
        text = command + "\n" + "\n".join(str(item.get("text") or item.get("content") or "") for item in (recent_messages or [])[-10:])

        def add(name: str, score: float, reason: str) -> None:
            current, reasons = scores.get(name, (0.0, []))
            scores[name] = (current + score, [*reasons, reason])

        for cap in intent_result.required_capabilities:
            if self.registry.validate_skill_name(cap):
                add(cap, 3.0, "required_capabilities")

        keyword_rules = [
            ("im.read_recent_messages", ["刚才讨论", "群聊", "聊天", "上下文", "最近消息", "总结"], 2.0),
            ("im.send_message", ["发到群", "发送", "通知", "告诉大家", "发给"], 2.0),
            ("docs.create", ["文档", "文件", "方案", "报告", "总结", "纪要", "说明"], 2.2),
            ("slides.create", ["ppt", "PPT", "演示", "幻灯片", "汇报"], 2.2),
            ("sheets.create", ["表格", "排期", "清单", "数据表", "负责人", "截止时间", "状态"], 2.0),
            ("tasks.create", ["待办", "任务", "负责人", "截止日期", "截止时间"], 1.8),
        ]
        for skill_name, keywords, score in keyword_rules:
            if any(keyword in text for keyword in keywords):
                add(skill_name, score, f"matched keywords: {', '.join(k for k in keywords if k in text)}")

        intent = intent_result.intent
        if intent in {"generate_doc", "summarize_chat", "generate_doc_and_slides", "multi_step_office_task"}:
            add("im.read_recent_messages", 1.0, f"intent={intent}")
            add("docs.create", 1.0, f"intent={intent}")
        if intent in {"generate_slides", "generate_doc_and_slides"}:
            add("slides.create", 1.5, f"intent={intent}")
        if intent == "create_task_table":
            add("sheets.create", 2.5, "intent=create_task_table")
        if intent == "create_todos":
            add("tasks.create", 2.5, "intent=create_todos")
        if intent == "send_message":
            add("im.send_message", 2.5, "intent=send_message")

        add("local.create_artifact", 0.5, "fallback preview")
        matches: list[SkillMatch] = []
        for name, (score, reasons) in scores.items():
            skill = self.registry.get(name)
            if skill:
                matches.append(SkillMatch(skill=skill, score=round(score, 3), reason="; ".join(reasons)))
        matches.sort(key=lambda item: item.score, reverse=True)
        return matches[:top_k]
