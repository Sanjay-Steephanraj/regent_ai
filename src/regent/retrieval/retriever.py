"""Role-scoped retriever.

Given a user's roles and a query, embed the query with the SAME model used at
ingest, search ONLY the user's role indexes, join metadata for citations, and apply
the confidence threshold (plan §5: below threshold -> caller should fall back rather
than force an answer).

Defense in depth: although the per-role FAISS partition already makes cross-role
retrieval impossible, we re-check each hit's allowed_roles against the caller's roles
and drop (loudly) anything that doesn't match. If this ever fires, it means an
ingestion bug put a vector in the wrong index — we fail safe, not open.
"""

from __future__ import annotations

from dataclasses import dataclass

from regent.domain.models import RetrievedChunk
from regent.domain.roles import Role
from regent.llm.base import EmbeddingClient
from regent.logging import get_logger
from regent.metadata.base import MetadataStore
from regent.vectorstore.base import VectorIndex

log = get_logger(__name__)


@dataclass
class RetrievalResult:
    """Outcome of a retrieval call."""

    chunks: list[RetrievedChunk]
    confident: bool  # True if the top hit met the similarity threshold

    @property
    def is_empty(self) -> bool:
        return not self.chunks


class Retriever:
    def __init__(
        self,
        embedder: EmbeddingClient,
        index: VectorIndex,
        metadata: MetadataStore,
        *,
        top_k: int = 8,
        similarity_threshold: float = 0.30,
    ) -> None:
        self._embedder = embedder
        self._index = index
        self._metadata = metadata
        self._top_k = top_k
        self._threshold = similarity_threshold

    def retrieve(self, roles: list[Role], query: str) -> RetrievalResult:
        if not roles:
            raise ValueError("retrieve() requires at least one role")
        query = query.strip()
        if not query:
            return RetrievalResult(chunks=[], confident=False)

        query_vec = self._embedder.embed_one(query)
        hits = self._index.search(roles, query_vec, self._top_k)
        if not hits:
            log.info("retrieve.no_hits", roles=[r.value for r in roles])
            return RetrievalResult(chunks=[], confident=False)

        meta = self._metadata.get_chunks([h.chunk_id for h in hits])
        caller_roles = set(roles)

        results: list[RetrievedChunk] = []
        for hit in hits:
            chunk = meta.get(hit.chunk_id)
            if chunk is None:
                # Vector exists but metadata is missing — skip and flag.
                log.warning("retrieve.missing_metadata", chunk_id=hit.chunk_id)
                continue
            if not caller_roles.intersection(chunk.allowed_roles):
                # Should be impossible with per-role indexes. Fail safe + alarm.
                log.error(
                    "retrieve.acl_violation",
                    chunk_id=hit.chunk_id,
                    doc_id=chunk.doc_id,
                    chunk_roles=[r.value for r in chunk.allowed_roles],
                    caller_roles=[r.value for r in roles],
                )
                continue
            results.append(RetrievedChunk(chunk=chunk, score=hit.score))

        confident = bool(results) and results[0].score >= self._threshold
        log.info(
            "retrieve.done",
            roles=[r.value for r in roles],
            returned=len(results),
            top_score=round(results[0].score, 4) if results else None,
            confident=confident,
        )
        return RetrievalResult(chunks=results, confident=confident)
