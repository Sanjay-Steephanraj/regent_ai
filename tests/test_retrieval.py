"""Retrieval smoke tests and confidence/threshold behavior."""

from __future__ import annotations

from regent.domain.roles import Role
from regent.llm.fake import FakeEmbeddingClient
from regent.metadata.memory import InMemoryMetadataStore
from regent.retrieval.retriever import Retriever
from regent.vectorstore.faiss_store import FaissVectorIndex
from tests.conftest import IngestedSystem


def test_parent_finds_tuition_answer(ingested_system: IngestedSystem) -> None:
    result = ingested_system.retriever.retrieve([Role.PARENT], "when is tuition due?")
    assert not result.is_empty
    assert any(rc.chunk.doc_id == "family-handbook-2026" for rc in result.chunks)


def test_citation_format(ingested_system: IngestedSystem) -> None:
    result = ingested_system.retriever.retrieve([Role.PARENT], "tuition late fee")
    citation = result.chunks[0].chunk.citation()
    assert "Family Handbook" in citation
    assert "2026" in citation


def test_empty_query_returns_empty(ingested_system: IngestedSystem) -> None:
    result = ingested_system.retriever.retrieve([Role.PARENT], "   ")
    assert result.is_empty
    assert result.confident is False


def test_threshold_gates_confidence(tmp_path) -> None:
    # Build a tiny index and set a threshold above any achievable score.
    embedder = FakeEmbeddingClient(dim=64)
    index = FaissVectorIndex(tmp_path, dim=embedder.dim, model_id=embedder.model_id)
    metadata = InMemoryMetadataStore()
    metadata.init_schema()

    from regent.domain.models import Chunk

    cid = metadata.next_chunk_id()
    chunk = Chunk(
        chunk_id=cid,
        doc_id="d",
        title="Doc",
        version="1",
        section_path="1. S",
        text="the front office opens at eight",
        allowed_roles=[Role.PARENT],
    )
    metadata.upsert_chunks([chunk])
    index.add(Role.PARENT, cid, embedder.embed_one(chunk.text))

    high = Retriever(embedder, index, metadata, top_k=3, similarity_threshold=1.01)
    res = high.retrieve([Role.PARENT], "front office hours")
    assert not res.is_empty  # we still return candidates
    assert res.confident is False  # but flag low confidence -> caller falls back


def test_scores_are_descending(ingested_system: IngestedSystem) -> None:
    result = ingested_system.retriever.retrieve([Role.PARENT], "uniform dress code shoes")
    scores = [rc.score for rc in result.chunks]
    assert scores == sorted(scores, reverse=True)
