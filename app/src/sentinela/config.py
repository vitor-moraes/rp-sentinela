"""Runtime settings, read from environment variables or the repo-root ``.env``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    project_name: str = "rp-sentinela"  # Compose project, telemetry service name, User-Agent

    database_url: str = "postgresql://app:app@localhost:5432/app"

    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    embedding_model: str = "qwen/qwen3-embedding-8b"
    # Must match the vector(N) column created by the migrations.
    embedding_dim: int = 1024
    embedding_batch_size: int = 64

    chat_model: str = "anthropic/claude-haiku-5.5"  # writes the answers
    topic_model: str = "anthropic/claude-haiku-5.5"  # labels each act with its topics at ingestion
    judge_model: str = "anthropic/claude-haiku-5.5"  # scores them in evaluations
    planner_model: str = "anthropic/claude-sonnet-5.5"  # plans which tools a question needs
    executor_model: str = "anthropic/claude-sonnet-5.5"  # calls the planned tools and writes the answer
    memory_episodes: int = 3  # episodes of other sessions recalled per question
    memory_min_similarity: float = 0.5  # cosine similarity an episode needs to be recalled
    digest_model: str = "anthropic/claude-haiku-5.5"  # writes the topic digests; the same model judges their readability
    retrieval_k: int = 8  # chunks retrieved per question, then grouped into acts
    retrieval_mode: Literal["vector", "hybrid"] = "hybrid"
    # Reranking: search rerank_candidates chunks, score them with an OpenRouter rerank model,
    # keep the best rerank_top_n acts.
    rerank_enabled: bool = True
    rerank_model: str = "cohere/rerank-5-fast"
    rerank_candidates: int = 30
    rerank_top_n: int = 3

    news_feed_url: str = "https://www.acidadeon.com/ribeiraopreto/feed/"
    news_timeout_seconds: int = 30

    data_dir: Path = REPO_ROOT / "data" / "gazette"

    gateway_call_timeout_seconds: float = 30  # one MCP call through the gateway
    gateway_cooldown_seconds: float = 60  # how long a failed server stays unavailable

    telemetry_enabled: bool = True
    otel_exporter_otlp_endpoint: str = "http://localhost:4318"
    otel_service_name: str | None = None  # defaults to project_name
    telemetry_capture_content: bool = True  # question and answer text on spans
    grafana_port: int = 3000

    @property
    def sqlalchemy_url(self) -> str:
        """Alembic goes through SQLAlchemy, which needs the psycopg 3 driver named."""
        return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
