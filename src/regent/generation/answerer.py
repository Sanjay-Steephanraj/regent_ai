"""The answerer — orchestrates the §5 chat-request lifecycle (retrieval onward).

For a given user + question:
  retrieve (role-scoped)  ->  confidence gate  ->  ground + generate (or fallback)

Access control is already enforced inside the retriever; the answerer only ever sees
chunks the user is allowed to see. If no chat client is configured (Azure not yet
connected), it returns the cited sources with no written answer, so the demo still
works end-to-end and the answer turns on later with no other change.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from regent.domain.models import RetrievedChunk, User
from regent.generation.prompt import build_messages, fallback_message
from regent.llm.base import ChatClient
from regent.logging import get_logger
from regent.retrieval.retriever import Retriever

log = get_logger(__name__)


@dataclass
class AnswerResult:
    answer: str | None  # None when generation is deferred (no chat client yet)
    sources: list[RetrievedChunk] = field(default_factory=list)
    is_fallback: bool = False  # True when we declined (no confident source)
    generation_deferred: bool = False  # True when retrieval ran but Azure isn't on

    @property
    def citations(self) -> list[str]:
        return [rc.chunk.citation() for rc in self.sources]


class Answerer:
    def __init__(self, retriever: Retriever, chat_client: ChatClient | None) -> None:
        self._retriever = retriever
        self._chat = chat_client

    def answer(self, user: User, query: str) -> AnswerResult:
        result = self._retriever.retrieve(user.roles, query)

        # No source, or nothing above the confidence floor -> fallback, never guess.
        if result.is_empty or not result.confident:
            log.info(
                "answer.fallback",
                user=user.user_id,
                reason="empty" if result.is_empty else "below_threshold",
            )
            return AnswerResult(
                answer=fallback_message(user),
                sources=result.chunks,  # may be empty; UI can still show weak matches
                is_fallback=True,
            )

        # We have confident sources. If generation isn't wired yet, return them.
        if self._chat is None:
            log.info("answer.deferred_generation", user=user.user_id, sources=len(result.chunks))
            return AnswerResult(
                answer=None, sources=result.chunks, generation_deferred=True
            )

        messages = build_messages(user, query, result.chunks)
        text = self._chat.complete(messages)
        log.info(
            "answer.generated",
            user=user.user_id,
            model=self._chat.model_id,
            sources=len(result.chunks),
        )
        return AnswerResult(answer=text, sources=result.chunks)
