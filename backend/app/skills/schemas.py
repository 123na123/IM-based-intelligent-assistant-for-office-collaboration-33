from typing import Any, Literal

from pydantic import BaseModel, Field


RiskLevel = Literal["read", "draft", "write", "destructive"]
IntentRiskLevel = Literal["low", "medium", "high"]


class Skill(BaseModel):
    """A bounded capability the Agent may plan with."""

    name: str
    display_name: str
    domain: str
    description: str
    when_to_use: str
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    command_template: str | None = None
    examples: list[dict[str, Any]] = Field(default_factory=list)
    risk_level: RiskLevel = "read"
    requires_confirmation: bool = False
    tags: list[str] = Field(default_factory=list)


class SkillMatch(BaseModel):
    """A retrieved skill and the reason it is relevant."""

    skill: Skill
    score: float
    reason: str | None = None


class SkillPlanStep(BaseModel):
    """One executable step in a skill-aware plan."""

    step_id: str
    name: str
    skill_name: str
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    expected_output: str | None = None
    requires_confirmation: bool = False
    scene_id: str | None = None
    scene_name: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentPlan(BaseModel):
    """A validated dynamic plan for the executor."""

    goal: str
    intent: str
    summary: str
    steps: list[SkillPlanStep]
    final_response_hint: str | None = None
    scenes: list[str] = Field(default_factory=list)
    plan_mode: Literal["template", "scene_runtime", "fallback"] = "template"


class IntentResult(BaseModel):
    """Structured result of intent recognition."""

    intent: str
    confidence: float = 0.0
    goal: str
    primary_goal: str | None = None
    requested_outputs: list[str] = Field(default_factory=list)
    followup_mode: Literal["new_task", "followup", "progress", "confirmation"] = "new_task"
    needs_clarification: bool = False
    required_capabilities: list[str] = Field(default_factory=list)
    risk_level: IntentRiskLevel = "low"
    need_clarification: bool = False
    clarification_question: str | None = None
    candidate_scenes: list[str] = Field(default_factory=list)
    raw_command: str
