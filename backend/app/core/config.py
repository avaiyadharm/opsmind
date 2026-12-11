"""Environment-based settings. Never hardcode secrets: everything comes from env / .env."""

from __future__ import annotations

import secrets
import warnings
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OPSMIND_", env_file=".env", extra="ignore", protected_namespaces=("settings_",))

    env: Literal["development", "test", "production"] = "development"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite+aiosqlite:///./opsmind.db"
    db_pool_size: int = 10
    redis_url: str | None = None  # None => in-process queue + memory rate limiter (dev only)
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    # Enrollment key lets new agents self-register into the default org (rotate in prod).
    agent_enrollment_key: str = ""
    rate_limit_per_minute: int = 600
    max_request_bytes: int = 2_000_000
    max_upload_bytes: int = 10_000_000

    otlp_traces_endpoint: str = ""
    trace_sample_ratio: float = Field(default=0.05, ge=0, le=1)

    # Workers
    run_workers_inprocess: bool = True
    worker_concurrency: int = 2
    # Number of analysis shards. Run one ML worker per shard (`--shard i`); a server's sliding
    # windows then live in exactly one worker, so analysis scales horizontally without races.
    analysis_shards: int = Field(default=1, ge=1, le=256)
    task_max_retries: int = 3

    # Retention
    metrics_retention_days: int = 14
    logs_retention_days: int = 7

    # Incident engine
    incident_group_window_seconds: int = 600
    incident_cooldown_seconds: int = 300
    anomaly_min_consecutive: int = 2
    heartbeat_timeout_seconds: int = 90

    # ML
    model_dir: str = "artifacts/models"
    active_detector: str = "isolation_forest"
    # per-host baselining: samples (5 s each) before a server gets its own threshold; 0 = off
    host_calibration_samples: int = Field(default=360, ge=0)
    # slope-based detector for slow memory/disk growth, alongside the point-anomaly model
    trend_detection: bool = True

    # RAG / AI
    qdrant_url: str | None = None  # None => embedded local Qdrant at qdrant_path
    qdrant_path: str = "./data/qdrant"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_backend: Literal["auto", "sentence-transformers", "hashing"] = "auto"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    enable_reranker: bool = False
    llm_provider: Literal["deterministic", "ollama", "openai_compatible", "anthropic"] = "deterministic"
    llm_hybrid_routing: bool = False
    llm_model: str = "llama3.2:3b"
    llm_base_url: str = "http://localhost:11434"
    llm_api_key: str = ""
    llm_timeout_seconds: float = 60.0
    llm_num_threads: int | None = None  # Ollama CPU threads; set to the container's CPU limit
    context_token_budget: int = 3000

    simulation_mode_label: str = "SIMULATED"

    # Notifications (optional): POST incident.created / escalations to a webhook
    notify_webhook_url: str | None = None
    notify_min_severity: Literal["info", "low", "medium", "high", "critical"] = "high"
    notify_webhook_secret: str = ""  # HMAC-SHA256 signing key (X-OpsMind-Signature)

    @model_validator(mode="after")
    def _secrets(self) -> Settings:
        if not self.jwt_secret:
            if self.env == "production":
                raise ValueError("OPSMIND_JWT_SECRET must be set in production")
            self.jwt_secret = secrets.token_urlsafe(48)
            if self.env == "development":
                warnings.warn("OPSMIND_JWT_SECRET not set: using an ephemeral dev secret (tokens reset on restart)", stacklevel=2)
        if self.env == "production" and self.database_url.startswith("sqlite"):
            raise ValueError("SQLite is for development/tests only; set OPSMIND_DATABASE_URL to PostgreSQL")
        return self

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
