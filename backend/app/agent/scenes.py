from typing import Any

from pydantic import BaseModel, Field


class SceneSpec(BaseModel):
    scene_id: str
    name: str
    description: str
    dependencies: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    optional: bool = False
    needs_confirmation: bool = False
    output_keys: list[str] = Field(default_factory=list)


class ScenePlanItem(BaseModel):
    scene: SceneSpec
    reason: str = ""
    args: dict[str, Any] = Field(default_factory=dict)


class SceneRegistry:
    def __init__(self) -> None:
        self._scenes = {scene.scene_id: scene for scene in _BUILTIN_SCENES}

    def get(self, scene_id: str) -> SceneSpec | None:
        return self._scenes.get(scene_id)

    def require(self, scene_id: str) -> SceneSpec:
        scene = self.get(scene_id)
        if not scene:
            raise KeyError(f"unknown scene: {scene_id}")
        return scene

    def list_all(self) -> list[SceneSpec]:
        return list(self._scenes.values())

    def ids(self) -> list[str]:
        return list(self._scenes.keys())


_BUILTIN_SCENES = [
    SceneSpec(
        scene_id="intent_entry",
        name="A IM / Natural Language Entry",
        description="Accept an IM or dashboard command and gather the recent conversational context.",
        dependencies=[],
        required_tools=["im.read_recent_messages"],
        output_keys=["messages"],
    ),
    SceneSpec(
        scene_id="understand_and_plan",
        name="B Understand And Plan",
        description="Understand the task, summarize available context, and prepare runtime memory.",
        dependencies=["intent_entry"],
        required_tools=["local.create_artifact"],
        output_keys=["summary", "planning_notes"],
    ),
    SceneSpec(
        scene_id="generate_doc",
        name="C Generate Document",
        description="Generate a structured Feishu document from the command and context.",
        dependencies=["understand_and_plan"],
        required_tools=["docs.create", "local.create_artifact"],
        output_keys=["doc_markdown", "current_doc_artifact_id"],
    ),
    SceneSpec(
        scene_id="edit_doc",
        name="C Edit Document",
        description="Create a new document version from natural-language revision instructions.",
        dependencies=["understand_and_plan"],
        required_tools=["docs.create", "local.create_artifact"],
        output_keys=["doc_markdown", "current_doc_artifact_id"],
    ),
    SceneSpec(
        scene_id="generate_whiteboard",
        name="C Generate Whiteboard",
        description="Create a whiteboard or flowchart specification as a local fallback artifact.",
        dependencies=["understand_and_plan"],
        required_tools=["local.create_artifact"],
        optional=True,
        output_keys=["whiteboard_spec", "current_whiteboard_artifact_id"],
    ),
    SceneSpec(
        scene_id="generate_slides",
        name="D Generate Slides",
        description="Generate a Feishu slide deck from the current document or summarized context.",
        dependencies=["understand_and_plan"],
        required_tools=["slides.create", "local.create_artifact"],
        output_keys=["slide_deck", "slides", "current_slide_artifact_id"],
    ),
    SceneSpec(
        scene_id="rehearse_slides",
        name="D Rehearse Slides",
        description="Generate speaker notes and rehearsal material for the current slide deck.",
        dependencies=["generate_slides"],
        required_tools=["local.create_artifact"],
        output_keys=["speaker_notes"],
    ),
    SceneSpec(
        scene_id="sync_multi_device",
        name="E Multi-device Sync",
        description="Record sync metadata so the dashboard and IM surfaces share the same workspace state.",
        dependencies=["understand_and_plan"],
        required_tools=["local.create_artifact"],
        optional=True,
        output_keys=["sync_state"],
    ),
    SceneSpec(
        scene_id="deliver_summary",
        name="F Deliver Summary",
        description="Prepare and optionally send a final delivery summary with artifact links.",
        dependencies=["understand_and_plan"],
        required_tools=["im.send_message", "local.create_artifact"],
        output_keys=["delivery_summary"],
    ),
    SceneSpec(
        scene_id="clarify_requirement",
        name="Clarify Requirement",
        description="Pause execution and ask the user for missing requirements.",
        dependencies=[],
        required_tools=[],
        needs_confirmation=True,
        output_keys=["clarification_question"],
    ),
]
