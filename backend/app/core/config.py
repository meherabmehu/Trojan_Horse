"""Application configuration loaded from environment variables."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- Application ----------------------------------------------------
    APP_NAME: str = "Nirmol"
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    API_V1_PREFIX: str = "/api/v1"
    DEBUG: bool = True

    # ---- Database -------------------------------------------------------
    # PostgreSQL is the target database for every environment.
    DATABASE_URL: str = (
        "postgresql+asyncpg://nirmol:nirmol@localhost:5432/nirmol"
    )
    DB_POOL_SIZE: int = 20
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_RECYCLE: int = 1800
    DB_ECHO: bool = False

    # ---- Security -------------------------------------------------------
    SECRET_KEY: str = "change-me-in-production-please-use-a-long-random-string"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    JWT_ALGORITHM: str = "HS256"

    # ---- CORS -----------------------------------------------------------
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # ---- Rate limiting --------------------------------------------------
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS: int = 300
    RATE_LIMIT_WINDOW_SECONDS: int = 60

    # ---- Domain rules (Problem Statement constants) ---------------------
    MAX_VAN_TRIPS_PER_DAY: int = 2
    MAX_TRUCK_HOURS_PER_DAY: float = 8.0
    STS_FILL_ALERT_PCT: float = 80.0
    WEIGHT_VARIANCE_TOLERANCE_PCT: float = 5.0
    PICKUP_SLA_HOURS: float = 12.0

    # ---- AI -------------------------------------------------------------
    # >>> PLACEHOLDER: put your free Groq key here (or in backend/.env) <<<
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"

    # Optional secondary provider; leave blank to disable.
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"

    AI_ENABLED: bool = True
    AI_TIMEOUT_SECONDS: float = 12.0
    AI_MAX_RETRIES: int = 2
    AI_CACHE_TTL_SECONDS: int = 300

    # ---- Scheduler ------------------------------------------------------
    SCHEDULER_ENABLED: bool = True
    FORECAST_INTERVAL_MINUTES: int = 5
    ANOMALY_SCAN_INTERVAL_MINUTES: int = 10

    @field_validator("DATABASE_URL")
    @classmethod
    def _normalise_db_url(cls, v: str) -> str:
        """Accept plain postgres URLs and upgrade them to the async driver."""
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        if v.startswith("postgres://"):
            return v.replace("postgres://", "postgresql+asyncpg://", 1)
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return "postgresql" in self.DATABASE_URL

    @property
    def ai_configured(self) -> bool:
        return bool(self.GROQ_API_KEY or self.GEMINI_API_KEY)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
