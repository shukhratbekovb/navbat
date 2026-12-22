from functools import lru_cache

from pydantic import PostgresDsn, RedisDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Paths are relative to the working directory: works both from backend/
        # (make run, VS Code, pytest) and from the repo root. Later files win.
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",  # .env also holds docker-compose vars (POSTGRES_*, *_PORT)
    )

    # Required: the app fails at startup if they are missing or malformed.
    database_url: PostgresDsn
    redis_url: RedisDsn

    db_echo: bool = False  # log SQL queries


@lru_cache
def get_settings() -> Settings:
    return Settings()
