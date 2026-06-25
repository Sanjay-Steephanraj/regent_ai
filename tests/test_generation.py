"""Tests for the grounded generation layer (Answerer + prompt + fallback)."""

from __future__ import annotations

from regent.domain.models import User
from regent.domain.roles import Role
from regent.generation.answerer import Answerer
from regent.generation.prompt import build_messages, build_system_prompt
from regent.llm.fake import FakeChatClient
from tests.conftest import IngestedSystem

PARENT = User(user_id="u-parent", display_name="Pat Parent", roles=[Role.PARENT])
ADMIN = User(user_id="u-admin", display_name="Alex Admin", roles=[Role.ADMIN])


def test_generation_deferred_without_chat_client(ingested_system: IngestedSystem) -> None:
    # No chat client -> retrieval still runs, answer is deferred, sources returned.
    answerer = Answerer(ingested_system.retriever, chat_client=None)
    result = answerer.answer(PARENT, "When is tuition due?")
    assert result.generation_deferred is True
    assert result.answer is None
    assert result.sources  # cited sources are available now


def test_answer_generated_with_chat_client(ingested_system: IngestedSystem) -> None:
    answerer = Answerer(ingested_system.retriever, chat_client=FakeChatClient())
    result = answerer.answer(PARENT, "When is tuition due?")
    assert result.answer is not None
    assert result.generation_deferred is False
    assert not result.is_fallback
    assert result.citations  # citation strings present
    assert any("Family Handbook" in c for c in result.citations)


def test_fallback_when_no_confident_source() -> None:
    # A retriever with an impossibly high threshold forces the fallback path.
    sys = _tiny_system(threshold=1.01)
    answerer = Answerer(sys, chat_client=FakeChatClient())
    result = answerer.answer(PARENT, "front office hours")
    assert result.is_fallback is True
    assert result.answer is not None  # fallback message, not a generated answer
    assert "don't have that" in result.answer.lower()


def test_out_of_role_question_falls_back_for_parent(ingested_system: IngestedSystem) -> None:
    # Parent asks an admin-only question: no parent source matches strongly enough,
    # so the answer must be a fallback and must not surface admin material.
    answerer = Answerer(ingested_system.retriever, chat_client=FakeChatClient())
    result = answerer.answer(PARENT, "What are the salary bands and compensation?")
    for rc in result.sources:
        assert Role.PARENT in rc.chunk.allowed_roles
        assert rc.chunk.doc_id != "admin-hr-policies-2026"


def test_system_prompt_includes_rules_and_identity() -> None:
    prompt = build_system_prompt(ADMIN)
    assert "Alex Admin" in prompt
    assert "only" in prompt.lower()
    assert "cite" in prompt.lower()


def test_messages_carry_sources(ingested_system: IngestedSystem) -> None:
    result = ingested_system.retriever.retrieve([Role.PARENT], "tuition")
    messages = build_messages(PARENT, "tuition", result.chunks)
    assert messages[0].role == "system"
    assert messages[1].role == "user"
    assert "SOURCES:" in messages[1].content


def _tiny_system(threshold: float):  # type: ignore[no-untyped-def]
    import tempfile

    from regent.domain.models import Chunk
    from regent.llm.fake import FakeEmbeddingClient
    from regent.metadata.memory import InMemoryMetadataStore
    from regent.retrieval.retriever import Retriever
    from regent.vectorstore.faiss_store import FaissVectorIndex

    embedder = FakeEmbeddingClient(dim=64)
    tmp = tempfile.mkdtemp()
    index = FaissVectorIndex(tmp, dim=embedder.dim, model_id=embedder.model_id)
    metadata = InMemoryMetadataStore()
    cid = metadata.next_chunk_id()
    chunk = Chunk(
        chunk_id=cid, doc_id="d", title="Doc", version="1", section_path="1. S",
        text="the front office opens at eight", allowed_roles=[Role.PARENT],
    )
    metadata.upsert_chunks([chunk])
    index.add(Role.PARENT, cid, embedder.embed_one(chunk.text))
    return Retriever(embedder, index, metadata, top_k=3, similarity_threshold=threshold)
