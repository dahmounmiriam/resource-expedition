"""Server configuration, read from the environment or the .env file in the project folder."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = Field("sqlite+aiosqlite:///./expedition.db", description="Postgres in Docker, SQLite otherwise")
    redis_url: str | None = Field(None, description="Leave empty to distribute events in memory")
    cors_origins: str = "http://localhost:3200,http://127.0.0.1:3200"
    log_level: str = "INFO"
    log_json: bool = True
    save_every_turns: int = Field(5, ge=1)

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    # Into the environment, not only into Settings, because the model clients read their keys there.
    load_dotenv(Path(__file__).resolve().parents[3] / ".env")
    return Settings()
