from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_SEED_DIR = ROOT_DIR / "data" / "seed"
FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: str = "auto"  # auto | openrouter | groq | gemini
    openrouter_api_key: str = ""
    openrouter_model: str = "nvidia/nemotron-3.5-lightning:free"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3-flash-preview"
    database_url: str = f"sqlite+aiosqlite:///{(ROOT_DIR / 'data' / 'twiggy.db').as_posix()}"
    simulator_step_seconds: int = 6
    confirmation_ttl_seconds: int = 600
    high_value_threshold: int = 2000
    cors_origins: str = "*"
    app_env: str = "development"
    port: int = 8000


@lru_cache
def get_settings() -> Settings:
    return Settings()
