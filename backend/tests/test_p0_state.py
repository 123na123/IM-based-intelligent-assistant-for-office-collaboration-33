import asyncio
import uuid

import pytest

from app.agent.orchestrator import orchestrator
from app.api import routes_lark_events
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


def test_new_chat_lark_event_skips_llm_routing(monkeypatch):
    asyncio.run(_test_new_chat_lark_event_skips_llm_routing(monkeypatch))


async def _test_new_chat_lark_event_skips_llm_routing(monkeypatch):
    chat_id = f"chat_{uuid.uuid4().hex}"

    async def fail_route(*args, **kwargs):
        raise AssertionError("new chat should not call LLM route")

    async def fake_start_task(command, chat_id, use_mock_messages=False, recent_messages=None, trigger_source=None, user_id=None, parent_task_id=None):
        return TaskState(task_id=uuid.uuid4().hex, title=command, command=command, chat_id=chat_id, user_id=user_id, trigger_source=trigger_source)

    monkeypatch.setattr(routes_lark_events.orchestrator.intent_router, "route", fail_route)
    monkeypatch.setattr(routes_lark_events.orchestrator, "start_task", fake_start_task)

    payload = routes_lark_events.LarkEventPayload(
        event_type="im.message.receive_v1",
        chat_id=chat_id,
        user_id="user_a",
        text="generate a demo document",
    )
    result = await routes_lark_events.receive_lark_event(payload)

    assert result["action"] == "created new task"
    assert result["route"] == "new_chat"


def test_existing_artifact_reference_stays_in_active_task(monkeypatch):
    asyncio.run(_test_existing_artifact_reference_stays_in_active_task(monkeypatch))


async def _test_existing_artifact_reference_stays_in_active_task(monkeypatch):
    chat_id = f"chat_{uuid.uuid4().hex}"
    task = TaskState(
        task_id=uuid.uuid4().hex,
        title="project doc",
        command="generate doc",
        chat_id=chat_id,
        status="completed",
    )
    task_service.create(task)
    calls = []

    async def fail_route(*args, **kwargs):
        raise AssertionError("existing artifact reference should not call LLM route")

    async def fake_run_followup(task_id, command):
        calls.append((task_id, command))

    monkeypatch.setattr(routes_lark_events.orchestrator.intent_router, "route", fail_route)
    monkeypatch.setattr(routes_lark_events, "_run_followup", fake_run_followup)

    payload = routes_lark_events.LarkEventPayload(
        event_type="im.message.receive_v1",
        chat_id=chat_id,
        user_id="user_a",
        text="根据该项目文档生成PPT",
    )
    result = await routes_lark_events.receive_lark_event(payload)
    await asyncio.sleep(0)

    assert result["action"] == "followed up existing task"
    assert result["task_id"] == task.task_id
    assert result["route"] == "existing_artifact_reference"
    assert calls == [(task.task_id, "根据该项目文档生成PPT")]


def test_previous_task_reference_can_target_old_task(monkeypatch):
    asyncio.run(_test_previous_task_reference_can_target_old_task(monkeypatch))


async def _test_previous_task_reference_can_target_old_task(monkeypatch):
    chat_id = f"chat_{uuid.uuid4().hex}"
    old_task = TaskState(
        task_id=uuid.uuid4().hex,
        title="old doc",
        command="generate old doc",
        chat_id=chat_id,
        status="completed",
    )
    active_task = TaskState(
        task_id=uuid.uuid4().hex,
        title="new doc",
        command="generate new doc",
        chat_id=chat_id,
        status="completed",
    )
    task_service.create(old_task)
    task_service.create(active_task)
    task_service.bind_task_to_session(chat_id, active_task.task_id)
    calls = []

    async def fake_run_followup(task_id, command):
        calls.append((task_id, command))

    monkeypatch.setattr(routes_lark_events, "_run_followup", fake_run_followup)

    payload = routes_lark_events.LarkEventPayload(
        event_type="im.message.receive_v1",
        chat_id=chat_id,
        user_id="user_a",
        text="把之前的文档末尾添加参考资料",
    )
    result = await routes_lark_events.receive_lark_event(payload)
    await asyncio.sleep(0)

    assert result["action"] == "followed up existing task"
    assert result["task_id"] == old_task.task_id
    assert result["route"] == "previous_task_reference"
    assert calls == [(old_task.task_id, "把之前的文档末尾添加参考资料")]
