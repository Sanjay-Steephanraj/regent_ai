"""Embedding client interface.

The plan mandates the *same* embedding model at ingest and query time (§4.2). Both
paths therefore go through one interface; swapping Azure OpenAI for another provider
(or the fake, for tests) is a single construction-site change.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ChatMessage:
    """One message in a chat exchange. role is 'system' | 'user' | 'assistant'."""

    role: str
    content: str


class ChatClient(ABC):
    """Generates a grounded answer from a list of chat messages (Phase 2)."""

    @property
    @abstractmethod
    def model_id(self) -> str:
        """Stable identifier of the underlying model/deployment, for audit logs."""

    @abstractmethod
    def complete(self, messages: list[ChatMessage]) -> str:
        """Return the assistant's reply for the given messages."""


class EmbeddingClient(ABC):
    """Produces unit-comparable embedding vectors for text.

    Implementations must return vectors of dimension :pyattr:`dim`. Callers (the
    FAISS store) normalize to unit length so inner product == cosine similarity.
    """

    @property
    @abstractmethod
    def dim(self) -> int:
        """Dimensionality of the returned vectors."""

    @property
    @abstractmethod
    def model_id(self) -> str:
        """Stable identifier of the underlying model/deployment, for audit logs."""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts. Returns one vector per input, in order."""

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]
