"""Regent AI — Streamlit demo UI (HTTP client of the FastAPI service).

This screen holds NO engine logic. It is a thin client: every action is an HTTP
call to the Regent FastAPI service (/ask, /admin/documents, /me, /status). The
service is the single backend; this UI just renders what it returns.

Run the backend first:   regent serve
Then run this UI:         streamlit run ui/regent_ui.py
Point at a different API: set REGENT_API_URL (default http://127.0.0.1:8000).
"""

from __future__ import annotations

import os

import httpx
import streamlit as st

API_URL = os.environ.get("REGENT_API_URL", "http://127.0.0.1:8000").rstrip("/")
DEV_USERS = ["parent", "faculty", "coach", "admin", "parent_faculty"]
TIMEOUT = 60.0


def _headers() -> dict[str, str]:
    # The signed-in dev user is sent as the auth header; the service resolves the role.
    return {"X-Regent-User": st.session_state.get("user_key", "")}


def api_get(path: str) -> httpx.Response:
    return httpx.get(f"{API_URL}{path}", headers=_headers(), timeout=TIMEOUT)


def service_online() -> bool:
    try:
        return httpx.get(f"{API_URL}/health", timeout=5).status_code == 200
    except httpx.HTTPError:
        return False


def sidebar() -> None:
    with st.sidebar:
        st.header("Regent AI")
        st.caption(f"Service: `{API_URL}`")

        if not service_online():
            st.error("Backend not reachable. Start it with `regent serve`.")
            return
        st.caption("Backend: online")

        me = st.session_state.get("me")
        if me:
            st.success(f"Signed in: {me['display_name']}")
            st.caption("Roles: " + ", ".join(me["roles"]))
            if st.button("Log out"):
                for k in ("user_key", "me"):
                    st.session_state.pop(k, None)
                st.rerun()

        try:
            status = api_get("/status").json()
            st.divider()
            st.caption("**System status**")
            st.caption(f"Embeddings: `{status['embedding_model']}`")
            st.caption(
                "Answer generation: ON"
                if status["chat_enabled"]
                else "Answer generation: deferred (chat not configured)"
            )
        except httpx.HTTPError:
            pass


def login_view() -> None:
    st.title("Sign in")
    st.caption(
        "Demo login — the selected role is sent to the service, which enforces access. "
        "Real OIDC SSO plugs in at the service later."
    )
    choice = st.selectbox("Sign in as", DEV_USERS, index=0)
    if st.button("Sign in", type="primary"):
        resp = httpx.get(f"{API_URL}/me", headers={"X-Regent-User": choice}, timeout=TIMEOUT)
        if resp.status_code == 200:
            st.session_state["user_key"] = choice
            st.session_state["me"] = resp.json()
            st.rerun()
        else:
            st.error(f"Sign-in failed ({resp.status_code}): {resp.text}")


def ask_view() -> None:
    st.title("Role Based RAG")
    query = st.text_input("Your question", placeholder="e.g. When is tuition due?")
    if not st.button("Ask", type="primary") or not query.strip():
        return

    with st.spinner("Asking the service…"):
        resp = httpx.post(
            f"{API_URL}/ask", json={"question": query}, headers=_headers(), timeout=TIMEOUT
        )
    if resp.status_code != 200:
        st.error(f"Request failed ({resp.status_code}): {resp.text}")
        return

    body = resp.json()
    if body["generation_deferred"]:
        st.info(
            "Answer generation isn't connected on the service yet — showing the sources "
            "retrieved for your role."
        )
    elif body["is_fallback"]:
        st.warning(body["answer"])
    elif body["answer"]:
        st.markdown(body["answer"])

    sources = body.get("sources", [])
    if sources:
        st.subheader("Sources")
        for i, s in enumerate(sources, start=1):
            with st.expander(f"[{i}] {s['citation']}  ·  similarity {s['score']:.3f}"):
                st.write(f"Document: `{s['doc_id']}`  |  Section: {s['section_path']}")
    elif body["is_fallback"]:
        st.caption("No sufficiently relevant source was found in your resources.")


def upload_view() -> None:
    st.title("Upload a document")
    st.caption("Add a document and choose which roles may retrieve it (admin only).")

    uploaded = st.file_uploader("Document", type=["md", "txt", "pdf", "docx"])
    col1, col2 = st.columns(2)
    with col1:
        title = st.text_input("Title", placeholder="e.g. Family Handbook")
        version = st.text_input("Version", value="2026")
    with col2:
        default_id = os.path.splitext(uploaded.name)[0] if uploaded else ""
        doc_id = st.text_input("Document ID", value=default_id)
    allowed = st.multiselect("Allowed roles", ["parent", "faculty", "coach", "admin"])

    if not st.button("Add & ingest", type="primary"):
        return
    if not (uploaded and title and doc_id and allowed):
        st.error("Please provide a file, title, document ID, and at least one role.")
        return

    with st.spinner("Uploading to the service and indexing…"):
        resp = httpx.post(
            f"{API_URL}/admin/documents",
            headers=_headers(),
            data={"title": title, "doc_id": doc_id, "version": version, "allowed_roles": allowed},
            files={"file": (uploaded.name, uploaded.getvalue())},
            timeout=300.0,
        )

    if resp.status_code == 403:
        st.error("Uploading is restricted to administrators.")
    elif resp.status_code != 200:
        st.error(f"Upload failed ({resp.status_code}): {resp.text}")
    else:
        body = resp.json()
        st.success(
            f"Ingested {body['documents']} documents → {body['chunks']} passages "
            f"({body['vectors_added']} role-vectors). '{title}' is now retrievable by: "
            + ", ".join(allowed)
        )


def main() -> None:
    st.set_page_config(page_title="Regent AI", page_icon="🎓", layout="centered")
    sidebar()

    if not service_online():
        st.title("Regent AI")
        st.error(
            f"Can't reach the Regent service at {API_URL}. "
            "Start the backend first with `regent serve`, then reload."
        )
        return

    if "me" not in st.session_state:
        login_view()
        return

    is_admin = "admin" in st.session_state["me"]["roles"]
    pages = ["Ask"] + (["Upload"] if is_admin else [])
    page = st.sidebar.radio("Page", pages)
    if page == "Upload":
        upload_view()
    else:
        ask_view()


if __name__ == "__main__":
    main()
