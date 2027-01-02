"""Application configuration loaded strictly from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings (no hardcoded secrets)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "production", "test"] = "development"
    database_url: str = Field(
        default="postgresql+psycopg://creditpulse:change_me@127.0.0.1:5432/creditpulse"
    )
    test_database_url: str = Field(
        default="postgresql+psycopg://creditpulse:change_me@127.0.0.1:5432/creditpulse_test"
    )
    jwt_secret_key: str = Field(default="replace_with_at_least_32_random_characters_secret_key")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    cors_allowed_origin: str = "http://localhost:5173"
    model_artifacts_dir: Path = Path("ml/artifacts")

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
