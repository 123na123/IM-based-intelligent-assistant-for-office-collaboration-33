import json
import re
from typing import Any

from app.skills.schemas import AgentPlan, IntentResult


class AgentJSONParseError(ValueError):
    """Raised when an LLM JSON response cannot be parsed or validated."""


def extract_json(text: str) -> dict[str, Any]:
    """Extract a JSON object from raw LLM text, including fenced JSON."""

    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fenced:
        cleaned = fenced.group(1)
    else:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            cleaned = match.group(0)
    try:
        value = json.loads(cleaned)
    except Exception as exc:
        raise AgentJSONParseError(f"failed to parse JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise AgentJSONParseError("LLM output is not a JSON object")
    return value


def parse_intent_result(text: str, fallback_command: str) -> IntentResult:
    data = extract_json(text)
    data.setdefault("raw_command", fallback_command)
    try:
        return IntentResult.model_validate(data)
    except Exception as exc:
        raise AgentJSONParseError(f"invalid IntentResult: {exc}") from exc


def parse_agent_plan(text: str) -> AgentPlan:
    data = normalize_agent_plan_data(extract_json(text))
    try:
        return AgentPlan.model_validate(data)
    except Exception as exc:
        raise AgentJSONParseError(f"invalid AgentPlan: {exc}") from exc


def normalize_agent_plan_data(data: dict[str, Any]) -> dict[str, Any]:
    """Coerce common LLM plan variants into the strict AgentPlan shape."""

    if "plan" in data and isinstance(data["plan"], dict):
        data = {**data["plan"], **{key: value for key, value in data.items() if key != "plan"}}
    data.setdefault("goal", data.get("title") or data.get("task") or "Agent task")
    data.setdefault("intent", data.get("type") or data.get("task_type") or "multi_step_office_task")
    data.setdefault("summary", data.get("description") or data.get("reasoning") or data.get("goal") or "")
    raw_steps = data.get("steps") or data.get("actions") or data.get("tasks") or []
    if isinstance(raw_steps, dict):
        raw_steps = list(raw_steps.values())
    data["steps"] = [_normalize_plan_step(step, index) for index, step in enumerate(raw_steps, start=1)]
    return data


def _normalize_plan_step(raw: Any, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raw = {"name": str(raw)}
    step = dict(raw)
    raw_step_id = step.get("step_id") or step.get("id") or step.get("step") or index
    step["step_id"] = _normalize_step_id(raw_step_id, index)
    skill_name = step.get("skill_name") or step.get("skill") or step.get("capability") or step.get("action")
    if isinstance(skill_name, dict):
        skill_name = skill_name.get("name")
    step["skill_name"] = str(skill_name or "local.create_artifact")
    step["name"] = str(
        step.get("name")
        or step.get("title")
        or step.get("description")
        or step.get("action")
        or step.get("expected_output")
        or step["skill_name"]
    )
    step["tool"] = str(step.get("tool") or _infer_tool(step["skill_name"]))
    args = step.get("args") or step.get("input") or step.get("inputs") or step.get("parameters") or {}
    step["args"] = args if isinstance(args, dict) else {"value": args}
    if step.get("expected_output") is not None:
        step["expected_output"] = str(step["expected_output"])
    else:
        step["expected_output"] = step["name"]
    step["requires_confirmation"] = bool(step.get("requires_confirmation") or step.get("confirm") or False)
    return step


def _normalize_step_id(value: Any, index: int) -> str:
    text = str(value).strip()
    if not text:
        return f"s{index}"
    if text.isdigit():
        return f"s{text}"
    return text


def _infer_tool(skill_name: str) -> str:
    if "." in skill_name:
        domain = skill_name.split(".", 1)[0]
        if domain in {"im", "docs", "slides", "sheets", "tasks", "local"}:
            return domain
    return "local"
