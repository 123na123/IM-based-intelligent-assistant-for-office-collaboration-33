import json
from typing import Any

from app.skills.registry import SkillRegistry
from app.skills.schemas import IntentResult, SkillMatch


def _compact_messages(messages: list[dict] | None, limit: int = 20) -> str:
    rows: list[str] = []
    for item in (messages or [])[-limit:]:
        sender = item.get("sender") or item.get("role") or item.get("name") or "unknown"
        text = item.get("text") or item.get("content") or ""
        time = item.get("created_at") or item.get("time") or ""
        rows.append(f"- {time} {sender}: {str(text)[:500]}")
    return "\n".join(rows) or "(no recent messages)"


def build_intent_prompt(command: str, recent_messages: list[dict] | None, task_context: dict[str, Any] | None) -> str:
    """Build a concise JSON-only prompt for structured intent recognition."""

    return f"""You are the intent router for a Feishu office agent. Decide the user's real office task and output JSON only.
Available intents: summarize_chat, generate_doc, generate_slides, generate_doc_and_slides, create_task_table, create_todos, send_message, modify_doc, modify_slides, query_progress, multi_step_office_task, clarify

Rules:
- If the user only asks about progress, use intent=query_progress.
- Decide followup_mode carefully: use "followup" only when the user is clearly editing, continuing, sending, or asking about an existing artifact/task.
- Use followup_mode="new_task" when the user provides a new set of requirements, a new topic, or asks to generate a new document/PPT, even if the wording contains "this requirement", "the requirement", or "this document".
- Examples of new_task: "这是文档需求，请根据该需求生成总结文档", "根据下面需求生成PRD", "整理一版小程序需求文档".
- Examples of followup: "删除这个文档中的非功能性需求", "给刚才的文档添加未来规划", "把上一版PPT改成5页".
- If the user says "based on the previous discussion" or similar, include im.read_recent_messages in required_capabilities.
- If the user wants to send a message to the chat, include im.send_message and set risk_level to at least medium.
- Required fields: intent, confidence, goal, followup_mode, requested_outputs, required_capabilities, risk_level, need_clarification, clarification_question, raw_command.

User command:
{command}

Recent messages:
{_compact_messages(recent_messages)}

Existing task context:
{json.dumps(task_context or {}, ensure_ascii=False)[:1500]}
"""


def build_planner_prompt(
    command: str,
    intent_result: IntentResult,
    retrieved_skills: list[SkillMatch],
    recent_messages: list[dict] | None,
    task_context: dict[str, Any] | None,
    registry: SkillRegistry,
    demo_safe_mode: bool,
) -> str:
    """Build a JSON-only prompt for dynamic skill-aware planning."""

    skills = [match.skill for match in retrieved_skills]
    return f"""You are the planner for a Feishu office agent. Generate one executable JSON object only. Do not output Markdown, prose, or shell commands.

Hard rules:
- Every steps[i].skill_name must be one exact name from available skills.
- tool must be one of: im, docs, slides, sheets, tasks, local, llm.
- For content generation, use skill_name="local.create_artifact" and tool="llm".
- For sending chat messages, use skill_name="im.send_message" and requires_confirmation=true.
- DEMO_SAFE_MODE={demo_safe_mode}; in safe mode, write actions should produce previews rather than real sends when possible.

Strict JSON schema:
{{
  "goal": "string",
  "intent": "{intent_result.intent}",
  "summary": "string",
  "steps": [
    {{
      "step_id": "s1",
      "name": "short executable step name",
      "skill_name": "one exact name from available skills",
      "tool": "im|docs|slides|sheets|tasks|local|llm",
      "args": {{}},
      "expected_output": "string",
      "requires_confirmation": false
    }}
  ],
  "final_response_hint": "string"
}}

Important:
- step_id must be a string like "s1", never a number.
- name is required for every step.
- For document generation, read context first when available, then generate Markdown with local.create_artifact/tool=llm, then create the document with docs.create.
- docs.create args may omit markdown because the executor can use generated doc_markdown from context.

User command:
{command}

Intent result:
{intent_result.model_dump_json()}

Recent messages:
{_compact_messages(recent_messages)}

Available skills:
{registry.to_prompt_block(skills)}

Existing task context:
{json.dumps(task_context or {}, ensure_ascii=False)[:1500]}
"""
