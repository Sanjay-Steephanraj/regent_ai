"""Regent AI — Streamlit demo UI.

Three pages wrapping the engine: Login (pick a role), Upload (add a document and
assign roles), Ask (role-scoped grounded answer + cited sources).

Run from the repo root:
    streamlit run ui/regent_ui.py

Works fully offline with REGENT_EMBEDDING_PROVIDER=fake: upload -> ingest -> ask
returns real, role-correct cited sources. With Azure configured, the same Ask page
also returns a GPT-4o-written answer — no other change needed.
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# Make `src/` importable when launched via `streamlit run` (no editable install needed).
_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from regent.app import build_components  # noqa: E402
from regent.config import get_settings  # noqa: E402
from regent.domain.roles import Role  # noqa: E402
from regent.identity.base import AuthError  # noqa: E402
from regent.identity.mock import MockIdentityProvider  # noqa: E402
from regent.ingestion.acl import upsert_acl_document  # noqa: E402
from regent.logging import configure_logging  # noqa: E402

DEV_USERS = ["parent", "faculty", "coach", "admin", "parent_faculty"]


@st.cache_resource
def get_components():  # type: ignore[no-untyped-def]
    configure_logging(get_settings().log_level)
    return build_components()


def sidebar(components) -> None:  # type: ignore[no-untyped-def]
    s = components.settings
    with st.sidebar:
        st.header("Regent AI")
        user = st.session_state.get("user")
        if user:
            st.success(f"Signed in: {user.display_name}")
            st.caption("Roles: " + ", ".join(r.value for r in user.roles))
            if st.button("Log out"):
                st.session_state.pop("user", None)
                st.rerun()
        st.divider()
        st.caption("**System status**")
        st.caption(f"Embeddings: `{components.embedder.model_id}`")
        if components.chat is not None:
            st.caption(f"Answer generation: ON (`{components.chat.model_id}`)")
        else:
            st.caption("Answer generation: deferred — Azure chat not connected")
        st.caption(f"Provider: `{s.embedding_provider}`")


def login_view() -> None:
    st.title("Sign in")
    st.caption(
        "Demo login via the mock identity provider — real OIDC SSO plugs in here later. "
        "Your role determines which documents you can retrieve."
    )
    choice = st.selectbox("Sign in as", DEV_USERS, index=0)
    if st.button("Sign in", type="primary"):
        try:
            st.session_state["user"] = MockIdentityProvider().resolve(choice)
            st.rerun()
        except AuthError as exc:
            st.error(str(exc))


def ask_view(components) -> None:  # type: ignore[no-untyped-def]
    user = st.session_state["user"]
    st.title("Ask Regent")
    st.caption(
        "Answers come only from documents your role can access, and every answer cites "
        "its source. If nothing relevant is found, Regent declines rather than guessing."
    )

    query = st.text_input("Your question", placeholder="e.g. When is tuition due?")
    if not st.button("Ask", type="primary") or not query.strip():
        return

    index = components.load_index()
    if index.total() == 0:
        st.warning("No documents indexed yet. Use the Upload page to add one.")
        return

    with st.spinner("Searching your resources…"):
        result = components.answerer(index).answer(user, query)

    if result.generation_deferred:
        st.info(
            "Azure answer generation isn't connected yet, so here are the exact sources "
            "retrieved for your role. The written answer will appear here once Azure is on."
        )
    elif result.is_fallback:
        st.warning(result.answer)
    elif result.answer:
        st.markdown(result.answer)

    if result.sources:
        st.subheader("Sources")
        for i, rc in enumerate(result.sources, start=1):
            with st.expander(f"[{i}] {rc.chunk.citation()}  ·  similarity {rc.score:.3f}"):
                st.write(rc.chunk.text)
    elif result.is_fallback:
        st.caption("No sufficiently relevant source was found in your resources.")


def upload_view(components) -> None:  # type: ignore[no-untyped-def]
    s = components.settings
    st.title("Upload a document")

    # Knowledge-base management is admin-only (plan §4.2). Defense-in-depth: even if
    # the nav is bypassed, a non-admin cannot reach the upload action.
    user = st.session_state["user"]
    if Role.ADMIN not in user.roles:
        st.error("Uploading documents is restricted to administrators.")
        return

    st.caption("Add a document and choose which roles may retrieve it.")

    uploaded = st.file_uploader("Document", type=["md", "txt", "pdf", "docx"])
    col1, col2 = st.columns(2)
    with col1:
        title = st.text_input("Title", placeholder="e.g. Family Handbook")
        version = st.text_input("Version", value="2026")
    with col2:
        default_id = Path(uploaded.name).stem if uploaded else ""
        doc_id = st.text_input("Document ID", value=default_id)
    allowed = st.multiselect(
        "Allowed roles", [r.value for r in Role], help="Only these roles can retrieve it."
    )

    if not st.button("Add & ingest", type="primary"):
        return
    if not (uploaded and title and doc_id and allowed):
        st.error("Please provide a file, title, document ID, and at least one role.")
        return

    docs_dir = Path(s.documents_dir)
    docs_dir.mkdir(parents=True, exist_ok=True)
    dest = docs_dir / uploaded.name
    dest.write_bytes(uploaded.getbuffer())

    upsert_acl_document(
        s.acl_matrix_path,
        doc_id=doc_id,
        title=title,
        version=version,
        file=uploaded.name,
        allowed_roles=[Role.from_str(r) for r in allowed],
    )

    try:
        with st.spinner("Embedding and indexing all documents…"):
            report = components.run_full_ingest()
    except Exception as exc:  # most likely Azure embeddings not configured
        st.error(
            f"Saved the document and updated access rules, but indexing failed: "
            f"{type(exc).__name__}: {exc}"
        )
        st.caption(
            "If you're offline, set REGENT_EMBEDDING_PROVIDER=fake to index without Azure."
        )
        return

    st.success(
        f"Ingested {report.documents} documents → {report.chunks} passages "
        f"({report.vectors_added} role-vectors). '{title}' is now retrievable by: "
        + ", ".join(allowed)
    )


def main() -> None:
    st.set_page_config(page_title="Regent AI", page_icon="🎓", layout="centered")
    components = get_components()
    sidebar(components)

    if "user" not in st.session_state:
        login_view()
        return

    # Only admins see the Upload page; everyone else gets Ask only.
    user = st.session_state["user"]
    pages = ["Ask"] + (["Upload"] if Role.ADMIN in user.roles else [])
    page = st.sidebar.radio("Page", pages)
    if page == "Upload":
        upload_view(components)
    else:
        ask_view(components)


if __name__ == "__main__":
    main()
