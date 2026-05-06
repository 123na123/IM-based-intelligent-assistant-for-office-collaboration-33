from functools import lru_cache
import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic_settings import BaseSettings, SettingsConfigDict


ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    app_name: str = "AgentPilot for Feishu"
    database_url: str = "sqlite:///./agent_pilot.db"
    lark_cli_enabled: bool = False
    lark_default_chat_id: str = ""
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: int = 180
    llm_max_retries: int = 1
    demo_safe_mode: bool = True
    agentpilot_feishu_progress_push: bool = True
    agent_use_llm_router: bool = True
    agent_use_llm_planner: bool = True
    agent_max_skills: int = 6
    artifacts_dir: Path = Path(__file__).resolve().parents[2] / "artifacts"
    public_base_url: str = "http://localhost:8000"

    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    env_values = dotenv_values(ENV_FILE)
    settings.llm_base_url = os.getenv("LLM_BASE_URL") or os.getenv("base_url") or env_values.get("LLM_BASE_URL") or env_values.get("base_url") or settings.llm_base_url
    settings.llm_model = os.getenv("LLM_MODEL") or os.getenv("model") or env_values.get("LLM_MODEL") or env_values.get("model") or settings.llm_model
    settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
    return settings
