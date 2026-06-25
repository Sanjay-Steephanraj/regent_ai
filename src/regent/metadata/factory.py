"""Construct the configured MetadataStore."""

from __future__ import annotations

from regent.config import Settings
from regent.metadata.base import MetadataStore


def build_metadata_store(settings: Settings) -> MetadataStore:
    # Milestone 1 uses Postgres in all real runs; tests inject InMemoryMetadataStore
    # directly. A future "sqlite" / "memory" provider switch can live here.
    from regent.metadata.postgres import PostgresMetadataStore

    return PostgresMetadataStore(settings.database_url)
