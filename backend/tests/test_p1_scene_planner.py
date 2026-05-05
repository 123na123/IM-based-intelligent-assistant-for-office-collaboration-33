import asyncio

from app.agent.intent_router import RuleBasedIntentRouter
from app.agent.planner import Planner
from app.skills.registry import SkillRegistry
from app.skills.schemas import SkillMatch


def _matches():
    registry = SkillRegistry()
    return [SkillMatch(skill=skill, score=1.0, reason="test") for skill in registry.list_all()]


def _plan(command: str):
    async def run():
        intent = RuleBasedIntentRouter().route(command)
        return await Planner().plan(command, intent, _matches(), [], {})

    return asyncio.run(run())


def test_doc_and_ppt_contains_doc_slides_rehearsal_and_delivery():
    plan = _plan("根据群聊内容生成文档并制作 PPT")

    assert plan.plan_mode == "scene_runtime"
    assert "generate_doc" in plan.scenes
    assert "generate_slides" in plan.scenes
    assert "rehearse_slides" in plan.scenes
    assert "deliver_summary" in plan.scenes


def test_summarize_chat_does_not_insert_slides():
    plan = _plan("总结群聊，生成一份总结文档")

    assert "generate_doc" in plan.scenes
    assert "generate_slides" not in plan.scenes
    assert "rehearse_slides" not in plan.scenes


def test_whiteboard_only_inserts_whiteboard_scene():
    plan = _plan("只生成白板流程图")

    assert "generate_whiteboard" in plan.scenes
    assert "generate_doc" not in plan.scenes
    assert "generate_slides" not in plan.scenes


def test_ambiguous_requirement_inserts_clarify_scene():
    plan = _plan("帮我弄一下")

    assert plan.scenes == ["clarify_requirement"]
    assert plan.steps[0].requires_confirmation is True
