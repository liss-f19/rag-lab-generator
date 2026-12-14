"""Application settings, read from environment variables or a .env file (NFR-20)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = "postgresql+psycopg://rag:rag@localhost:5432/rag_lab"
    redis_url: str = "redis://localhost:6379/0"
    queue_backend: Literal["rq", "inline"] = "rq"
    queue_name: str = "rag-lab"
    job_timeout_seconds: int = Field(default=1800, gt=0)

    file_storage_dir: Path = Path("./data/files")
    chroma_persist_directory: Path = Path("./data/chroma")

    # "auto": Ollama if it runs and has the model, otherwise the OpenAI-compatible
    # API if OPENAI_BASE_URL, OPENAI_API_KEY, and its model name are set. The
    # choice is made once, when the worker starts.
    embedding_provider: Literal["auto", "ollama", "openai", "hashing"] = "auto"
    embedding_model: str = "bge-m3"
    hashing_dimensions: int = Field(default=1024, ge=64)
    openai_api_key: SecretStr | None = None
    openai_base_url: str | None = None
    openai_embedding_model: str | None = None
    openai_llm_model: str | None = None
    # Higher than llm_max_output_tokens: hidden reasoning tokens count as output.
    openai_llm_max_output_tokens: int = Field(default=16000, ge=256)
    openai_llm_timeout_seconds: float = Field(default=300.0, gt=0)
    openai_timeout_seconds: float = Field(default=30.0, gt=0)
    openai_max_retries: int = Field(default=3, ge=0)

    # Local models through Ollama (free, nothing leaves the machine).
    ollama_base_url: str = "http://localhost:11434"
    ollama_timeout_seconds: float = Field(default=1200.0, gt=0)

    # Assignment generation.
    llm_provider: Literal["auto", "ollama", "openai", "fake"] = "auto"
    llm_model: str = "qwen2.5:7b"
    llm_num_ctx: int = Field(default=12288, ge=2048)
    llm_temperature: float = Field(default=0.2, ge=0, le=2)
    llm_max_output_tokens: int = Field(default=3072, ge=256)
    generation_mandatory_top_k: int = Field(default=8, ge=1, le=30)
    generation_context_top_k: int = Field(default=4, ge=0, le=30)

    # Built web client; served at / when the folder exists.
    web_dist_dir: Path = Path("./web/dist")

    token_signing_key: SecretStr = Field(min_length=32)
    token_ttl_minutes: int = Field(default=12 * 60, gt=0)

    max_upload_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    chunk_max_chars: int = Field(default=1200, ge=100)
    chunk_overlap_chars: int = Field(default=150, ge=0)
    retrieval_default_top_k: int = Field(default=5, ge=1, le=50)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
