"""Vector index interface.

Access control is enforced *here*, structurally: the index is partitioned by role,
and a search only ever touches the index(es) for the caller's role(s). This is the
non-negotiable enforcement point from plan §5.1 — not a post-filter on shared results.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from regent.domain.roles import Role


@dataclass(frozen=True)
class SearchHit:
    """A raw vector-store hit: a chunk id and its similarity score."""

    chunk_id: int
    score: float


class VectorIndex(ABC):
    """A role-partitioned similarity index."""

    @abstractmethod
    def add(self, role: Role, chunk_id: int, vector: list[float]) -> None:
        """Add one chunk vector to a single role's index."""

    @abstractmethod
    def search(self, roles: list[Role], query_vector: list[float], top_k: int) -> list[SearchHit]:
        """Search only the given roles' indexes; return up to top_k hits overall.

        A caller passing roles=[PARENT] can never receive a chunk that lives solely
        in another role's index. Duplicate chunk_ids across roles are de-duplicated,
        keeping the highest score.
        """

    @abstractmethod
    def persist(self) -> None:
        """Flush all role indexes to durable storage."""

    @abstractmethod
    def reset(self) -> None:
        """Drop all vectors (used by full re-ingest)."""
