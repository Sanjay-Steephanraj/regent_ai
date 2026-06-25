"""Composition root.

Builds the configured components and wires them together. Keeping construction in
one place means the CLI (and a future FastAPI app) share identical wiring, and the
provider/store swaps from plan §13 happen here, not scattered through the code.
"""

from __future__ import annotations

from dataclasses import dataclass

from regent.config import Settings, get_settings
from regent.generation.answerer import Answerer
from regent.ingestion.acl import DocumentSource, load_acl_matrix
from regent.ingestion.pipeline import IngestionPipeline, IngestReport
from regent.llm.base import ChatClient, EmbeddingClient
from regent.llm.factory import build_chat_client, build_embedding_client
from regent.metadata.base import MetadataStore
from regent.metadata.factory import build_metadata_store
from regent.retrieval.retriever import Retriever
from regent.vectorstore.faiss_store import FaissVectorIndex


@dataclass
class Components:
    settings: Settings
    embedder: EmbeddingClient
    metadata: MetadataStore
    chat: ChatClient | None

    def load_index(self) -> FaissVectorIndex:
        return FaissVectorIndex.load(
            self.settings.index_dir, dim=self.embedder.dim, model_id=self.embedder.model_id
        )

    def fresh_index(self) -> FaissVectorIndex:
        return FaissVectorIndex(
            self.settings.index_dir, dim=self.embedder.dim, model_id=self.embedder.model_id
        )

    def acl_sources(self) -> list[DocumentSource]:
        return load_acl_matrix(self.settings.acl_matrix_path, self.settings.documents_dir)

    def ingestion_pipeline(self, index: FaissVectorIndex) -> IngestionPipeline:
        return IngestionPipeline(
            self.embedder,
            index,
            self.metadata,
            chunk_tokens=self.settings.chunk_tokens,
            chunk_overlap=self.settings.chunk_overlap,
        )

    def retriever(self, index: FaissVectorIndex) -> Retriever:
        return Retriever(
            self.embedder,
            index,
            self.metadata,
            top_k=self.settings.top_k,
            similarity_threshold=self.settings.similarity_threshold,
        )

    def answerer(self, index: FaissVectorIndex) -> Answerer:
        return Answerer(self.retriever(index), self.chat)

    def run_full_ingest(self) -> IngestReport:
        """Rebuild all per-role indexes from the current ACL matrix.

        Shared by the CLI `ingest` command and the upload page so both behave identically.
        """
        index = self.fresh_index()
        pipeline = self.ingestion_pipeline(index)
        return pipeline.run(self.acl_sources())


def build_components(settings: Settings | None = None) -> Components:
    settings = settings or get_settings()
    embedder = build_embedding_client(settings)
    metadata = build_metadata_store(settings)
    chat = build_chat_client(settings)
    return Components(settings=settings, embedder=embedder, metadata=metadata, chat=chat)
