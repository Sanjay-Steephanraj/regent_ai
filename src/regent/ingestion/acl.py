"""Load the ACL matrix (config/acl_matrix.yaml) into typed document sources.

The ACL is config, not code (plan §4.1). This loader is the only place that reads
it, so its shape is validated once and the rest of ingestion works with typed data.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel

from regent.domain.models import DocumentMeta
from regent.domain.roles import Role


class DocumentSource(BaseModel):
    """A document to ingest: its metadata plus the path to its content file."""

    meta: DocumentMeta
    path: Path


def upsert_acl_document(
    acl_path: Path,
    *,
    doc_id: str,
    title: str,
    version: str,
    file: str,
    allowed_roles: list[Role],
    effective_date: str | None = None,
) -> None:
    """Add or replace a document entry in the ACL matrix (used by the upload flow).

    Note: rewriting the YAML drops inline comments. The matrix remains the source of
    truth for role->doc access; we re-add a short header so it stays self-describing.
    """
    path = Path(acl_path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
    docs = (raw or {}).get("documents", []) if raw else []

    entry = {
        "doc_id": doc_id,
        "title": title,
        "version": str(version),
        "file": file,
        "allowed_roles": [r.value for r in allowed_roles],
    }
    if effective_date:
        entry["effective_date"] = effective_date

    docs = [d for d in docs if d.get("doc_id") != doc_id]
    docs.append(entry)

    header = (
        "# Regent AI — Access Control Matrix (role -> document access).\n"
        "# Source of truth for which roles may retrieve which document.\n"
        "# Managed via the upload page; edit by hand with care.\n"
    )
    body = yaml.safe_dump({"documents": docs}, sort_keys=False, allow_unicode=True)
    path.write_text(header + "\n" + body, encoding="utf-8")


def load_acl_matrix(acl_path: Path, documents_dir: Path) -> list[DocumentSource]:
    raw = yaml.safe_load(Path(acl_path).read_text(encoding="utf-8"))
    if not raw or "documents" not in raw:
        raise ValueError(f"ACL matrix {acl_path} has no 'documents' list")

    sources: list[DocumentSource] = []
    seen_ids: set[str] = set()
    for entry in raw["documents"]:
        doc_id = entry["doc_id"]
        if doc_id in seen_ids:
            raise ValueError(f"Duplicate doc_id in ACL matrix: {doc_id}")
        seen_ids.add(doc_id)

        eff = entry.get("effective_date")
        meta = DocumentMeta(
            doc_id=doc_id,
            title=entry["title"],
            version=str(entry["version"]),
            allowed_roles=[Role.from_str(r) for r in entry["allowed_roles"]],
            effective_date=date.fromisoformat(eff) if eff else None,
            source_uri=entry.get("source_uri"),
        )
        path = Path(documents_dir) / entry["file"]
        if not path.exists():
            raise FileNotFoundError(
                f"Document file for {doc_id} not found: {path}"
            )
        sources.append(DocumentSource(meta=meta, path=path))

    if not sources:
        raise ValueError("ACL matrix lists no documents")
    return sources
