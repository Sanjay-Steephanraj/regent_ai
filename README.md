# Regent AI

Role-aware **RAG** knowledge assistant for a school. The AI answers **only** from
approved documents relevant to the user's role, and **cites its source every time**.

This repository currently implements **Milestone 1 — Ingestion + role-filtered
retrieval** (Phase 1 of the [implementation plan](#implementation-plan)). Chat
generation, auth integration, analytics, and the web UI come in later milestones.

## The one non-negotiable: access control at retrieval time

A user must be *physically incapable* of retrieving a document chunk outside their
role — we never rely on the model "choosing" not to answer. We enforce this
**structurally** with **per-role FAISS indexes**: a query only ever touches the
index(es) for the caller's role(s). Shared documents (e.g. the School Directory) are
written into each permitted role's index at ingest time. A defense-in-depth re-check
in the retriever fails *safe* if a vector were ever mis-filed.

The access-control property is covered by an automated red-team regression:
[`tests/test_acl_isolation.py`](tests/test_acl_isolation.py).

## Architecture (Milestone 1)

```
ACL matrix (config/acl_matrix.yaml)
        │
        ▼
  Ingestion pipeline ── parse ─→ chunk ─→ embed ──┐
        │                                          │
        ▼                                          ▼
  Metadata store (Postgres)            Per-role FAISS indexes (data/indexes/)
   chunk → doc/section/roles            parent.faiss, faculty.faiss, …
        ▲                                          │
        └──────────────  join on chunk_id  ────────┘
                          ▲
                   Retriever (role-scoped)  ←—  roles from IdentityProvider
```

Everything that the plan (§13) marks as a provisional decision sits behind an
interface so it is cheap to swap:

| Concern        | Interface (`src/regent/...`)        | Milestone-1 implementation         |
|----------------|-------------------------------------|------------------------------------|
| Embeddings     | `llm/base.py:EmbeddingClient`       | Azure OpenAI `text-embedding-3-large`; deterministic fake for tests |
| Vector index   | `vectorstore/base.py:VectorIndex`   | Per-role FAISS (`faiss_store.py`)  |
| Metadata       | `metadata/base.py:MetadataStore`    | Postgres (SQLAlchemy); in-memory for tests |
| Identity/roles | `identity/base.py:IdentityProvider` | Mock dev users (OIDC later)        |

## Prerequisites

- Python 3.11+
- Docker (for local Postgres)
- An Azure OpenAI resource with a `text-embedding-3-large` deployment
  *(optional for dev — set `REGENT_EMBEDDING_PROVIDER=fake` to run fully offline)*

## Quick start

```powershell
# 1. Configure
copy .env.example .env        # then fill in AZURE_OPENAI_* (or set REGENT_EMBEDDING_PROVIDER=fake)

# 2. Install
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 3. Start Postgres (metadata store)
docker compose up -d

# 4. Ingest the sample documents into per-role indexes
regent ingest

# 5. Ask a question as a given role
regent query --as parent  "When is tuition due and what is the late fee?"
regent query --as admin   "What are the salary bands?"
regent query --as parent  "What are the salary bands?"   # → nothing in your resources
```

`regent roles` lists the available dev users. `regent ask --as parent "..."` returns a
full grounded answer (with Azure configured) or the cited sources (offline).

`regent doctor` checks Azure connectivity without printing your endpoint or key.

## Demo UI (Streamlit)

A simple three-page demo — **Login** (pick a role), **Upload** (add a document and
assign roles), **Ask** (role-scoped answer + cited sources):

```powershell
pip install -e ".[ui]"
streamlit run ui/regent_ui.py
```

It runs fully offline with `REGENT_EMBEDDING_PROVIDER=fake`: upload → ingest → ask
returns real, role-correct cited sources. With Azure configured, the Ask page also
returns a GPT-4o-written answer — no other change. The sidebar shows live system
status (which embedding/chat model is active, or whether generation is deferred).

## Tests

The suite is hermetic (fake embedder + in-memory metadata + FAISS in a temp dir), so
it needs no Postgres and no API keys:

```powershell
pytest
```

The headline test is the **access-control red-team**: it probes each role with
queries lifted from *other* roles' restricted documents and asserts nothing leaks.

## Project layout

```
config/acl_matrix.yaml      Role → document ACL (source of truth, not code)
data/documents/             Sample handbooks (per role)
data/indexes/               Persisted FAISS indexes (generated; git-ignored)
src/regent/
  config.py                 Settings (env-driven)
  domain/                   Roles + typed models
  llm/                      EmbeddingClient: Azure OpenAI + fake
  vectorstore/              VectorIndex: per-role FAISS
  metadata/                 MetadataStore: Postgres + in-memory
  identity/                 IdentityProvider: mock
  ingestion/                ACL load → parse → chunk → pipeline
  retrieval/                Role-scoped retriever (enforcement point)
  cli.py                    `regent ingest|query|roles`
tests/                      ACL red-team, chunker, retrieval
```

## Implementation plan

This build follows `Regent_AI_Technical_Implementation_Plan.docx` (v0.1). Key
sections: §4 ingestion, §5/§5.1 RAG orchestration + role-ACL enforcement, §10
evaluation, §13 assumptions register.

### Roadmap (next milestones)

- **M2 — RAG MVP:** streaming chat API (FastAPI), GPT-4o grounded generation,
  citations, fallback behavior, confidence routing.
- **M3 — Behavior & personalization:** clarifying questions, per-user memory,
  tonality, role greetings.
- **M4 — Auth:** live OIDC SSO behind the existing `IdentityProvider`.
- **M5 — Logging & analytics:** structured per-turn events, feedback, dashboard.
- **M6 — Hardening & launch:** eval harness in CI, security review, load test,
  admin doc-management console.
