"""Hermetic tests for the FastAPI layer.

We don't run the app's real startup (no Postgres/Azure). Instead we override the
dependencies with the in-memory ingested system from conftest, so these tests are
self-contained and exercise the HTTP boundary: auth, role gating, and the ask path.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from regent.api.main import app, get_answerer, get_components_dep
from regent.generation.answerer import Answerer
from regent.llm.fake import FakeChatClient
from tests.conftest import IngestedSystem


@pytest.fixture
def client(ingested_system: IngestedSystem) -> TestClient:
    # Route /ask through the in-memory engine; provide a stub for the components dep
    # so endpoints that declare it resolve without touching app.state.
    app.dependency_overrides[get_answerer] = lambda: Answerer(
        ingested_system.retriever, FakeChatClient()
    )
    app.dependency_overrides[get_components_dep] = lambda: object()
    test_client = TestClient(app)  # no context manager -> lifespan/startup not run
    yield test_client
    app.dependency_overrides.clear()


def test_health_needs_no_auth(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_ask_requires_auth(client: TestClient) -> None:
    resp = client.post("/ask", json={"question": "When is tuition due?"})
    assert resp.status_code == 401


def test_ask_rejects_unknown_user(client: TestClient) -> None:
    resp = client.post(
        "/ask", json={"question": "x"}, headers={"X-Regent-User": "nobody"}
    )
    assert resp.status_code == 401


def test_parent_gets_cited_answer(client: TestClient) -> None:
    resp = client.post(
        "/ask",
        json={"question": "When is tuition due?"},
        headers={"X-Regent-User": "parent"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer"]  # FakeChatClient returns a non-empty grounded stub
    assert any("Family Handbook" in c for c in body["citations"])


def test_parent_cannot_reach_admin_content_via_api(client: TestClient) -> None:
    resp = client.post(
        "/ask",
        json={"question": "What are the staff salary bands and compensation?"},
        headers={"X-Regent-User": "parent"},
    )
    assert resp.status_code == 200
    body = resp.json()
    # No admin/HR document may appear in a parent's sources, ever.
    assert all(s["doc_id"] != "admin-hr-policies-2026" for s in body["sources"])


def test_upload_is_admin_only(client: TestClient) -> None:
    # A non-admin is rejected before any ingestion happens (403).
    resp = client.post(
        "/admin/documents",
        headers={"X-Regent-User": "parent"},
        data={"title": "X", "doc_id": "x", "allowed_roles": ["parent"]},
        files={"file": ("x.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 403
