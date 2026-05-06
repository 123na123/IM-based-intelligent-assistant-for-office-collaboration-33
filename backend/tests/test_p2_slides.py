import asyncio
import shutil
import uuid

import pytest

from app.models.schemas import Artifact, SlideDeck, SlidePage, TaskState
from app.models.store import init_db
from app.services.llm_service import LLMService
from app.services.task_service import task_service
from app.tools.local_artifact_tool import LocalArtifactTool
from app.tools.slide_tool import LarkSlideTool


@pytest.fixture(autouse=True)
def _init_db():
    init_db()


def sample_deck() -> SlideDeck:
    return SlideDeck(
        title="P2 Demo Deck",
        audience="students",
        duration_minutes=5,
        theme="clean",
        pages=[
            SlidePage(page=1, title="Cover", slide_type="cover", bullets=["Goal", "Context"]),
            SlidePage(page=2, title="Flow", slide_type="architecture", bullets=["Input", "Plan", "Output"], visual_hint="architecture"),
        ],
        metadata={"test": True},
    )


def test_slide_deck_schema_validates():
    deck = sample_deck()

    assert deck.pages[0].slide_type == "cover"
    assert deck.pages[1].visual_hint == "architecture"


def test_lark_slide_create_success_returns_url(monkeypatch):
    tool = LarkSlideTool()
    tool.settings.lark_cli_enabled = True

    class FakeCli:
        def run_with_input(self, args, input_text, timeout=60):
            return {"ok": True, "stdout": '{"url":"https://example.feishu.cn/slides/abc","presentation_id":"abc"}', "stderr": ""}

    tool.cli = FakeCli()
    artifact = tool.create_slides("P2 Demo Deck", sample_deck())

    assert artifact.url == "https://example.feishu.cn/slides/abc"
    assert artifact.metadata["provider"] == "lark"
    assert artifact.metadata["page_count"] == 2


def test_slide_fallback_produces_reveal_html(monkeypatch):
    tool = LarkSlideTool()
    tool.settings.lark_cli_enabled = False

    artifact = tool.create_slides("P2 Demo Deck", sample_deck())

    assert artifact.url.endswith(".html")
    assert "<section class='slide" in artifact.content
    assert artifact.metadata["slide_deck"]["title"] == "P2 Demo Deck"


def test_pptx_export_when_node_and_pptxgenjs_available():
    local = LocalArtifactTool()
    artifact = local.save_reveal_deck(sample_deck())

    if shutil.which("node") and "pptx_url" in artifact.metadata:
        assert artifact.metadata["pptx_url"].endswith(".pptx")
    else:
        assert "pptx_fallback_reason" in artifact.metadata


def test_modify_slides_creates_new_version():
    task = TaskState(task_id=uuid.uuid4().hex, title="slide version", command="test")
    task_service.create(task)
    first = Artifact(
        artifact_id=uuid.uuid4().hex,
        artifact_type="slides",
        title="Slides v1",
        url="local://slides-v1",
        preview="",
        metadata={"slide_deck": sample_deck().model_dump(mode="json")},
    )
    asyncio.run(task_service.add_artifact(task, first))
    second = Artifact(
        artifact_id=uuid.uuid4().hex,
        artifact_type="slides",
        title="Slides v2",
        url="local://slides-v2",
        preview="",
        parent_artifact_id=first.artifact_id,
        metadata={"slide_deck": sample_deck().model_dump(mode="json")},
    )
    asyncio.run(task_service.add_artifact(task, second))

    versions = task_service.list_artifact_versions(task.task_id, "slides")

    assert len(versions) >= 2
    assert versions[-1].version >= 2


def test_llm_modify_slides_returns_structured_deck():
    deck = asyncio.run(LLMService().modify_slides(sample_deck().model_dump(mode="json"), "增加一页总结"))

    assert "pages" in deck
    SlideDeck.model_validate(deck)
