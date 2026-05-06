import json

from app.services.message_context_service import build_llm_context, merge_messages, select_relevant_messages
from app.tools.im_tool import LarkIMTool


def test_lark_cli_json_history_parses_multiple_messages():
    stdout = json.dumps(
        {
            "data": {
                "items": [
                    {
                        "message_id": "m1",
                        "chat_id": "c1",
                        "sender": {"sender_id": "u1", "name": "Alice"},
                        "content": json.dumps({"text": "第一条消息"}, ensure_ascii=False),
                        "create_time": "1710000000000",
                        "message_type": "text",
                    },
                    {
                        "message_id": "m2",
                        "chat_id": "c1",
                        "sender": {"sender_id": "u2", "name": "Bob"},
                        "content": json.dumps({"text": "第二条消息"}, ensure_ascii=False),
                        "create_time": "1710000001000",
                        "message_type": "text",
                    },
                ]
            }
        },
        ensure_ascii=False,
    )

    messages = LarkIMTool()._parse_cli_messages(stdout, "c1")

    assert len(messages) == 2
    assert messages[0].message_id == "m1"
    assert messages[0].text == "第一条消息"
    assert messages[1].sender_name == "Bob"


def test_event_cache_and_lark_history_merge_without_duplicates():
    event_messages = [
        {
            "message_id": "m1",
            "chat_id": "c1",
            "sender_id": "u1",
            "sender_name": "Alice",
            "text": "重复消息",
            "created_at": "2026-05-05T10:00:00",
            "source": "event_cache",
        }
    ]
    lark_messages = [
        {
            "message_id": "m1",
            "chat_id": "c1",
            "sender_id": "u1",
            "sender_name": "Alice",
            "text": "重复消息",
            "created_at": "2026-05-05T10:00:00",
            "source": "lark_cli",
        },
        {
            "message_id": "m2",
            "chat_id": "c1",
            "sender_id": "u2",
            "sender_name": "Bob",
            "text": "新消息",
            "created_at": "2026-05-05T10:01:00",
            "source": "lark_cli",
        },
    ]

    merged = merge_messages(event_messages, lark_messages)

    assert [item.message_id for item in merged] == ["m1", "m2"]
    assert merged[0].source == "event_cache"


def test_build_llm_context_keeps_recent_and_trigger_message():
    messages = [
        {
            "message_id": f"m{i}",
            "chat_id": "c1",
            "sender_name": f"User{i}",
            "text": f"历史消息 {i}",
            "created_at": f"2026-05-05T10:{i:02d}:00",
        }
        for i in range(1, 8)
    ]

    context = build_llm_context(messages, "请生成总结文档", max_items=3)

    assert "请生成总结文档" in context
    assert "历史消息 7" in context
    assert "User7" in context


def test_llm_context_filters_agent_delivery_noise():
    messages = [
        {
            "message_id": "bot1",
            "chat_id": "c1",
            "sender_name": "AgentPilot",
            "role": "bot",
            "text": "AgentPilot 已完成：文档 v1: http://localhost:8000/artifacts/a.md | PPT v1: http://localhost:8000/artifacts/b.html",
            "created_at": "2026-05-05T10:00:00",
        },
        {
            "message_id": "u1",
            "chat_id": "c1",
            "sender_name": "Alice",
            "text": "Billie Eilish 的音乐风格要写清楚",
            "created_at": "2026-05-05T10:01:00",
        },
    ]

    context = build_llm_context(messages, "生成总结文档", max_items=5)

    assert "AgentPilot 已完成" not in context
    assert "localhost:8000/artifacts" not in context
    assert "Billie Eilish 的音乐风格要写清楚" in context
    assert "生成总结文档" in context


def test_relevance_selection_prefers_current_project_messages():
    messages = [
        {
            "message_id": "old1",
            "chat_id": "c1",
            "sender_name": "A",
            "text": "上周报名系统要支持二维码签到和教师审核",
            "created_at": "2026-05-05T09:00:00",
        },
        {
            "message_id": "rel1",
            "chat_id": "c1",
            "sender_name": "B",
            "text": "Billie Eilish 的音乐风格包括低语唱法、电子流行和暗黑氛围",
            "created_at": "2026-05-05T09:01:00",
        },
        {
            "message_id": "rel2",
            "chat_id": "c1",
            "sender_name": "C",
            "text": "代表作品可以写 bad guy 和 Ocean Eyes",
            "created_at": "2026-05-05T09:02:00",
        },
    ]

    selected = select_relevant_messages(messages, "生成 Billie Eilish 介绍总结文档，包含音乐风格和代表作品", max_items=2)
    selected_text = "\n".join(item.text for item in selected)

    assert "Billie Eilish" in selected_text
    assert "代表作品" in selected_text
    assert "二维码签到" not in selected_text
