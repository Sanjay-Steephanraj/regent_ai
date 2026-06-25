"""Construct the configured EmbeddingClient.

Centralizes the provider switch so the rest of the code never branches on it.
"""

from __future__ import annotations

from regent.config import EmbeddingProvider, Settings
from regent.llm.base import ChatClient, EmbeddingClient
from regent.llm.fake import FakeEmbeddingClient


def build_chat_client(settings: Settings) -> ChatClient | None:
    """Build the answer-generation client, or None if Azure isn't configured yet.

    Returning None lets the app run retrieval-only (showing cited sources) until
    real Azure credentials are in place — then the written answer turns on with no
    other code change.
    """
    if not settings.chat_available():
        return None

    from regent.llm.azure_openai import AzureOpenAIChatClient

    assert settings.azure_openai_endpoint and settings.azure_openai_api_key
    return AzureOpenAIChatClient(
        endpoint=settings.azure_openai_endpoint,
        api_key=settings.azure_openai_api_key,
        api_version=settings.azure_openai_api_version,
        deployment=settings.azure_openai_chat_deployment,
        temperature=settings.gen_temperature,
        max_tokens=settings.gen_max_tokens,
    )


def build_embedding_client(settings: Settings) -> EmbeddingClient:
    if settings.embedding_provider is EmbeddingProvider.FAKE:
        # Keep the fake dim modest; it has no bearing on production vectors.
        return FakeEmbeddingClient(dim=min(settings.embedding_dim, 256))

    settings.require_azure()
    from regent.llm.azure_openai import AzureOpenAIEmbeddingClient

    assert settings.azure_openai_endpoint and settings.azure_openai_api_key  # require_azure
    return AzureOpenAIEmbeddingClient(
        endpoint=settings.azure_openai_endpoint,
        api_key=settings.azure_openai_api_key,
        api_version=settings.azure_openai_api_version,
        deployment=settings.azure_openai_embedding_deployment,
        dim=settings.embedding_dim,
    )
