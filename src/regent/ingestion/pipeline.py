"""Ingestion orchestrator (plan §4.2).

Steps, per the plan:
  1. Load source docs + their ACL from config.
  2. Parse to clean text, preserving section structure.
  3. Chunk semantically, keeping section_path per chunk.
  4. Embed each chunk with the configured embedding model.
  5. Add each vector to the FAISS index of EVERY allowed role; write chunk metadata
     (doc/section/version/allowed_roles) to the metadata store, keyed by vector id.
  6. Persist the index files.

This is a full rebuild: it resets the index and clears metadata first, so the
published state always matches the current ACL matrix (no stale chunks linger).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from regent.domain.models import Chunk
from regent.ingestion.acl import DocumentSource
from regent.ingestion.chunker import chunk_sections
from regent.ingestion.parser import parse_file
from regent.llm.base import EmbeddingClient
from regent.logging import get_logger
from regent.metadata.base import MetadataStore
from regent.vectorstore.base import VectorIndex

log = get_logger(__name__)

# Embed in batches to bound request size and memory.
_EMBED_BATCH = 128


@dataclass
class IngestReport:
    documents: int = 0
    chunks: int = 0
    vectors_added: int = 0  # chunks * allowed_roles (shared docs counted per role)
    per_role: dict[str, int] = field(default_factory=dict)


class IngestionPipeline:
    def __init__(
        self,
        embedder: EmbeddingClient,
        index: VectorIndex,
        metadata: MetadataStore,
        *,
        chunk_tokens: int = 700,
        chunk_overlap: int = 100,
    ) -> None:
        self._embedder = embedder
        self._index = index
        self._metadata = metadata
        self._chunk_tokens = chunk_tokens
        self._chunk_overlap = chunk_overlap

    def run(self, sources: list[DocumentSource]) -> IngestReport:
        log.info("ingest.start", documents=len(sources), model=self._embedder.model_id)
        self._metadata.init_schema()
        self._index.reset()
        self._metadata.clear()

        report = IngestReport()
        for src in sources:
            report_for_doc = self._ingest_document(src)
            report.documents += 1
            report.chunks += report_for_doc[0]
            report.vectors_added += report_for_doc[1]
            for role, n in report_for_doc[2].items():
                report.per_role[role] = report.per_role.get(role, 0) + n

        self._index.persist()
        log.info(
            "ingest.done",
            documents=report.documents,
            chunks=report.chunks,
            vectors_added=report.vectors_added,
            **report.per_role,
        )
        return report

    def _ingest_document(self, src: DocumentSource) -> tuple[int, int, dict[str, int]]:
        meta = src.meta
        sections = parse_file(src.path)
        text_chunks = chunk_sections(
            sections, max_tokens=self._chunk_tokens, overlap_tokens=self._chunk_overlap
        )
        if not text_chunks:
            log.warning("ingest.empty_document", doc_id=meta.doc_id)
            return (0, 0, {})

        # Build Chunk records with freshly allocated ids.
        chunks: list[Chunk] = []
        for tc in text_chunks:
            chunk_id = self._metadata.next_chunk_id()
            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    doc_id=meta.doc_id,
                    title=meta.title,
                    version=meta.version,
                    section_path=tc.section_path,
                    text=tc.text,
                    allowed_roles=meta.allowed_roles,
                    token_count=tc.token_count,
                    source_uri=meta.source_uri,
                )
            )

        # Embed in batches.
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), _EMBED_BATCH):
            batch = chunks[start : start + _EMBED_BATCH]
            vectors.extend(self._embedder.embed([c.text for c in batch]))

        # Persist metadata, then add vectors to each allowed role's index.
        self._metadata.upsert_chunks(chunks)
        per_role: dict[str, int] = {}
        vectors_added = 0
        for chunk, vec in zip(chunks, vectors, strict=True):
            for role in chunk.allowed_roles:
                self._index.add(role, chunk.chunk_id, vec)
                per_role[role.value] = per_role.get(role.value, 0) + 1
                vectors_added += 1

        log.info(
            "ingest.document",
            doc_id=meta.doc_id,
            chunks=len(chunks),
            roles=[r.value for r in meta.allowed_roles],
        )
        return (len(chunks), vectors_added, per_role)
