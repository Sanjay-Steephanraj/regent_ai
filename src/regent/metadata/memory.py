"""In-memory metadata store for hermetic tests and quick local experiments.

Same contract as the Postgres store, no database required. Not for production.
"""

from __future__ import annotations

from itertools import count

from regent.domain.models import Chunk
from regent.metadata.base import MetadataStore


class InMemoryMetadataStore(MetadataStore):
    def __init__(self) -> None:
        self._rows: dict[int, Chunk] = {}
        self._ids = count(1)

    def init_schema(self) -> None:  # nothing to create
        return

    def upsert_chunks(self, chunks: list[Chunk]) -> None:
        for c in chunks:
            self._rows[c.chunk_id] = c

    def get_chunks(self, chunk_ids: list[int]) -> dict[int, Chunk]:
        return {cid: self._rows[cid] for cid in chunk_ids if cid in self._rows}

    def next_chunk_id(self) -> int:
        return next(self._ids)

    def clear(self) -> None:
        self._rows.clear()
        self._ids = count(1)
