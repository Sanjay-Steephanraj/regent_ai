"""Application configuration, loaded from environment / .env.

Every assumption from the implementation plan (§13) that could change is surfaced
here as config rather than hardcoded, so flipping it is a one-line edit.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class EmbeddingProvider(StrEnum):
    AZURE_OPENAI = "azure_openai"
    FAKE = "fake"


class Settings(BaseSettings):
    """Process-wide settings. Field names map to env vars via the prefixes below."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # ── Embeddings provider ──────────────────────────────────────────────────
    embedding_provider: EmbeddingProvider = Field(
        default=EmbeddingProvider.AZURE_OPENAI, alias="REGENT_EMBEDDING_PROVIDER"
    )
    embedding_dim: int = Field(default=3072, alias="REGENT_EMBEDDING_DIM")

    # ── Azure OpenAI ─────────────────────────────────────────────────────────
    azure_openai_endpoint: str | None = Field(default=None, alias="AZURE_OPENAI_ENDPOINT")
    azure_openai_api_key: str | None = Field(default=None, alias="AZURE_OPENAI_API_KEY")
    azure_openai_api_version: str = Field(
        default="2024-06-01", alias="AZURE_OPENAI_API_VERSION"
    )
    azure_openai_embedding_deployment: str = Field(
        default="text-embedding-3-large", alias="AZURE_OPENAI_EMBEDDING_DEPLOYMENT"
    )
    # Chat models (Phase 2). Deployment names you gave the GPT-4o / GPT-4o-mini models.
    azure_openai_chat_deployment: str = Field(
        default="gpt-4o", alias="AZURE_OPENAI_CHAT_DEPLOYMENT"
    )
    azure_openai_chat_mini_deployment: str = Field(
        default="gpt-4o-mini", alias="AZURE_OPENAI_CHAT_MINI_DEPLOYMENT"
    )

    # ── Generation tuning ────────────────────────────────────────────────────
    # 0.0 = most deterministic / least "creative" — right for grounded factual answers.
    gen_temperature: float = Field(default=0.0, alias="REGENT_GEN_TEMPERATURE")
    gen_max_tokens: int = Field(default=800, alias="REGENT_GEN_MAX_TOKENS")

    # ── Metadata store ───────────────────────────────────────────────────────
    database_url: str = Field(
        default="postgresql+psycopg://regent:regent@localhost:5432/regent",
        alias="REGENT_DATABASE_URL",
    )

    # ── Local storage ────────────────────────────────────────────────────────
    documents_dir: Path = Field(default=Path("data/documents"), alias="REGENT_DOCUMENTS_DIR")
    index_dir: Path = Field(default=Path("data/indexes"), alias="REGENT_INDEX_DIR")
    acl_matrix_path: Path = Field(
        default=Path("config/acl_matrix.yaml"), alias="REGENT_ACL_MATRIX_PATH"
    )

    # ── Retrieval tuning ─────────────────────────────────────────────────────
    top_k: int = Field(default=8, alias="REGENT_TOP_K")
    similarity_threshold: float = Field(default=0.30, alias="REGENT_SIMILARITY_THRESHOLD")
    chunk_tokens: int = Field(default=700, alias="REGENT_CHUNK_TOKENS")
    chunk_overlap: int = Field(default=100, alias="REGENT_CHUNK_OVERLAP")

    log_level: str = Field(default="INFO", alias="REGENT_LOG_LEVEL")

    def chat_available(self) -> bool:
        """True if grounded answer generation can run (Azure chat configured).

        When False, the app still does retrieval and shows cited sources, but
        defers the written answer until Azure credentials are in place.
        """
        return (
            self.embedding_provider is EmbeddingProvider.AZURE_OPENAI
            and bool(self.azure_openai_endpoint)
            and bool(self.azure_openai_api_key)
        )

    def require_azure(self) -> None:
        """Fail fast with a clear message if Azure is selected but unconfigured."""
        if self.embedding_provider is not EmbeddingProvider.AZURE_OPENAI:
            return
        missing = [
            name
            for name, val in (
                ("AZURE_OPENAI_ENDPOINT", self.azure_openai_endpoint),
                ("AZURE_OPENAI_API_KEY", self.azure_openai_api_key),
            )
            if not val
        ]
        if missing:
            raise RuntimeError(
                "Azure OpenAI is selected (REGENT_EMBEDDING_PROVIDER=azure_openai) but "
                f"these env vars are unset: {', '.join(missing)}. "
                "Set them in .env, or use REGENT_EMBEDDING_PROVIDER=fake for offline dev."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
