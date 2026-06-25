"""Metadata store interface.

FAISS returns int64 ids and scores; this store turns those ids back into citable
chunks (doc, title, version, section_path, allowed_roles). Backed by Postgres in
production (plan §2/§4.2), keyed by FAISS vector id.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from regent.domain.models import Chunk


class MetadataStore(ABC):
    @abstractmethod
    def init_schema(self) -> None:
        """Create tables if they do not exist."""

    @abstractmethod
    def upsert_chunks(self, chunks: list[Chunk]) -> None:
        """Insert or replace chunk metadata rows, keyed by chunk_id."""

    @abstractmethod
    def get_chunks(self, chunk_ids: list[int]) -> dict[int, Chunk]:
        """Fetch chunk metadata for the given ids. Missing ids are simply absent."""

    @abstractmethod
    def next_chunk_id(self) -> int:
        """Allocate a fresh, never-before-used chunk id (monotonic)."""

    @abstractmethod
    def clear(self) -> None:
        """Remove all chunk rows (used by full re-ingest)."""
