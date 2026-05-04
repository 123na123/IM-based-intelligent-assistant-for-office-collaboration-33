import asyncio
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"


async def main() -> int:
    env = dotenv_values(ENV_FILE)
    api_key = (env.get("LLM_API_KEY") or "").strip()
    base_url = (env.get("LLM_BASE_URL") or env.get("base_url") or "https://api.openai.com/v1").strip().rstrip("/")
    model = (env.get("LLM_MODEL") or env.get("model") or "gpt-4o-mini").strip()

    print(f"env file: {ENV_FILE}")
    print(f"llm_configured: {bool(api_key)}")
    print(f"llm_base_url: {base_url}")
    print(f"llm_model: {model}")
    if not api_key:
        print("LLM_API_KEY is empty")
        return 1

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "你是一个中文办公助手。"},
                        {"role": "user", "content": "请用一句话总结：智能客服系统需要支持知识库问答、工单转人工、满意度统计。"},
                    ],
                    "temperature": 1,
                },
            )
        print(f"status_code: {response.status_code}")
        print(response.text[:2000])
        return 0 if response.is_success else 2
    except Exception as exc:
        print(f"request_failed: {type(exc).__name__}: {exc}")
        return 3


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
