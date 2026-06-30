"""Regent AI HTTP API (FastAPI).

A thin web layer over the same engine the CLI and Streamlit UI use: every endpoint
resolves the caller to a role, then calls `build_components()` / `Answerer` — no
retrieval or generation logic lives here. Access control is unchanged (role-scoped
retrieval underneath); this layer adds an HTTP boundary check on top.

Auth note: for now the caller's role is taken from an `X-Regent-User` header resolved
via the mock IdentityProvider. This is the seam where real OIDC SSO plugs in later —
only `get_current_user` changes.

Run:  regent serve   (or)   uvicorn regent.api.main:app --reload
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile, status
from pydantic import BaseModel

from regent.app import Components, build_components
from regent.config import get_settings
from regent.domain.models import User
from regent.domain.roles import Role
from regent.generation.answerer import Answerer
from regent.identity.base import AuthError
from regent.identity.mock import MockIdentityProvider
from regent.ingestion.acl import upsert_acl_document
from regent.logging import configure_logging, get_logger

log = get_logger(__name__)
_identity = MockIdentityProvider()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging(get_settings().log_level)
    # Build the engine once at startup; reused across requests.
    app.state.components = build_components()
    log.info("api.startup")
    yield


app = FastAPI(title="Regent AI API", version="0.1.0", lifespan=lifespan)


# ── dependencies ─────────────────────────────────────────────────────────────
def get_components_dep() -> Components:
    comp: Components | None = getattr(app.state, "components", None)
    if comp is None:
        raise HTTPException(status_code=503, detail="Service not ready")
    return comp


def get_current_user(x_regent_user: Annotated[str | None, Header()] = None) -> User:
    """Resolve the caller to a User. Stand-in for OIDC; swap this for real SSO later."""
    if not x_regent_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Regent-User header",
        )
    try:
        return _identity.resolve(x_regent_user)
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc


def get_answerer(components: Annotated[Components, Depends(get_components_dep)]) -> Answerer:
    # Load the (possibly just-updated) index per request; cheap at this scale.
    index = components.load_index()
    return components.answerer(index)


CurrentUser = Annotated[User, Depends(get_current_user)]


# ── schemas ──────────────────────────────────────────────────────────────────
class AskRequest(BaseModel):
    question: str


class SourceOut(BaseModel):
    citation: str
    doc_id: str
    section_path: str
    score: float


class AskResponse(BaseModel):
    answer: str | None
    is_fallback: bool
    generation_deferred: bool
    citations: list[str]
    sources: list[SourceOut]


class UploadResponse(BaseModel):
    doc_id: str
    documents: int
    chunks: int
    vectors_added: int


class MeResponse(BaseModel):
    user_id: str
    display_name: str
    roles: list[str]


class StatusResponse(BaseModel):
    embedding_model: str
    chat_enabled: bool


# ── endpoints ────────────────────────────────────────────────────────────────
@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/roles")
def roles() -> dict[str, list[str]]:
    keys = ["parent", "faculty", "coach", "admin", "parent_faculty"]
    return {"users": keys}


@app.get("/me", response_model=MeResponse)
def me(user: CurrentUser) -> MeResponse:
    return MeResponse(
        user_id=user.user_id,
        display_name=user.display_name,
        roles=[r.value for r in user.roles],
    )


@app.get("/status", response_model=StatusResponse)
def status_endpoint(
    components: Annotated[Components, Depends(get_components_dep)],
) -> StatusResponse:
    return StatusResponse(
        embedding_model=components.embedder.model_id,
        chat_enabled=components.chat is not None,
    )


@app.post("/ask", response_model=AskResponse)
def ask(
    req: AskRequest,
    user: CurrentUser,
    answerer: Annotated[Answerer, Depends(get_answerer)],
) -> AskResponse:
    result = answerer.answer(user, req.question)
    return AskResponse(
        answer=result.answer,
        is_fallback=result.is_fallback,
        generation_deferred=result.generation_deferred,
        citations=result.citations,
        sources=[
            SourceOut(
                citation=rc.chunk.citation(),
                doc_id=rc.chunk.doc_id,
                section_path=rc.chunk.section_path,
                score=rc.score,
            )
            for rc in result.sources
        ],
    )


@app.post("/admin/documents", response_model=UploadResponse)
def upload_document(
    user: CurrentUser,
    components: Annotated[Components, Depends(get_components_dep)],
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form()],
    doc_id: Annotated[str, Form()],
    allowed_roles: Annotated[list[str], Form()],
    version: Annotated[str, Form()] = "2026",
) -> UploadResponse:
    # Knowledge-base management is admin-only (plan §4.2).
    if Role.ADMIN not in user.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Uploading documents is restricted to administrators.",
        )
    if not file.filename:
        raise HTTPException(status_code=400, detail="A file is required")

    settings = components.settings
    docs_dir = Path(settings.documents_dir)
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / file.filename).write_bytes(file.file.read())

    upsert_acl_document(
        settings.acl_matrix_path,
        doc_id=doc_id,
        title=title,
        version=version,
        file=file.filename,
        allowed_roles=[Role.from_str(r) for r in allowed_roles],
    )
    report = components.run_full_ingest()
    return UploadResponse(
        doc_id=doc_id,
        documents=report.documents,
        chunks=report.chunks,
        vectors_added=report.vectors_added,
    )
