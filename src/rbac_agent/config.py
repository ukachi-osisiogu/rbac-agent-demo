"""Typed configuration loaded from environment variables and an optional .env file.

All settings live here so nothing else in the codebase reads os.environ directly.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM
    llm_api_key: SecretStr | None = None
    llm_model: str = "gpt-4.1-mini"
    llm_base_url: str | None = None
    llm_max_tool_rounds: int = Field(default=5, ge=1, le=20)

    # Identity provider
    pocketbase_url: str = "http://localhost:8090"
    pocketbase_timeout_s: float = 5.0

    # Data
    database_path: Path = Path("data/app.db")
    seed_on_startup: bool = True

    # Service
    host: str = "0.0.0.0"  # noqa: S104 - bound inside a container
    port: int = 8000
    log_level: str = "INFO"

    @field_validator("llm_api_key", mode="before")
    @classmethod
    def _empty_key_is_none(cls, v: object) -> object:
        return None if v in ("", None) else v

    @field_validator("llm_base_url", mode="before")
    @classmethod
    def _empty_url_is_none(cls, v: object) -> object:
        return None if v in ("", None) else v

    @property
    def llm_configured(self) -> bool:
        return self.llm_api_key is not None


@lru_cache
def get_settings() -> Settings:
    return Settings()
