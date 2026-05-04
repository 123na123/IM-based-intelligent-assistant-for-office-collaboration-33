import argparse
import asyncio
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))


def configure(mode: str) -> None:
    if mode == "offline":
        os.environ["LLM_API_KEY"] = ""
        os.environ["AGENT_USE_LLM_ROUTER"] = "false"
        os.environ["AGENT_USE_LLM_PLANNER"] = "false"
        os.environ["LARK_CLI_ENABLED"] = "false"
    else:
        os.environ.setdefault("DEMO_SAFE_MODE", "true")
        os.environ["LARK_CLI_ENABLED"] = "false"


async def run_case(command: str, recent_messages: list[dict]) -> None:
    from app.agent.orchestrator import orchestrator
    from app.services.task_service import task_service

    task = await orchestrator.start_task(command, chat_id="oc_demo", use_mock_messages=True, recent_messages=recent_messages)
    for _ in range(160):
        await asyncio.sleep(0.25)
        latest = task_service.get(task.task_id)
        if latest and latest.status in {"completed", "failed"}:
            print(f"\nCASE: {command}")
            print(f"task_id={latest.task_id} status={latest.status} progress={latest.progress} intent={latest.intent}")
            print("steps=" + ", ".join(f"{s.step_id}:{s.metadata.get('skill_name', s.tool)}:{s.status}" for s in latest.steps))
            print("artifacts=" + ", ".join(f"{a.artifact_type}:{a.title}" for a in latest.artifacts))
            print("logs=" + " | ".join(log.message for log in latest.logs[:8]))
            return
    print(f"TIMEOUT: {command}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["offline", "online"], default="offline")
    args = parser.parse_args()
    configure(args.mode)

    recent_messages = [
        {"sender": "u1", "text": "我们想做一个智能客服系统，解决人工回复慢的问题。"},
        {"sender": "u2", "text": "需要支持知识库问答、工单转人工、满意度统计。"},
        {"sender": "u3", "text": "老师比较关心业务流程、落地计划、负责人和截止时间。"},
    ]
    cases = [
        "根据刚才群聊讨论，整理一份项目方案文档，并发到群里。",
        "把刚才讨论的任务拆成表格，列出负责人、截止时间和当前状态。",
        "生成 6 页汇报 PPT。",
    ]
    for command in cases:
        await run_case(command, recent_messages)


if __name__ == "__main__":
    asyncio.run(main())
