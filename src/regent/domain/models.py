"""Core domain models.

These are the typed records that flow through ingestion and retrieval. They are
deliberately storage-agnostic: the FAISS store deals in vectors + int64 ids, the
metadata store deals in these rows, and the two are joined on `chunk_id`.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, field_validator

from regent.domain.roles import Role


class DocumentMeta(BaseModel):
    """Document-level metadata that drives retrieval-time ACL filtering (§4.1)."""

    doc_id: str
    title: str
    version: str
    allowed_roles: list[Role]
    effective_date: date | None = None
    source_uri: str | None = None

    @field_validator("allowed_roles")
    @classmethod
    def _non_empty(cls, v: list[Role]) -> list[Role]:
        if not v:
            raise ValueError("allowed_roles must list at least one role")
        return v


class Chunk(BaseModel):
    """A single embeddable unit of a document, carrying enough to cite it."""

    chunk_id: int  # global, stable; used as the FAISS vector id
    doc_id: str
    title: str
    version: str
    section_path: str  # e.g. "4.2 Attendance Policy" — makes citations precise
    text: str
    allowed_roles: list[Role]
    token_count: int = 0
    source_uri: str | None = None

    def citation(self) -> str:
        """Human-facing citation string, e.g. 'Family Handbook 2026, Section 4.2'."""
        section = f", Section {self.section_path}" if self.section_path else ""
        return f"{self.title} {self.version}{section}".strip()


class RetrievedChunk(BaseModel):
    """A chunk returned by retrieval, with its similarity score."""

    chunk: Chunk
    score: float = Field(description="Cosine similarity in [-1, 1]; higher is closer.")


class User(BaseModel):
    """Resolved identity used to scope retrieval. Produced by an IdentityProvider."""

    user_id: str
    display_name: str
    roles: list[Role]

    @field_validator("roles")
    @classmethod
    def _has_role(cls, v: list[Role]) -> list[Role]:
        if not v:
            raise ValueError("a user must have at least one role")
        # De-duplicate while preserving order.
        seen: set[Role] = set()
        out: list[Role] = []
        for r in v:
            if r not in seen:
                seen.add(r)
                out.append(r)
        return out
