"""Deterministic fake embedder for offline dev / CI.

Produces stable pseudo-random vectors seeded by the text, with a light bag-of-words
signal so semantically similar strings land somewhat closer. It is NOT a real
embedding model — it exists so tests (especially the ACL red-team regression) run
hermetically without network or keys. Real retrieval quality uses Azure OpenAI.
"""

from __future__ import annotations

import hashlib
import math
import re

from regent.llm.base import ChatClient, ChatMessage, EmbeddingClient

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _seed_for(token: str) -> int:
    return int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "big")


class FakeEmbeddingClient(EmbeddingClient):
    """A small, deterministic embedding client."""

    def __init__(self, dim: int = 256) -> None:
        if dim <= 0:
            raise ValueError("dim must be positive")
        self._dim = dim

    @property
    def dim(self) -> int:
        return self._dim

    @property
    def model_id(self) -> str:
        return f"fake-embed-{self._dim}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_one(self, text: str) -> list[float]:
        return self._embed_one(text)

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        tokens = _TOKEN_RE.findall(text.lower()) or ["<empty>"]
        for tok in tokens:
            seed = _seed_for(tok)
            # Spread each token's energy across a few deterministic dimensions.
            for k in range(8):
                idx = (seed >> (k * 5)) % self._dim
                sign = 1.0 if ((seed >> (k * 5 + 3)) & 1) else -1.0
                vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[0] = 1.0
            norm = 1.0
        return [v / norm for v in vec]


class FakeChatClient(ChatClient):
    """Deterministic stand-in ChatClient for tests only.

    Does NOT write real prose — it returns a canned reply derived from the input so
    the generation layer (prompt building, citation assembly, fallback) can be tested
    without Azure. The real demo never uses this; it shows sources until Azure is on.
    """

    @property
    def model_id(self) -> str:
        return "fake-chat"

    def complete(self, messages: list[ChatMessage]) -> str:
        user = next((m.content for m in reversed(messages) if m.role == "user"), "")
        first_line = user.strip().splitlines()[0] if user.strip() else ""
        return f"[fake grounded answer] Based on the provided sources regarding: {first_line[:120]}"

