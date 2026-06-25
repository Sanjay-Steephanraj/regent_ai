"""Azure OpenAI embedding client (plan §13: Azure OpenAI, text-embedding-3-large).

Uses the official OpenAI SDK's AzureOpenAI client. Retries transient failures
(429 rate limits, timeouts, 5xx) with exponential backoff per plan §11.
"""

from __future__ import annotations

from typing import Any, cast

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from regent.llm.base import ChatClient, ChatMessage, EmbeddingClient
from regent.logging import get_logger

log = get_logger(__name__)

# Azure embeddings accept large batches, but keep requests bounded for latency/retry.
_MAX_BATCH = 256


class AzureOpenAIEmbeddingClient(EmbeddingClient):
    """An EmbeddingClient backed by an Azure OpenAI embeddings deployment."""

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        api_version: str,
        deployment: str,
        dim: int,
    ) -> None:
        # Imported lazily so the package imports without the SDK present (e.g. fake-only CI).
        from openai import APIConnectionError, APITimeoutError, AzureOpenAI, RateLimitError

        self._retryable = (RateLimitError, APITimeoutError, APIConnectionError)
        self._client = AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
        )
        self._deployment = deployment
        self._dim = dim

    @property
    def dim(self) -> int:
        return self._dim

    @property
    def model_id(self) -> str:
        return f"azure:{self._deployment}:{self._dim}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), _MAX_BATCH):
            batch = texts[start : start + _MAX_BATCH]
            out.extend(self._embed_batch(batch))
        return out

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        @retry(
            retry=retry_if_exception_type(self._retryable),
            wait=wait_random_exponential(min=1, max=30),
            stop=stop_after_attempt(5),
            reraise=True,
        )
        def _call() -> list[list[float]]:
            # text-embedding-3-* supports the `dimensions` param to shorten output.
            resp = self._client.embeddings.create(
                model=self._deployment,
                input=batch,
                dimensions=self._dim,
            )
            return [d.embedding for d in resp.data]

        return _call()


class AzureOpenAIChatClient(ChatClient):
    """A ChatClient backed by an Azure OpenAI chat deployment (e.g. gpt-4o)."""

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        api_version: str,
        deployment: str,
        temperature: float = 0.2,
        max_tokens: int = 800,
    ) -> None:
        from openai import APIConnectionError, APITimeoutError, AzureOpenAI, RateLimitError

        self._retryable = (RateLimitError, APITimeoutError, APIConnectionError)
        self._client = AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
        )
        self._deployment = deployment
        self._temperature = temperature
        self._max_tokens = max_tokens

    @property
    def model_id(self) -> str:
        return f"azure:{self._deployment}"

    def complete(self, messages: list[ChatMessage]) -> str:
        @retry(
            retry=retry_if_exception_type(self._retryable),
            wait=wait_random_exponential(min=1, max=30),
            stop=stop_after_attempt(5),
            reraise=True,
        )
        def _call() -> str:
            resp = self._client.chat.completions.create(
                model=self._deployment,
                messages=cast(
                    Any, [{"role": m.role, "content": m.content} for m in messages]
                ),
                temperature=self._temperature,
                max_tokens=self._max_tokens,
            )
            return resp.choices[0].message.content or ""

        return _call()
