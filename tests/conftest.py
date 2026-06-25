"""Shared test fixtures.

Builds a fully ingested system that is hermetic: deterministic FakeEmbeddingClient,
real FAISS (in a temp dir), and the in-memory metadata store. No network, no Postgres,
no API keys — so the ACL red-team test can run anywhere, including CI.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from regent.ingestion.acl import load_acl_matrix
from regent.ingestion.pipeline import IngestionPipeline
from regent.llm.fake import FakeEmbeddingClient
from regent.metadata.memory import InMemoryMetadataStore
from regent.retrieval.retriever import Retriever
from regent.vectorstore.faiss_store import FaissVectorIndex

REPO_ROOT = Path(__file__).resolve().parents[1]
ACL_PATH = REPO_ROOT / "config" / "acl_matrix.yaml"
DOCS_DIR = REPO_ROOT / "data" / "documents"


@dataclass
class IngestedSystem:
    embedder: FakeEmbeddingClient
    index: FaissVectorIndex
    metadata: InMemoryMetadataStore
    retriever: Retriever


@pytest.fixture(scope="session")
def ingested_system(tmp_path_factory: pytest.TempPathFactory) -> IngestedSystem:
    index_dir = tmp_path_factory.mktemp("indexes")
    embedder = FakeEmbeddingClient(dim=256)
    index = FaissVectorIndex(index_dir, dim=embedder.dim, model_id=embedder.model_id)
    metadata = InMemoryMetadataStore()

    sources = load_acl_matrix(ACL_PATH, DOCS_DIR)
    pipeline = IngestionPipeline(embedder, index, metadata, chunk_tokens=300, chunk_overlap=60)
    pipeline.run(sources)

    retriever = Retriever(embedder, index, metadata, top_k=8, similarity_threshold=0.0)
    return IngestedSystem(embedder=embedder, index=index, metadata=metadata, retriever=retriever)
