import asyncio
import uuid

import pytest

from app.agent.orchestrator import orchestrator
from app.models.schemas import Artifact, TaskState, TaskStep
from app.models.store import init_db
from app.services.task_service import task_service


@pytest.fixture(autouse=True)
def _init_db():
    init_db()


def test_same_chat_followup_keeps_active_task():
    asyncio.run(_test_same_chat_followup_keeps_active_task())


async def _test_same_chat_followup_keeps_active_task():
    chat_id = f"chat_{uuid.uuid4().hex}"
    task = await orchestrator.start_task("生成一份测试总结文档", chat_id=chat_id, use_mock_messages=True)
    active = task_service.get_active_task_by_chat(chat_id)

    assert active is not None
    assert active.task_id == task.task_id

    followed = await orchestrator.handle_followup_command(task.task_id, "进度怎么样")
    active_after = task_service.get_active_task_by_chat(chat_id)

    assert followed is not None
    assert active_after is not None
    assert active_after.task_id == task.task_id


def test_modify_doc_creates_new_artifact_version():
    asyncio.run(_test_modify_doc_creates_new_artifact_version())


async def _test_modify_doc_creates_new_artifact_version():
    chat_id = f"chat_{uuid.uuid4().hex}"
    task = await orchestrator.start_task("生成一份测试总结文档", chat_id=chat_id, use_mock_messages=True)
    doc = Artifact(
        artifact_id=uuid.uuid4().hex,
        artifact_type="doc",
        title="Doc v1",
        url="local://doc-v1",
        preview="# Draft",
        content="# Draft",
    )
    await task_service.add_artifact(task, doc)

    updated = await orchestrator.handle_followup_command(task.task_id, "把刚才文档改正式一点")
    versions = task_service.list_artifact_versions(task.task_id, "doc")

    assert updated is not None
    assert len(versions) >= 2
    assert versions[-1].version >= 2


def test_step_success_checkpoint_can_be_saved():
    task = TaskState(
        task_id=uuid.uuid4().hex,
        title="checkpoint test",
        command="test",
        steps=[TaskStep(step_id="s1", name="step", tool="local", status="done")],
    )
    task_service.create(task)
    checkpoint = task_service.save_checkpoint(task, "s1")
    saved = task_service.get(task.task_id)

    assert saved is not None
    assert saved.latest_checkpoint_id == checkpoint.checkpoint_id


def test_dashboard_task_without_chat_still_starts():
    asyncio.run(_test_dashboard_task_without_chat_still_starts())


async def _test_dashboard_task_without_chat_still_starts():
    task = await orchestrator.start_task("生成一份本地演示文档", use_mock_messages=True)
    await asyncio.sleep(0)

    assert task.chat_id is None
    assert task.workspace_id is None
    assert task.task_id
